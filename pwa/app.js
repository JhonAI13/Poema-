(function () {
  const LIB_KEY = "poema2_lib_v5";
  const SRC_KEY = "poema2_src_v5";
  const B45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:";
  const B45_MAP = Object.fromEntries([...B45].map((c, i) => [c, i]));

  let model = null;
  let libParts = {};
  let libTotal = 0;
  let poemParts = { id: null, total: 0, parts: {} };
  let stream = null;
  let scanning = false;
  let timer = null;

  const $badge = document.getElementById("lib-badge");
  const $libInfo = document.getElementById("lib-info");
  const $libSlots = document.getElementById("lib-slots");
  const $poemSlots = document.getElementById("poem-slots");
  const $status = document.getElementById("scan-status");
  const $video = document.getElementById("cam");
  const $cvs = document.getElementById("cvs");
  const ctx = $cvs.getContext("2d", { willReadFrequently: true });
  const $poemSec = document.getElementById("poem-sec");
  const $poemOut = document.getElementById("poem-out");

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
    if (!txt) return;
    try {
      if (txt.startsWith("L")) {
        const m = txt.match(/^L(\d+)\/(\d+):(.*)$/);
        if (!m) throw new Error("QR de biblioteca inválido.");
        const idx = Number(m[1]), tot = Number(m[2]);
        if (libTotal !== tot) libParts = {};
        libTotal = tot;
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
        return;
      }

      if (!model) {
        $status.textContent = "Carregue os QR codes da Biblioteca primeiro.";
        return;
      }

      if (txt.startsWith("P:")) {
        poemParts = { id: null, total: 0, parts: {} };
        const bytes = b45Decode(txt.slice(2));
        $poemOut.textContent = decodePoem(bytes, model);
        $poemSec.hidden = false;
        $status.textContent = "Poema lido!";
        renderUI(localStorage.getItem(SRC_KEY) || "Pronta");
        stopCam();
        return;
      }

      if (txt.startsWith("M")) {
        const m = txt.match(/^M(\d+)\/(\d+)\/(\d+):(.*)$/);
        if (!m) throw new Error("QR multi-parte inválido.");
        const pid = m[1], idx = Number(m[2]), tot = Number(m[3]);
        if (poemParts.id !== pid || poemParts.total !== tot) poemParts = { id: pid, total: tot, parts: {} };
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
        return;
      }

      $status.textContent = "QR Code não reconhecido.";
    } catch (err) {
      $status.textContent = "Erro: " + err.message;
    }
  }

  let nativeDetector = null;
  if ("BarcodeDetector" in window) {
    try { nativeDetector = new BarcodeDetector({ formats: ["qr_code"] }); } catch (_) {}
  }

  async function detect() {
    // 1. Tenta leitor nativo do Android/Chrome primeiro (muito superior para QRs densos)
    if (nativeDetector) {
      try {
        const res = await nativeDetector.detect($cvs);
        if (res.length) return res[0].rawValue;
      } catch (_) {}
    }
    // 2. Fallback: jsQR
    if (typeof window.jsQR === "function") {
      const imgData = ctx.getImageData(0, 0, $cvs.width, $cvs.height);
      const r = window.jsQR(imgData.data, imgData.width, imgData.height, { inversionAttempts: "attemptBoth" });
      if (r && r.data) return r.data;
    }
    return null;
  }

  async function loop() {
    if (!scanning) return;
    let wait = 160;
    if ($video.readyState === $video.HAVE_ENOUGH_DATA) {
      // Recorta apenas o quadrado central (65%) para isolar 1 QR code na grade 6x8
      const vw = $video.videoWidth, vh = $video.videoHeight;
      const crop = Math.round(Math.min(vw, vh) * 0.65);
      const sx = Math.round((vw - crop) / 2);
      const sy = Math.round((vh - crop) / 2);
      const outSz = Math.min(crop, 900);
      $cvs.width = outSz;
      $cvs.height = outSz;
      ctx.drawImage($video, sx, sy, crop, crop, 0, 0, outSz, outSz);

      const found = await detect();
      if (found) {
        await onQr(found);
        if (!scanning) return;
        wait = 950;
      }
    }
    if (scanning) timer = setTimeout(loop, wait);
  }

  function stopCam() {
    scanning = false;
    if (timer) { clearTimeout(timer); timer = null; }
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    $video.classList.remove("on");
    document.getElementById("btn-cam").textContent = "Abrir Câmera";
  }

  document.getElementById("btn-cam").addEventListener("click", async () => {
    if (scanning) { stopCam(); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      $status.textContent = "Câmera ao vivo exige HTTPS/localhost. Use 'Tirar Foto / Imagem'.";
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }
      });
      $video.srcObject = stream;
      await $video.play();
      $video.classList.add("on");
      scanning = true;
      document.getElementById("btn-cam").textContent = "Parar Câmera";
      const engine = nativeDetector ? "Nativo" : (typeof window.jsQR === "function" ? "jsQR" : "Nenhum!");
      $status.textContent = `Centralize 1 QR na câmera (Motor: ${engine})...`;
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
      const s = Math.min(1, 2000 / Math.max(img.width, img.height));
      $cvs.width = Math.round(img.width * s);
      $cvs.height = Math.round(img.height * s);
      ctx.drawImage(img, 0, 0, $cvs.width, $cvs.height);
      const found = await detect();
      URL.revokeObjectURL(img.src);
      if (found) await onQr(found);
      else $status.textContent = "Nenhum QR encontrado na foto. Tente enquadrar só 1 QR de perto.";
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