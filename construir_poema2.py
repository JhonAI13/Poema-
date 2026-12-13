# -*- coding: utf-8 -*-
"""
Poema² — Gerador Completo (PDF Otimizado + PWA com ZXing-WASM Offline)
1) Baixa ZXing-C++ WASM + jsQR para 'pwa/' (leitura 100% offline no celular)
2) Gera 'Poema2_Livro.pdf' (Págs 1-2: 12 QRs da Biblioteca | Págs 3+: grade 6x8 e 2x2 para V12+)
3) Sincroniza a Biblioteca exata em 'pwa/lib_default.js'
"""

import os
import sys
import json
import time
import zlib
import heapq
import shutil
import sqlite3
import urllib.request
from pathlib import Path
from collections import Counter, defaultdict

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

missing = []
try:
    import segno
except ImportError:
    missing.append("segno")

try:
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
except ImportError:
    missing.append("reportlab")

if missing:
    print(f"ERRO: Faltam bibliotecas Python ({', '.join(missing)}). Instale com:")
    print(f"  pip install {' '.join(missing)}")
    sys.exit(1)


# ==============================================================================
# 1. CONFIGURAÇÕES GERAIS
# ==============================================================================
DB_PATH = "poemas_selecionados.db"
PDF_PATH = Path("Poema2_Livro.pdf")
OLD_HTML_DIR = Path("livro_saida")
PWA_DIR = Path("pwa")

MAX_POEM_ORIG_BYTES = 10_000   # Separa textos gigantes (>10 KB, ex: Cantos de Camões)
MAX_LIB_BYTES = 9_500          # Biblioteca enxuta (~V20-L em 12 QRs -> pontinhos grandes!)
NUM_LIB_QRS = 12               # 6 QRs na Pág. 1 + 6 QRs na Pág. 2 (grade 2x3)
MAX_CHUNK_BYTES = 2_700        # Limite seguro por QR V40-L em Base45 (2700*1.5 = 4050 < 4296 chars)
MAX_POEMS_BOOK = None          # Coloque ex: 100 para teste rápido; None = todos

# Layout denso em A4 (6 x 8 = 48 QRs/página para V1..V11; V12+ ganha bloco 2x2)
GRID_COLS = 6
GRID_ROWS = 8
DENSE_QR_VERSION_THRESHOLD = 12

ZXING_VERSION = "3.1.8"
B45_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
B45_MAP = {ch: idx for idx, ch in enumerate(B45_ALPHABET)}


# ==============================================================================
# 2. SITE PWA OFFLINE COM ZXING-WASM + MIRA + ZOOM + NITIDEZ
# ==============================================================================
PWA_MANIFEST_JSON = r"""{
  "name": "Poema²",
  "short_name": "Poema²",
  "start_url": "./index.html",
  "display": "standalone",
  "background_color": "#000000",
  "theme_color": "#000000",
  "icons": [{ "src": "./icon.svg", "sizes": "any", "type": "image/svg+xml" }]
}
"""

PWA_ICON_SVG = r"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <rect width="128" height="128" rx="26" fill="#000000" stroke="#22d3ee" stroke-width="6"/>
  <text x="64" y="80" fill="#22d3ee" font-family="Georgia, serif" font-size="60" font-weight="700" text-anchor="middle">P²</text>
</svg>
"""

PWA_SW_JS = r"""const CACHE = "poema2-v6";
const ASSETS = [
  "./",
  "./index.html",
  "./app.js",
  "./lib_default.js",
  "./zxing_reader.js",
  "./zxing_reader.wasm",
  "./jsQR.js",
  "./manifest.json",
  "./icon.svg"
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => Promise.allSettled(ASSETS.map((u) => c.add(u)))));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  e.respondWith(caches.match(e.request).then((r) => r || fetch(e.request)));
});
"""

PWA_INDEX_HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="theme-color" content="#000000" />
  <title>Poema²</title>
  <link rel="manifest" href="./manifest.json" />
  <link rel="icon" href="./icon.svg" type="image/svg+xml" />
  <style>
    * { box-sizing: border-box; }
    html, body {
      margin: 0; padding: 0; background: #000; color: #f3f4f8;
      font-family: system-ui, -apple-system, sans-serif; max-width: 100%; overflow-x: hidden;
    }
    .wrap { max-width: 560px; margin: 0 auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; }
    .box { background: #0c0c12; border: 1px solid #242434; border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
    .top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    h1 { margin: 0; font-size: 1.25rem; }
    .pill { font-size: 0.78rem; font-weight: 700; padding: 4px 10px; border-radius: 999px; }
    .ok { background: rgba(52, 211, 153, 0.14); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35); }
    .err { background: rgba(251, 113, 133, 0.14); color: #fb7185; border: 1px solid rgba(251, 113, 133, 0.35); }
    .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    button, .file-lbl {
      min-height: 46px; padding: 10px 14px; border-radius: 10px; border: 1px solid #2b2b3d;
      background: #14141e; color: #f3f4f8; font-size: 0.92rem; font-weight: 600;
      cursor: pointer; flex: 1 1 130px; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    }
    .primary { background: #22d3ee; color: #000; border-color: #22d3ee; }
    .sm { min-height: 38px; padding: 6px 10px; font-size: 0.8rem; }
    input[type="file"] { display: none; }

    /* Câmera com Mira Visual */
    .cam-wrap {
      position: relative; width: 100%; border-radius: 10px; overflow: hidden;
      background: #050508; display: none; aspect-ratio: 4 / 3;
    }
    .cam-wrap.on { display: block; }
    video { width: 100%; height: 100%; object-fit: cover; display: block; }
    .reticle {
      position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
      width: 60%; aspect-ratio: 1 / 1;
      border: 2.5px solid #22d3ee; border-radius: 12px;
      box-shadow: 0 0 0 9999px rgba(0, 0, 0, 0.45);
      pointer-events: none; transition: width 0.15s ease;
    }
    .cam-tools { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .cam-tools[hidden] { display: none; }
    .zoom-box { flex: 1 1 180px; display: flex; align-items: center; gap: 8px; font-size: 0.84rem; color: #cbd5e1; }
    input[type="range"] { flex: 1; accent-color: #22d3ee; min-height: 36px; }

    .slots { display: grid; grid-template-columns: repeat(auto-fit, minmax(56px, 1fr)); gap: 6px; }
    .slot { padding: 7px 4px; border-radius: 7px; text-align: center; font-size: 0.74rem; font-family: monospace; background: #06060a; border: 1px solid #242434; color: #8b8b9e; }
    .slot.done { background: rgba(52, 211, 153, 0.14); border-color: #34d399; color: #34d399; font-weight: 700; }
    .msg { margin: 0; font-size: 0.85rem; color: #9ca3af; }
    .poem { background: #06060a; border: 1px solid #242434; border-left: 3px solid #22d3ee; border-radius: 10px; padding: 14px; font-family: Georgia, serif; font-size: 1.05rem; line-height: 1.6; white-space: pre-wrap; }
    textarea { width: 100%; min-height: 70px; background: #06060a; color: #fff; border: 1px solid #242434; border-radius: 8px; padding: 8px; font-family: monospace; font-size: 0.8rem; }
    details summary { min-height: 40px; display: flex; align-items: center; cursor: pointer; color: #9ca3af; font-size: 0.85rem; }
  </style>
</head>
<body>
  <main class="wrap">
    <section class="box">
      <div class="top">
        <h1>Poema²</h1>
        <span id="lib-badge" class="pill err">...</span>
      </div>
      <p class="msg" id="lib-info"></p>
      <div class="slots" id="lib-slots" hidden></div>
      <div class="row">
        <button id="btn-clear" class="sm" type="button">Apagar Biblioteca</button>
        <button id="btn-restore" class="sm" type="button">Restaurar Padrão</button>
      </div>
    </section>

    <section class="box">
      <p class="msg" id="scan-status">Escaneie os QRs da Biblioteca (Págs. 1-2) ou qualquer Poema.</p>
      <div class="slots" id="poem-slots" hidden></div>

      <div class="cam-wrap" id="cam-wrap">
        <video id="cam" playsinline muted></video>
        <div class="reticle" id="reticle"></div>
      </div>

      <div class="cam-tools" id="cam-tools" hidden>
        <label class="zoom-box">
          <span>Zoom: <strong id="zoom-val">1.0x</strong></span>
          <input id="zoom-range" type="range" min="1.0" max="3.0" step="0.2" value="1.0" />
        </label>
        <button id="btn-torch" class="sm" style="flex:0 0 auto;" type="button" hidden>Luz</button>
      </div>

      <canvas id="cvs" hidden></canvas>
      <div class="row">
        <button id="btn-cam" class="primary" type="button">Abrir Câmera</button>
        <label class="file-lbl primary" for="file-qr">Tirar Foto / Imagem</label>
        <input id="file-qr" type="file" accept="image/*" capture="environment" />
      </div>
      <details>
        <summary>Colar código manualmente (opcional)</summary>
        <div style="display:flex;flex-direction:column;gap:8px;margin-top:6px;">
          <textarea id="manual" placeholder="Cole P:..., M... ou L1/12:..."></textarea>
          <button id="btn-manual" class="sm" type="button">Ler código colado</button>
        </div>
      </details>
    </section>

    <section class="box" id="poem-sec" hidden>
      <div class="top">
        <strong>Poema</strong>
        <button id="btn-copy" class="sm" style="flex:0 0 auto;" type="button">Copiar</button>
      </div>
      <div class="poem" id="poem-out"></div>
    </section>
  </main>

  <script src="./zxing_reader.js" onerror="console.warn('zxing_reader.js ausente')"></script>
  <script src="./jsQR.js" onerror="console.warn('jsQR ausente')"></script>
  <script src="./lib_default.js"></script>
  <script src="./app.js"></script>
  <script>if ("serviceWorker" in navigator) navigator.serviceWorker.register("./sw.js").catch(() => {});</script>
</body>
</html>
"""

PWA_APP_JS = r"""(function () {
  const LIB_KEY = "poema2_lib_v6";
  const SRC_KEY = "poema2_src_v6";
  const B45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:";
  const B45_MAP = Object.fromEntries([...B45].map((c, i) => [c, i]));

  let model = null;
  let libParts = {};
  let libTotal = 0;
  let poemParts = { id: null, total: 0, parts: {} };
  let stream = null;
  let videoTrack = null;
  let hasHardwareZoom = false;
  let torchOn = false;
  let zoomFactor = 1.0;
  let scanning = false;
  let timer = null;
  let frameTick = 0;

  const $badge = document.getElementById("lib-badge");
  const $libInfo = document.getElementById("lib-info");
  const $libSlots = document.getElementById("lib-slots");
  const $poemSlots = document.getElementById("poem-slots");
  const $status = document.getElementById("scan-status");
  const $camWrap = document.getElementById("cam-wrap");
  const $reticle = document.getElementById("reticle");
  const $camTools = document.getElementById("cam-tools");
  const $zoomRange = document.getElementById("zoom-range");
  const $zoomVal = document.getElementById("zoom-val");
  const $btnTorch = document.getElementById("btn-torch");
  const $video = document.getElementById("cam");
  const $cvs = document.getElementById("cvs");
  const ctx = $cvs.getContext("2d", { willReadFrequently: true });
  const $poemSec = document.getElementById("poem-sec");
  const $poemOut = document.getElementById("poem-out");

  // Configura ZXing-WASM para carregar .wasm localmente (100% offline)
  if (window.ZXingWASM && typeof window.ZXingWASM.prepareZXingModule === "function") {
    try {
      window.ZXingWASM.prepareZXingModule({
        overrides: {
          locateFile: (path, prefix) => (path.endsWith(".wasm") ? "./zxing_reader.wasm" : prefix + path)
        }
      });
    } catch (e) {
      console.warn("ZXing prepare:", e);
    }
  }

  let nativeDetector = null;
  if ("BarcodeDetector" in window) {
    try { nativeDetector = new BarcodeDetector({ formats: ["qr_code"] }); } catch (_) {}
  }

  function b45Decode(str) {
    const out = [];
    for (let i = 0; i < str.length; ) {
      if (i + 2 < str.length) {
        const a = B45_MAP[str[i]], b = B45_MAP[str[i + 1]], c = B45_MAP[str[i + 2]];
        if (a === undefined || b === undefined || c === undefined) throw new Error("Base45 inválido");
        const v = a + 45 * b + 2025 * c;
        if (v > 65535) throw new Error("Bloco Base45 inválido");
        out.push(v >> 8, v & 255);
        i += 3;
      } else {
        if (str.length - i !== 2) throw new Error("Tamanho Base45 inválido");
        const a = B45_MAP[str[i]], b = B45_MAP[str[i + 1]];
        if (a === undefined || b === undefined) throw new Error("Base45 final inválido");
        const v = a + 45 * b;
        if (v > 255) throw new Error("Byte final inválido");
        out.push(v);
        i += 2;
      }
    }
    return new Uint8Array(out);
  }

  async function inflateRaw(u8) {
    const ds = new DecompressionStream("deflate-raw");
    const w = ds.writable.getWriter();
    w.write(u8);
    w.close();
    return new Uint8Array(await new Response(ds.readable).arrayBuffer());
  }

  async function parseLibrary(blob) {
    const raw = await inflateRaw(blob);
    if (raw[0] !== 80 || raw[1] !== 77 || raw[2] !== 50 || raw[3] !== 1) throw new Error("Biblioteca inválida");
    const td = new TextDecoder("utf-8");
    let pos = 5;
    const nChars = raw[pos++];
    const chars = [];
    for (let i = 0; i < nChars; i++) {
      const ln = raw[pos++];
      chars.push(td.decode(raw.slice(pos, pos + ln)));
      pos += ln;
    }
    const nDict = (raw[pos] << 8) | raw[pos + 1];
    pos += 2;
    const dictTokens = [];
    for (let i = 0; i < nDict; i++) {
      const ln = raw[pos++];
      dictTokens.push(raw.slice(pos, pos + ln));
      pos += ln;
    }
    const symLz = 256 + nDict;
    const totalSyms = symLz + 1;
    const lengths = raw.slice(pos, pos + totalSyms);

    const pairs = [];
    for (let s = 0; s < totalSyms; s++) if (lengths[s] > 0) pairs.push([lengths[s], s]);
    pairs.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]));

    const trie = [null, null];
    let code = 0n, prevLen = 0;
    for (const [ln, sym] of pairs) {
      code <<= BigInt(ln - prevLen);
      let node = trie;
      for (let bp = ln - 1; bp > 0; bp--) {
        const bit = Number((code >> BigInt(bp)) & 1n);
        if (!node[bit]) node[bit] = [null, null];
        node = node[bit];
      }
      node[Number(code & 1n)] = sym;
      code += 1n;
      prevLen = ln;
    }
    return { chars, dictTokens, symLz, trie, libBytes: blob.length };
  }

  function isFoldableAlpha(ch) {
    if (!ch || ch.length !== 1) return false;
    const cp = ch.charCodeAt(0);
    if (!((cp >= 65 && cp <= 90) || (cp >= 97 && cp <= 122) || (cp >= 192 && cp <= 591 && cp !== 215 && cp !== 247))) return false;
    const lo = ch.toLowerCase(), up = ch.toUpperCase();
    return lo.length === 1 && up.length === 1 && lo !== up && lo.toUpperCase() === up && up.toLowerCase() === lo;
  }

  function nextExpectUpper(ch, mode) {
    if (ch === "." || ch === "!" || ch === "?") return true;
    if (ch === "\n" && mode === "1") return true;
    if (' \t\n\r"“”\'‘’()[]—-\x01\x02\x04'.includes(ch)) return null;
    return false;
  }

  function revertQu(text) {
    const arr = Array.from(text), out = [];
    for (let i = 0; i < arr.length; i++) {
      const ch = arr[i];
      if (ch === "\x01") out.push(arr[++i]);
      else if (ch === "q" || ch === "Q") out.push(ch + "u");
      else out.push(ch);
    }
    return out.join("");
  }

  function revertPunct(text) {
    const arr = Array.from(text), out = [];
    for (let i = 0; i < arr.length; i++) {
      const ch = arr[i];
      if (ch === "\x02") out.push(arr[++i]);
      else if (",.;:!?".includes(ch)) out.push((i + 1 < arr.length && arr[i + 1] !== "\n") ? (ch + " ") : ch);
      else out.push(ch);
    }
    return out.join("");
  }

  function revertCase(text) {
    const arr = Array.from(text);
    if (!arr.length) return "";
    const mode = arr[0], out = [];
    let expUp = true;
    for (let i = 1; i < arr.length; i++) {
      const ch = arr[i];
      if (ch === "\x03") {
        const nxt = arr[++i];
        out.push(nxt === "\x03" ? "\x03" : (expUp ? nxt.toLowerCase() : nxt.toUpperCase()));
        expUp = false;
      } else if (isFoldableAlpha(ch)) {
        out.push(expUp ? ch.toUpperCase() : ch.toLowerCase());
        expUp = false;
      } else {
        out.push(ch);
        const n = nextExpectUpper(ch, mode);
        if (n !== null) expUp = n;
      }
    }
    return out.join("");
  }

  function decodePoem(payload, m) {
    const pad = (payload[0] >> 5) & 7;
    const endBit = payload.length * 8 - pad;
    let bitPos = 3;
    const readBit = () => {
      const b = (payload[bitPos >> 3] >> (7 - (bitPos & 7))) & 1;
      bitPos++;
      return b;
    };
    const readBits = (w) => {
      let v = 0;
      for (let k = 0; k < w; k++) v = (v << 1) | readBit();
      return v;
    };

    const out = [];
    while (bitPos < endBit) {
      let node = m.trie;
      while (typeof node !== "number") node = node[readBit()];
      if (node < 256) out.push(node);
      else if (node < m.symLz) {
        const tok = m.dictTokens[node - 256];
        for (let k = 0; k < tok.length; k++) out.push(tok[k]);
      } else {
        const dist = readBits(10) + 1;
        const mlen = readBits(4) + 5;
        const start = out.length - dist;
        for (let k = 0; k < mlen; k++) out.push(out[start + k]);
      }
    }

    const td = new TextDecoder("utf-8"), strOut = [];
    for (let i = 0; i < out.length; ) {
      const b = out[i];
      if (b < 255) { strOut.push(m.chars[b]); i++; }
      else {
        const ln = out[i + 1];
        strOut.push(td.decode(new Uint8Array(out.slice(i + 2, i + 2 + ln))));
        i += 2 + ln;
      }
    }
    return revertCase(revertPunct(revertQu(strOut.join(""))));
  }

  function renderUI(srcLabel) {
    if (model) {
      $badge.textContent = "Pronta";
      $badge.className = "pill ok";
      $libInfo.textContent = `${srcLabel} (${model.libBytes.toLocaleString()} B)`;
      $libSlots.hidden = true;
    } else {
      $badge.textContent = "Sem Biblioteca";
      $badge.className = "pill err";
      const cnt = Object.keys(libParts).length;
      if (libTotal > 0) {
        $libInfo.textContent = `Lendo Biblioteca: ${cnt}/${libTotal}`;
        $libSlots.hidden = false;
        $libSlots.innerHTML = "";
        for (let i = 1; i <= libTotal; i++) {
          const d = document.createElement("div");
          d.className = "slot" + (libParts[i] ? " done" : "");
          d.textContent = `${i}/${libTotal}`;
          $libSlots.appendChild(d);
        }
      } else {
        $libInfo.textContent = "Biblioteca apagada. Escaneie os QRs das 2 primeiras páginas.";
        $libSlots.hidden = true;
      }
    }
    if (!poemParts.id || poemParts.total <= 1) {
      $poemSlots.hidden = true;
    } else {
      $poemSlots.hidden = false;
      $poemSlots.innerHTML = "";
      for (let i = 1; i <= poemParts.total; i++) {
        const d = document.createElement("div");
        d.className = "slot" + (poemParts.parts[i] ? " done" : "");
        d.textContent = `P${i}/${poemParts.total}`;
        $poemSlots.appendChild(d);
      }
    }
  }

  async function loadLibChunks(chunks, srcLabel) {
    const parts = [];
    for (const c of chunks) {
      const m = c.match(/^L(\d+)\/(\d+):(.*)$/);
      if (!m) throw new Error("Chunk inválido");
      parts[Number(m[1]) - 1] = b45Decode(m[3]);
    }
    const totalLen = parts.reduce((a, b) => a + b.length, 0);
    const merged = new Uint8Array(totalLen);
    let off = 0;
    for (const p of parts) { merged.set(p, off); off += p.length; }
    model = await parseLibrary(merged);
    localStorage.setItem(LIB_KEY, JSON.stringify(chunks));
    localStorage.setItem(SRC_KEY, srcLabel);
    libParts = {};
    libTotal = 0;
    renderUI(srcLabel);
  }

  async function onQr(raw) {
    const txt = (raw || "").replace(/^[\r\n\t]+|[\r\n\t]+$/g, "");
    if (!txt) return false;
    try {
      if (txt.startsWith("L")) {
        const m = txt.match(/^L(\d+)\/(\d+):(.*)$/);
        if (!m) throw new Error("QR de biblioteca inválido.");
        const idx = Number(m[1]), tot = Number(m[2]);
        if (libTotal !== tot) libParts = {};
        libTotal = tot;
        if (libParts[idx] === txt) return false; // já lido
        libParts[idx] = txt;
        model = null;
        renderUI("");
        $status.textContent = `Biblioteca ${idx}/${tot} lida (${Object.keys(libParts).length}/${tot}).`;
        if (Object.keys(libParts).length === tot) {
          const arr = [];
          for (let i = 1; i <= tot; i++) arr.push(libParts[i]);
          await loadLibChunks(arr, "Escaneada das 2 páginas");
          $status.textContent = "Biblioteca carregada! Agora escaneie qualquer poema.";
        }
        return true;
      }

      if (!model) {
        $status.textContent = "Carregue os QR codes da Biblioteca primeiro.";
        return false;
      }

      if (txt.startsWith("P:")) {
        poemParts = { id: null, total: 0, parts: {} };
        const bytes = b45Decode(txt.slice(2));
        $poemOut.textContent = decodePoem(bytes, model);
        $poemSec.hidden = false;
        $status.textContent = "Poema lido!";
        renderUI(localStorage.getItem(SRC_KEY) || "Pronta");
        stopCam();
        return true;
      }

      if (txt.startsWith("M")) {
        const m = txt.match(/^M(\d+)\/(\d+)\/(\d+):(.*)$/);
        if (!m) throw new Error("QR multi-parte inválido.");
        const pid = m[1], idx = Number(m[2]), tot = Number(m[3]);
        if (poemParts.id !== pid || poemParts.total !== tot) poemParts = { id: pid, total: tot, parts: {} };
        if (poemParts.parts[idx]) return false;
        poemParts.parts[idx] = b45Decode(m[4]);
        renderUI(localStorage.getItem(SRC_KEY) || "Pronta");
        const cnt = Object.keys(poemParts.parts).length;
        $status.textContent = `Poema #${pid}: parte ${idx}/${tot} lida (${cnt}/${tot}).`;
        if (cnt === tot) {
          const arr = [];
          let len = 0;
          for (let i = 1; i <= tot; i++) { arr.push(poemParts.parts[i]); len += poemParts.parts[i].length; }
          const merged = new Uint8Array(len);
          let off = 0;
          for (const p of arr) { merged.set(p, off); off += p.length; }
          $poemOut.textContent = decodePoem(merged, model);
          $poemSec.hidden = false;
          $status.textContent = `Poema #${pid} completo!`;
          poemParts = { id: null, total: 0, parts: {} };
          renderUI(localStorage.getItem(SRC_KEY) || "Pronta");
          stopCam();
        }
        return true;
      }

      $status.textContent = "QR Code não reconhecido.";
    } catch (err) {
      $status.textContent = "Erro: " + err.message;
    }
    return false;
  }

  // Filtro de nitidez + auto-contraste para recuperar QRs densos/borrados
  function enhanceImageData(src) {
    const w = src.width, h = src.height, s = src.data;
    const gray = new Uint8Array(w * h);
    let minG = 255, maxG = 0;
    for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
      const g = (s[p] * 77 + s[p + 1] * 150 + s[p + 2] * 29) >> 8;
      gray[i] = g;
      if (g < minG) minG = g;
      if (g > maxG) maxG = g;
    }
    const range = Math.max(1, maxG - minG);
    const out = new Uint8ClampedArray(s.length);
    for (let y = 0; y < h; y++) {
      const rowOff = y * w;
      for (let x = 0; x < w; x++) {
        const idx = rowOff + x;
        let val = (x > 0 && x < w - 1 && y > 0 && y < h - 1)
          ? (5 * gray[idx] - gray[idx - 1] - gray[idx + 1] - gray[idx - w] - gray[idx + w])
          : gray[idx];
        val = ((val - minG) * 255) / range;
        if (val < 0) val = 0; else if (val > 255) val = 255;
        const p = idx * 4;
        out[p] = out[p + 1] = out[p + 2] = val;
        out[p + 3] = 255;
      }
    }
    return new ImageData(out, w, h);
  }

  async function decodeImageWithCascade(imgData, maxSymbols) {
    const tryZxing = async (data) => {
      if (!window.ZXingWASM || typeof window.ZXingWASM.readBarcodes !== "function") return [];
      try {
        const res = await window.ZXingWASM.readBarcodes(data, {
          formats: ["QRCode"],
          tryHarder: true,
          tryRotate: true,
          tryInvert: true,
          maxNumberOfSymbols: maxSymbols
        });
        return (res || []).map((r) => r.text).filter(Boolean);
      } catch (_) {
        return [];
      }
    };

    // Passe 1: ZXing-WASM na imagem normal
    let hits = await tryZxing(imgData);
    if (hits.length) return hits;

    // Passe 1b: Nativo Android
    if (nativeDetector) {
      try {
        const res = await nativeDetector.detect($cvs);
        if (res && res.length) return res.map((r) => r.rawValue).filter(Boolean);
      } catch (_) {}
    }

    // Passe 2: Imagem processada (Nitidez + Auto-Contraste) no ZXing-WASM e jsQR
    const sharp = enhanceImageData(imgData);
    hits = await tryZxing(sharp);
    if (hits.length) return hits;

    if (typeof window.jsQR === "function") {
      const r1 = window.jsQR(imgData.data, imgData.width, imgData.height, { inversionAttempts: "attemptBoth" });
      if (r1 && r1.data) return [r1.data];
      const r2 = window.jsQR(sharp.data, sharp.width, sharp.height, { inversionAttempts: "attemptBoth" });
      if (r2 && r2.data) return [r2.data];
    }
    return [];
  }

  async function loop() {
    if (!scanning) return;
    let wait = 150;
    if ($video.readyState === $video.HAVE_ENOUGH_DATA) {
      frameTick++;
      const vw = $video.videoWidth, vh = $video.videoHeight;
      // Alterna entre mira normal (60%) e fechada (44%) para isolar QRs pequenos na grade 6x8
      const baseRatio = (frameTick % 3 === 0) ? 0.44 : 0.60;
      const effRatio = hasHardwareZoom ? baseRatio : (baseRatio / zoomFactor);
      const crop = Math.max(120, Math.round(Math.min(vw, vh) * effRatio));
      const sx = Math.round((vw - crop) / 2);
      const sy = Math.round((vh - crop) / 2);
      const outSz = Math.min(crop, 1080);

      $cvs.width = outSz;
      $cvs.height = outSz;
      ctx.drawImage($video, sx, sy, crop, crop, 0, 0, outSz, outSz);

      const hits = await decodeImageWithCascade(ctx.getImageData(0, 0, outSz, outSz), 1);
      if (hits.length) {
        const changed = await onQr(hits[0]);
        if (!scanning) return;
        if (changed) wait = 700;
      }
    }
    if (scanning) timer = setTimeout(loop, wait);
  }

  function stopCam() {
    scanning = false;
    if (timer) { clearTimeout(timer); timer = null; }
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    videoTrack = null;
    hasHardwareZoom = false;
    torchOn = false;
    $camWrap.classList.remove("on");
    $camTools.hidden = true;
    $btnTorch.hidden = true;
    document.getElementById("btn-cam").textContent = "Abrir Câmera";
  }

  $zoomRange.addEventListener("input", async () => {
    zoomFactor = parseFloat($zoomRange.value);
    $zoomVal.textContent = zoomFactor.toFixed(1) + "x";
    if (videoTrack && hasHardwareZoom) {
      try {
        await videoTrack.applyConstraints({ advanced: [{ zoom: zoomFactor }] });
      } catch (_) {}
    } else {
      // Espelha zoom digital visualmente na mira/vídeo
      $video.style.transform = `scale(${zoomFactor})`;
    }
  });

  $btnTorch.addEventListener("click", async () => {
    if (!videoTrack) return;
    torchOn = !torchOn;
    try {
      await videoTrack.applyConstraints({ advanced: [{ torch: torchOn }] });
      $btnTorch.textContent = torchOn ? "Luz ON" : "Luz";
    } catch (_) {
      torchOn = false;
    }
  });

  document.getElementById("btn-cam").addEventListener("click", async () => {
    if (scanning) { stopCam(); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      $status.textContent = "Câmera ao vivo exige HTTPS/localhost. Use 'Tirar Foto / Imagem'.";
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
          focusMode: { ideal: "continuous" }
        }
      });
      $video.srcObject = stream;
      $video.style.transform = "scale(1)";
      await $video.play();

      videoTrack = stream.getVideoTracks()[0];
      hasHardwareZoom = false;
      zoomFactor = 1.0;
      $zoomRange.min = "1.0";
      $zoomRange.max = "3.0";
      $zoomRange.value = "1.0";
      $zoomVal.textContent = "1.0x";

      if (videoTrack && typeof videoTrack.getCapabilities === "function") {
        const caps = videoTrack.getCapabilities();
        if (caps.zoom) {
          hasHardwareZoom = true;
          $zoomRange.min = String(caps.zoom.min || 1);
          $zoomRange.max = String(Math.min(caps.zoom.max || 3, 4));
          $zoomRange.step = String(caps.zoom.step || 0.1);
        }
        if (caps.torch) {
          $btnTorch.hidden = false;
          $btnTorch.textContent = "Luz";
        }
      }

      $camWrap.classList.add("on");
      $camTools.hidden = false;
      scanning = true;
      document.getElementById("btn-cam").textContent = "Parar Câmera";

      const eng = window.ZXingWASM ? "ZXing-WASM" : (nativeDetector ? "Nativo" : "jsQR");
      $status.textContent = `Enquadre 1 QR na mira azul (Motor: ${eng})...`;
      loop();
    } catch (_) {
      $status.textContent = "Erro ao abrir câmera. Use 'Tirar Foto / Imagem'.";
    }
  });

  document.getElementById("file-qr").addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const img = new Image();
    img.onload = async () => {
      const s = Math.min(1, 2400 / Math.max(img.width, img.height));
      $cvs.width = Math.round(img.width * s);
      $cvs.height = Math.round(img.height * s);
      ctx.drawImage(img, 0, 0, $cvs.width, $cvs.height);
      const hits = await decodeImageWithCascade(ctx.getImageData(0, 0, $cvs.width, $cvs.height), 6);
      URL.revokeObjectURL(img.src);
      if (hits.length) {
        let count = 0;
        for (const h of hits) {
          if (await onQr(h)) count++;
        }
        if (hits.length > 1 && count > 0) {
          $status.textContent = `${count} códigos lidos da foto!`;
        }
      } else {
        $status.textContent = "Nenhum QR encontrado na foto. Aproxime com boa luz.";
      }
    };
    img.src = URL.createObjectURL(f);
    e.target.value = "";
  });

  document.getElementById("btn-manual").addEventListener("click", () => onQr(document.getElementById("manual").value));

  document.getElementById("btn-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($poemOut.textContent); } catch (_) {}
    $status.textContent = "Poema copiado!";
  });

  document.getElementById("btn-clear").addEventListener("click", () => {
    model = null;
    libParts = {};
    libTotal = 0;
    poemParts = { id: null, total: 0, parts: {} };
    localStorage.removeItem(LIB_KEY);
    localStorage.removeItem(SRC_KEY);
    $poemSec.hidden = true;
    renderUI("");
    $status.textContent = "Biblioteca apagada! Escaneie as 2 primeiras páginas para recarregar.";
  });

  document.getElementById("btn-restore").addEventListener("click", async () => {
    if (!Array.isArray(window.DEFAULT_LIBRARY_CHUNKS)) return;
    await loadLibChunks(window.DEFAULT_LIBRARY_CHUNKS, "Embutida (2 páginas)");
    $status.textContent = "Biblioteca padrão restaurada!";
  });

  (async () => {
    try {
      const saved = localStorage.getItem(LIB_KEY);
      if (saved) { await loadLibChunks(JSON.parse(saved), localStorage.getItem(SRC_KEY) || "Salva"); return; }
      if (Array.isArray(window.DEFAULT_LIBRARY_CHUNKS)) { await loadLibChunks(window.DEFAULT_LIBRARY_CHUNKS, "Embutida (2 páginas)"); return; }
    } catch (e) { console.error(e); }
    renderUI("");
  })();
})();
"""


# ==============================================================================
# 3. BASE45 + LEITURA DO BANCO SQLITE
# ==============================================================================
def b45_encode(data: bytes) -> str:
    out, n, i = [], len(data), 0
    while i + 1 < n:
        val = (data[i] << 8) | data[i + 1]
        c = val % 45
        val //= 45
        d = val % 45
        e = val // 45
        out.append(B45_ALPHABET[c] + B45_ALPHABET[d] + B45_ALPHABET[e])
        i += 2
    if i < n:
        a = data[i]
        out.append(B45_ALPHABET[a % 45] + B45_ALPHABET[a // 45])
    return "".join(out)


def b45_decode(s: str) -> bytes:
    out, n, i = bytearray(), len(s), 0
    while i + 2 < n:
        val = B45_MAP[s[i]] + 45 * B45_MAP[s[i + 1]] + 2025 * B45_MAP[s[i + 2]]
        if val > 65535:
            raise ValueError("Bloco Base45 inválido")
        out.append(val >> 8)
        out.append(val & 0xFF)
        i += 3
    if i < n:
        if n - i != 2:
            raise ValueError("Tamanho Base45 inválido")
        val = B45_MAP[s[i]] + 45 * B45_MAP[s[i + 1]]
        if val > 255:
            raise ValueError("Byte final Base45 inválido")
        out.append(val)
    return bytes(out)


def carregar_banco(db_path: str):
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Banco não encontrado: {os.path.abspath(db_path)}")

    uri = f"file:{os.path.abspath(db_path)}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        tabelas = [r[0] for r in cur.fetchall()]
        tab_poemas = "poemas" if "poemas" in tabelas else tabelas[0]

        cur.execute(f"PRAGMA table_info({tab_poemas})")
        cols_p = [r[1] for r in cur.fetchall()]
        col_texto = next((c for c in ["texto", "poema", "conteudo", "corpo", "text"] if c in cols_p), None)
        if not col_texto:
            raise RuntimeError(f"Coluna de texto não encontrada em {tab_poemas}: {cols_p}")
        col_titulo = next((c for c in ["titulo", "title", "nome"] if c in cols_p), None)
        col_autor_txt = next((c for c in ["autor", "author", "autor_nome"] if c in cols_p), None)
        col_autor_id = next((c for c in ["autor_id", "author_id", "id_autor"] if c in cols_p), None)

        join_sql = ""
        autor_expr = f"p.{col_autor_txt}" if col_autor_txt else "'Autor'"
        if col_autor_id and "autores" in tabelas:
            cur.execute("PRAGMA table_info(autores)")
            cols_a = [r[1] for r in cur.fetchall()]
            a_id = next((c for c in ["id", "autor_id"] if c in cols_a), cols_a[0])
            a_nome = next((c for c in ["nome", "autor", "name", "nome_completo"] if c in cols_a), None)
            if a_nome:
                join_sql = f"LEFT JOIN autores a ON p.{col_autor_id} = a.{a_id}"
                autor_expr = f"COALESCE(a.{a_nome}, 'Autor')"

        tit_expr = f"COALESCE(p.{col_titulo}, 'Sem título')" if col_titulo else "'Poema'"
        cur.execute(f"""
            SELECT p.{col_texto}, {tit_expr}, {autor_expr}
            FROM {tab_poemas} p
            {join_sql}
            WHERE p.{col_texto} IS NOT NULL AND LENGTH(TRIM(p.{col_texto})) > 0
            ORDER BY {autor_expr}, {tit_expr}
        """)

        poemas, ignorados = [], 0
        for txt, tit, aut in cur.fetchall():
            if isinstance(txt, bytes):
                txt = txt.decode("utf-8", errors="replace")
            txt = txt.strip("\r\n")
            if not txt.strip():
                continue
            if len(txt.encode("utf-8")) > MAX_POEM_ORIG_BYTES:
                ignorados += 1
                continue
            poemas.append({
                "texto": txt,
                "titulo": str(tit).strip() if tit else "Sem título",
                "autor": str(aut).strip() if aut else "Autor",
            })

        if MAX_POEMS_BOOK:
            poemas = poemas[:MAX_POEMS_BOOK]
        return poemas, ignorados
    finally:
        conn.close()


# ==============================================================================
# 4. REGRAS REVERSÍVEIS DO PORTUGUÊS
# ==============================================================================
def _is_foldable_alpha(ch: str) -> bool:
    if len(ch) != 1:
        return False
    cp = ord(ch)
    if not ((65 <= cp <= 90) or (97 <= cp <= 122) or (192 <= cp <= 591 and cp not in (215, 247))):
        return False
    lo, up = ch.lower(), ch.upper()
    return len(lo) == 1 and len(up) == 1 and lo != up and lo.upper() == up and up.lower() == lo


def _next_expect_upper(ch: str, mode: str):
    if ch in ".!?":
        return True
    if ch == "\n" and mode == "1":
        return True
    if ch in " \t\n\r\"“”'‘’()[]—-\x01\x02\x04":
        return None
    return False


def apply_smart_case(text: str) -> str:
    ESC = "\x03"
    lines = text.split("\n")
    line_starts = [ln[0] for ln in lines if ln]
    up_starts = sum(1 for c in line_starts if _is_foldable_alpha(c) and c.isupper())
    mode = "1" if line_starts and (up_starts * 2 >= len(line_starts)) else "0"
    out, expect_upper = [mode], True
    for ch in text:
        if ch == ESC:
            out.append(ESC + ESC)
            expect_upper = False
        elif _is_foldable_alpha(ch):
            out.append((ESC + ch.lower()) if (ch.isupper() != expect_upper) else ch.lower())
            expect_upper = False
        else:
            out.append(ch)
            nxt = _next_expect_upper(ch, mode)
            if nxt is not None:
                expect_upper = nxt
    return "".join(out)


def revert_smart_case(text: str) -> str:
    ESC = "\x03"
    if not text:
        return ""
    mode, out, expect_upper, n, i = text[0], [], True, len(text), 1
    while i < n:
        ch = text[i]
        if ch == ESC:
            nxt = text[i + 1]
            out.append(ESC if nxt == ESC else (nxt.lower() if expect_upper else nxt.upper()))
            expect_upper = False
            i += 2
        elif _is_foldable_alpha(ch):
            out.append(ch.upper() if expect_upper else ch.lower())
            expect_upper = False
            i += 1
        else:
            out.append(ch)
            nxt = _next_expect_upper(ch, mode)
            if nxt is not None:
                expect_upper = nxt
            i += 1
    return "".join(out)


def apply_punct_space(text: str) -> str:
    ESC, PUNCT = "\x02", ",.;:!?"
    out, n, i = [], len(text), 0
    while i < n:
        ch = text[i]
        if ch == ESC:
            out.append(ESC + ESC)
            i += 1
        elif ch in PUNCT:
            if i + 1 >= n or text[i + 1] == "\n":
                out.append(ch)
                i += 1
            elif text[i + 1] == " " and (i + 2 < n and text[i + 2] != "\n"):
                out.append(ch)
                i += 2
            else:
                out.append(ESC + ch)
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def revert_punct_space(text: str) -> str:
    ESC, PUNCT = "\x02", ",.;:!?"
    out, n, i = [], len(text), 0
    while i < n:
        ch = text[i]
        if ch == ESC:
            out.append(text[i + 1])
            i += 2
        elif ch in PUNCT:
            out.append(ch + " " if (i + 1 < n and text[i + 1] != "\n") else ch)
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def apply_qu(text: str) -> str:
    ESC = "\x01"
    out, n, i = [], len(text), 0
    while i < n:
        ch = text[i]
        if ch == ESC:
            out.append(ESC + ESC)
            i += 1
        elif ch in ("q", "Q"):
            if i + 1 < n and text[i + 1] == "u":
                out.append(ch)
                i += 2
            else:
                out.append(ESC + ch)
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def revert_qu(text: str) -> str:
    ESC = "\x01"
    out, n, i = [], len(text), 0
    while i < n:
        ch = text[i]
        if ch == ESC:
            out.append(text[i + 1])
            i += 2
        elif ch in ("q", "Q"):
            out.append(ch + "u")
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def preprocess_forward(text: str) -> str:
    return apply_qu(apply_punct_space(apply_smart_case(text)))


def preprocess_backward(text: str) -> str:
    return revert_smart_case(revert_punct_space(revert_qu(text)))


# ==============================================================================
# 5. TABELA 1B + BPE + LZSS + HUFFMAN CANÔNICO
# ==============================================================================
def encode_table_1b(text: str, char_to_id: dict) -> bytes:
    out = bytearray()
    for ch in text:
        idx = char_to_id.get(ch)
        if idx is not None:
            out.append(idx)
        else:
            raw = ch.encode("utf-8")
            out.append(255)
            out.append(len(raw))
            out.extend(raw)
    return bytes(out)


def decode_table_1b(data: bytes, chars: list) -> str:
    out, n, i = [], len(data), 0
    while i < n:
        b = data[i]
        if b < 255:
            out.append(chars[b])
            i += 1
        else:
            ln = data[i + 1]
            out.append(data[i + 2:i + 2 + ln].decode("utf-8"))
            i += 2 + ln
    return "".join(out)


def _tokenize_with_lzss(data: bytes, by_pair: dict, sym_lz: int):
    tokens, n, last_pos, i = [], len(data), {}, 0
    while i < n:
        dict_sym, dict_len = None, 0
        if i + 1 < n:
            cands = by_pair.get(data[i:i + 2])
            if cands:
                for tok, sid in cands:
                    if data.startswith(tok, i):
                        dict_sym, dict_len = sid, len(tok)
                        break

        lz_dist, lz_len = 0, 0
        if i + 5 <= n:
            prev = last_pos.get(data[i:i + 4])
            if prev is not None:
                dist = i - prev
                if 1 <= dist <= 1024:
                    max_l = min(20, n - i)
                    m = 4
                    while m < max_l and data[prev + m] == data[i + m]:
                        m += 1
                    if m >= 5:
                        lz_dist, lz_len = dist, m

        if lz_len >= 5 and lz_len >= dict_len + 2:
            tokens.append((sym_lz, lz_dist, lz_len))
            end = i + lz_len
            while i < end:
                if i + 4 <= n:
                    last_pos[data[i:i + 4]] = i
                i += 1
        elif dict_sym is not None:
            tokens.append(dict_sym)
            end = i + dict_len
            while i < end:
                if i + 4 <= n:
                    last_pos[data[i:i + 4]] = i
                i += 1
        else:
            tokens.append(data[i])
            if i + 4 <= n:
                last_pos[data[i:i + 4]] = i
            i += 1
    return tokens


def build_shared_library(pre_texts, max_lib_bytes: int):
    freq_ch = Counter()
    for t in pre_texts:
        freq_ch.update(t)
    chars = [ch for ch, _ in freq_ch.most_common(255)]
    char_to_id = {ch: idx for idx, ch in enumerate(chars)}
    stage_bytes = [encode_table_1b(t, char_to_id) for t in pre_texts]

    print("  Contando n-gramas (2..10 bytes) para montar a Biblioteca...")
    ngram_freq = Counter()
    for data in stage_bytes:
        n = len(data)
        for L in (2, 3, 4, 5, 6, 8, 10):
            if n >= L:
                for i in range(n - L + 1):
                    ngram_freq[data[i:i + L]] += 1

    candidates = sorted(
        ((cnt * (len(tok) - 1), tok) for tok, cnt in ngram_freq.items() if cnt >= 5),
        reverse=True,
    )

    for dict_size in (2800, 2400, 2000, 1600, 1200, 900):
        dict_tokens = [tok for _, tok in candidates[:dict_size]]
        sym_lz = 256 + len(dict_tokens)

        by_pair = defaultdict(list)
        for idx, tok in enumerate(dict_tokens):
            by_pair[tok[:2]].append((tok, 256 + idx))
        for k in by_pair:
            by_pair[k].sort(key=lambda x: len(x[0]), reverse=True)

        sym_counts = Counter({b: 1 for b in range(sym_lz + 1)})
        tokenized_poems = []
        for data in stage_bytes:
            toks = _tokenize_with_lzss(data, by_pair, sym_lz)
            tokenized_poems.append(toks)
            for item in toks:
                sym_counts[item[0] if isinstance(item, tuple) else item] += 1

        heap = [[cnt, [sym, 0]] for sym, cnt in sym_counts.items()]
        heapq.heapify(heap)
        while len(heap) > 1:
            lo, hi = heapq.heappop(heap), heapq.heappop(heap)
            for p in lo[1:]:
                p[1] += 1
            for p in hi[1:]:
                p[1] += 1
            heapq.heappush(heap, [lo[0] + hi[0]] + lo[1:] + hi[1:])

        lengths = {sym: ln for sym, ln in heap[0][1:]}
        assert max(lengths.values()) <= 255

        raw = bytearray(b"PM2\x01\x0f")
        raw.append(len(chars))
        for ch in chars:
            cb = ch.encode("utf-8")
            raw.append(len(cb))
            raw.extend(cb)
        raw.extend(len(dict_tokens).to_bytes(2, "big"))
        for tok in dict_tokens:
            raw.append(len(tok))
            raw.extend(tok)
        for sym in range(sym_lz + 1):
            raw.append(lengths[sym])

        comp = zlib.compressobj(level=9, wbits=-15)
        lib_blob = comp.compress(bytes(raw)) + comp.flush()

        if len(lib_blob) <= max_lib_bytes or dict_size == 900:
            sorted_syms = sorted(lengths.items(), key=lambda x: (x[1], x[0]))
            huff_enc, code, prev_len = {}, 0, 0
            for sym, ln in sorted_syms:
                code <<= (ln - prev_len)
                huff_enc[sym] = (code, ln)
                code += 1
                prev_len = ln
            return lib_blob, chars, dict_tokens, sym_lz, huff_enc, tokenized_poems

    raise RuntimeError("Falha ao ajustar biblioteca dentro do orçamento.")


def compress_poem_tokens(toks, sym_lz: int, huff_enc: dict) -> bytes:
    out, acc, nbits = bytearray(), 0, 3

    def write_bits(val: int, width: int):
        nonlocal acc, nbits
        acc = (acc << width) | val
        nbits += width
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 0xFF)
            acc &= (1 << nbits) - 1

    for item in toks:
        if isinstance(item, tuple):
            _, dist, mlen = item
            c, l = huff_enc[sym_lz]
            write_bits(c, l)
            write_bits(dist - 1, 10)
            write_bits(mlen - 5, 4)
        else:
            c, l = huff_enc[item]
            write_bits(c, l)

    pad = (8 - nbits) % 8
    if nbits > 0:
        out.append((acc << pad) & 0xFF)
    if not out:
        out.append(0)
    out[0] |= (pad << 5)
    return bytes(out)


def parse_lib_blob_for_audit(lib_blob: bytes):
    d = zlib.decompressobj(-15)
    raw = d.decompress(lib_blob) + d.flush()
    assert raw[:4] == b"PM2\x01"
    pos = 5
    n_chars = raw[pos]
    pos += 1
    chars = []
    for _ in range(n_chars):
        ln = raw[pos]
        pos += 1
        chars.append(raw[pos:pos + ln].decode("utf-8"))
        pos += ln
    n_dict = int.from_bytes(raw[pos:pos + 2], "big")
    pos += 2
    dict_tokens = []
    for _ in range(n_dict):
        ln = raw[pos]
        pos += 1
        dict_tokens.append(raw[pos:pos + ln])
        pos += ln
    sym_lz = 256 + n_dict
    lengths = list(raw[pos:pos + sym_lz + 1])

    pairs = sorted((ln, sym) for sym, ln in enumerate(lengths) if ln > 0)
    trie, code, prev_len = [None, None], 0, 0
    for ln, sym in pairs:
        code <<= (ln - prev_len)
        node = trie
        for bp in range(ln - 1, 0, -1):
            bit = (code >> bp) & 1
            if node[bit] is None:
                node[bit] = [None, None]
            node = node[bit]
        node[code & 1] = sym
        code += 1
        prev_len = ln
    return chars, dict_tokens, sym_lz, trie


def decode_poem_with_model(model, poem_payload: bytes) -> str:
    chars, dict_tokens, sym_lz, trie = model
    pad = (poem_payload[0] >> 5) & 0x07
    end_bit = len(poem_payload) * 8 - pad
    bit_pos = 3

    def read_bit():
        nonlocal bit_pos
        b = (poem_payload[bit_pos >> 3] >> (7 - (bit_pos & 7))) & 1
        bit_pos += 1
        return b

    def read_bits(w):
        v = 0
        for _ in range(w):
            v = (v << 1) | read_bit()
        return v

    out = bytearray()
    while bit_pos < end_bit:
        node = trie
        while not isinstance(node, int):
            node = node[read_bit()]
        if node < 256:
            out.append(node)
        elif node < sym_lz:
            out.extend(dict_tokens[node - 256])
        else:
            dist = read_bits(10) + 1
            mlen = read_bits(4) + 5
            start = len(out) - dist
            for k in range(mlen):
                out.append(out[start + k])

    return preprocess_backward(decode_table_1b(bytes(out), chars))


# ==============================================================================
# 6. GERADOR DO PDF COMPACTO EM A4 (12 QRs NA BIBLIOTECA + POEMAS EM 6x8 / 2x2)
# ==============================================================================
def configurar_fonte_pdf():
    candidatos = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidatos:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("PoemaFont", path))
                return "PoemaFont", True
            except Exception:
                pass
    return "Helvetica", False


def limpar_texto_fonte(txt: str, is_ttf: bool) -> str:
    return txt if is_ttf else txt.encode("cp1252", errors="replace").decode("cp1252")


def fit_text(text: str, font_name: str, font_size: float, max_width: float) -> str:
    if pdfmetrics.stringWidth(text, font_name, font_size) <= max_width:
        return text
    ell = "..."
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if pdfmetrics.stringWidth(text[:mid] + ell, font_name, font_size) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo] + ell) if lo > 0 else ""


def draw_qr_vector(c, qr_obj, x_pt: float, y_pt: float, size_pt: float):
    w, _ = qr_obj.symbol_size(scale=1, border=0)
    mod = size_pt / w
    p = c.beginPath()
    for r_idx, row in enumerate(qr_obj.matrix_iter(scale=1, border=0)):
        ry = y_pt + size_pt - (r_idx + 1) * mod
        run_start = None
        for x, val in enumerate(row):
            if val:
                if run_start is None:
                    run_start = x
            elif run_start is not None:
                p.rect(x_pt + run_start * mod, ry, (x - run_start) * mod, mod)
                run_start = None
        if run_start is not None:
            p.rect(x_pt + run_start * mod, ry, (w - run_start) * mod, mod)
    c.setFillColorRGB(0, 0, 0)
    c.drawPath(p, stroke=0, fill=1)


def gerar_pdf_livro(pdf_path: Path, lib_chunks_str: list, poem_qrs: list):
    font_name, is_ttf = configurar_fonte_pdf()
    page_w, page_h = A4
    c = canvas.Canvas(str(pdf_path), pagesize=A4, pageCompression=1)
    c.setTitle("Poema² — Livro em QR Codes")

    # ---- PÁGINAS 1 e 2: BIBLIOTECA (6 QRs por página = grade 2x3) ----
    per_page = NUM_LIB_QRS // 2
    for page_idx in range(2):
        c.setFont(font_name, 8)
        c.setFillColorRGB(0.25, 0.25, 0.25)
        c.drawCentredString(
            page_w / 2,
            page_h - 9 * mm,
            f"Poema² — Biblioteca ({page_idx + 1}/2) · Escaneie os {NUM_LIB_QRS} códigos no site",
        )

        slice_qrs = lib_chunks_str[page_idx * per_page:(page_idx + 1) * per_page]
        margin_x = 12 * mm
        margin_top = 13 * mm
        margin_bottom = 8 * mm
        cell_w = (page_w - 2 * margin_x) / 2
        cell_h = (page_h - margin_top - margin_bottom) / 3

        for local_i, qstr in enumerate(slice_qrs):
            global_i = page_idx * per_page + local_i + 1
            col = local_i % 2
            row = local_i // 2
            box_x = margin_x + col * cell_w
            box_top = page_h - margin_top - row * cell_h

            c.setFont(font_name, 7.8)
            c.setFillColorRGB(0, 0, 0)
            c.drawCentredString(box_x + cell_w / 2, box_top - 3.8 * mm, f"Biblioteca {global_i}/{NUM_LIB_QRS}")

            qr_obj = segno.make_qr(qstr, error="l", mode="alphanumeric")
            qr_size = min(cell_w - 10 * mm, cell_h - 10 * mm)
            qr_x = box_x + (cell_w - qr_size) / 2
            qr_y = box_top - 6.0 * mm - qr_size
            draw_qr_vector(c, qr_obj, qr_x, qr_y, qr_size)

        c.showPage()

    # ---- PÁGINAS 3+: POEMAS EM GRADE 6x8 (V1..V11 = 1x1 | V12+ = 2x2) ----
    margin_x = 6 * mm
    margin_y = 7 * mm
    cell_w = (page_w - 2 * margin_x) / GRID_COLS
    cell_h = (page_h - 2 * margin_y) / GRID_ROWS

    items_to_draw = []
    count_small, count_large = 0, 0
    for item in poem_qrs:
        total_parts = len(item["qrs"])
        base_title = limpar_texto_fonte(f"{item['pid']}. {item['titulo']}", is_ttf)
        for p_idx, qstr in enumerate(item["qrs"], 1):
            label = base_title if total_parts == 1 else f"{base_title} [{p_idx}/{total_parts}]"
            qr_obj = segno.make_qr(qstr, error="l", mode="alphanumeric")
            ver = qr_obj.version
            span = 2 if (isinstance(ver, int) and ver >= DENSE_QR_VERSION_THRESHOLD) else 1
            if span == 1:
                count_small += 1
            else:
                count_large += 1
            items_to_draw.append((label, qr_obj, span))

    print(f"  Distribuição no PDF -> 1x1 (30mm): {count_small:,} QRs | 2x2 (63mm): {count_large:,} QRs")

    occ = [[False] * GRID_COLS for _ in range(GRID_ROWS)]
    poem_pages = 1 if items_to_draw else 0

    def find_slot(span: int):
        for r in range(GRID_ROWS - span + 1):
            for col in range(GRID_COLS - span + 1):
                if all(not occ[r + dr][col + dc] for dr in range(span) for dc in range(span)):
                    return r, col
        return None

    for idx_draw, (label, qr_obj, span) in enumerate(items_to_draw):
        slot = find_slot(span)
        if slot is None:
            c.showPage()
            poem_pages += 1
            occ = [[False] * GRID_COLS for _ in range(GRID_ROWS)]
            slot = (0, 0)

        r0, c0 = slot
        for dr in range(span):
            for dc in range(span):
                occ[r0 + dr][c0 + dc] = True

        box_x = margin_x + c0 * cell_w
        box_top = page_h - margin_y - r0 * cell_h
        box_w = span * cell_w
        box_h = span * cell_h

        font_sz = 5.0 if span == 1 else 7.2
        c.setFont(font_name, font_sz)
        c.setFillColorRGB(0.12, 0.12, 0.12)
        short_lbl = fit_text(label, font_name, font_sz, box_w - 2.0 * mm)
        c.drawCentredString(box_x + box_w / 2, box_top - 2.3 * mm, short_lbl)

        avail_w = box_w - 2.6 * mm
        avail_h = box_h - 5.1 * mm
        qr_size = min(avail_w, avail_h)
        qr_x = box_x + (box_w - qr_size) / 2
        qr_y = box_top - 3.8 * mm - qr_size
        draw_qr_vector(c, qr_obj, qr_x, qr_y, qr_size)

        if (idx_draw + 1) % 500 == 0 or (idx_draw + 1) == len(items_to_draw):
            print(f"  Renderizando QR codes no PDF: {idx_draw + 1}/{len(items_to_draw)}...", end="\r")

    if items_to_draw:
        c.showPage()
    c.save()
    return 2 + poem_pages


def baixar_arquivo(urls: list, dest: Path, min_bytes: int):
    if dest.exists() and dest.stat().st_size >= min_bytes:
        return True
    for url in urls:
        try:
            print(f"  Baixando {dest.name} ({url})...")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = resp.read()
            if len(data) >= min_bytes:
                dest.write_bytes(data)
                print(f"  -> {dest.name} salvo ({len(data)//1024} KB)!")
                return True
        except Exception as e:
            print(f"  [Aviso] Falha em {url}: {e}")
    return False


def baixar_leitores_offline(pwa_dir: Path):
    baixar_arquivo(
        [
            f"https://cdn.jsdelivr.net/npm/zxing-wasm@{ZXING_VERSION}/dist/iife/reader/index.js",
            f"https://unpkg.com/zxing-wasm@{ZXING_VERSION}/dist/iife/reader/index.js",
        ],
        pwa_dir / "zxing_reader.js",
        20_000,
    )
    baixar_arquivo(
        [
            f"https://cdn.jsdelivr.net/npm/zxing-wasm@{ZXING_VERSION}/dist/reader/zxing_reader.wasm",
            f"https://unpkg.com/zxing-wasm@{ZXING_VERSION}/dist/reader/zxing_reader.wasm",
        ],
        pwa_dir / "zxing_reader.wasm",
        300_000,
    )
    baixar_arquivo(
        [
            "https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.js",
            "https://unpkg.com/jsqr@1.4.0/dist/jsQR.js",
        ],
        pwa_dir / "jsQR.js",
        50_000,
    )


def main():
    t0 = time.perf_counter()
    print("=" * 78)
    print("  POEMA² — PDF LEGÍVEL + PWA OFFLINE COM ZXING-WASM & NITIDEZ")
    print("=" * 78)

    if OLD_HTML_DIR.exists():
        shutil.rmtree(OLD_HTML_DIR, ignore_errors=True)

    PWA_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/6] Gerando site PWA atualizado em 'pwa/'...")
    (PWA_DIR / "index.html").write_text(PWA_INDEX_HTML, encoding="utf-8")
    (PWA_DIR / "app.js").write_text(PWA_APP_JS, encoding="utf-8")
    (PWA_DIR / "manifest.json").write_text(PWA_MANIFEST_JSON, encoding="utf-8")
    (PWA_DIR / "sw.js").write_text(PWA_SW_JS, encoding="utf-8")
    (PWA_DIR / "icon.svg").write_text(PWA_ICON_SVG, encoding="utf-8")
    baixar_leitores_offline(PWA_DIR)

    print(f"[2/6] Lendo '{DB_PATH}'...")
    poemas, ignorados = carregar_banco(DB_PATH)
    print(f"  -> Poemas selecionados : {len(poemas):,}")
    print(f"  -> Textos > {MAX_POEM_ORIG_BYTES//1000}KB sep. : {ignorados}")

    print("[3/6] Comprimindo e montando Biblioteca compartilhada enxuta...")
    pre_texts = [preprocess_forward(p["texto"]) for p in poemas]
    lib_blob, chars, dict_tokens, sym_lz, huff_enc, tok_poems = build_shared_library(pre_texts, MAX_LIB_BYTES)
    print(f"  -> Biblioteca pronta: {len(lib_blob):,} B ({len(dict_tokens)} blocos BPE) -> {len(lib_blob)//NUM_LIB_QRS} B por QR!")

    print("[4/6] Auditando 100% dos poemas via Base45 + Biblioteca serializada...")
    audit_model = parse_lib_blob_for_audit(lib_blob)
    poem_qrs, total_orig, total_comp, multi_count = [], 0, 0, 0

    for pid, (p, toks) in enumerate(zip(poemas, tok_poems), 1):
        comp_bytes = compress_poem_tokens(toks, sym_lz, huff_enc)
        if len(comp_bytes) <= MAX_CHUNK_BYTES:
            qrs = ["P:" + b45_encode(comp_bytes)]
            merged = b45_decode(qrs[0][2:])
        else:
            multi_count += 1
            parts = [comp_bytes[i:i + MAX_CHUNK_BYTES] for i in range(0, len(comp_bytes), MAX_CHUNK_BYTES)]
            qrs = [f"M{pid}/{k + 1}/{len(parts)}:" + b45_encode(part) for k, part in enumerate(parts)]
            merged = b"".join(b45_decode(q.split(":", 1)[1]) for q in qrs)

        if decode_poem_with_model(audit_model, merged) != p["texto"]:
            raise AssertionError(f"Falha de reconstrução exata no poema #{pid}: {p['titulo']}")

        orig_len = len(p["texto"].encode("utf-8"))
        total_orig += orig_len
        total_comp += len(comp_bytes)
        poem_qrs.append({
            "pid": pid,
            "titulo": p["titulo"],
            "autor": p["autor"],
            "qrs": qrs,
        })

    reducao = (1.0 - total_comp / total_orig) * 100.0
    print(f"  -> 100% validados! Redução: {reducao:.2f}% | Em 1 QR: {len(poem_qrs)-multi_count:,} | Multi-QR: {multi_count}")

    chunk_size = (len(lib_blob) + NUM_LIB_QRS - 1) // NUM_LIB_QRS
    lib_chunks_str = [
        f"L{idx + 1}/{NUM_LIB_QRS}:" + b45_encode(lib_blob[idx * chunk_size:(idx + 1) * chunk_size])
        for idx in range(NUM_LIB_QRS)
    ]

    print("[5/6] Sincronizando Biblioteca exata em 'pwa/lib_default.js'...")
    (PWA_DIR / "lib_default.js").write_text(
        f"window.DEFAULT_LIBRARY_CHUNKS = {json.dumps(lib_chunks_str, ensure_ascii=True)};\n",
        encoding="utf-8",
    )

    print(f"[6/6] Gerando PDF '{PDF_PATH}' (Págs 1-2: {NUM_LIB_QRS} QRs | Págs 3+: 6x8 / 2x2)...")
    total_pages = gerar_pdf_livro(PDF_PATH, lib_chunks_str, poem_qrs)
    pdf_mb = PDF_PATH.stat().st_size / (1024 * 1024)

    print("\n" + "=" * 78)
    print(f"  CONCLUÍDO em {time.perf_counter() - t0:.1f}s!")
    print("=" * 78)
    print(f"  Livro PDF : {PDF_PATH.resolve()} ({total_pages} páginas | {pdf_mb:.1f} MB)")
    print(f"  PWA Pasta : {PWA_DIR.resolve()}")
    print("\n  Próximo passo para atualizar no celular:")
    print("    git add pwa/ construir_poema2.py")
    print('    git commit -m "Leitor ZXing WASM + PDF mais legivel"')
    print("    git push")


if __name__ == "__main__":
    main()