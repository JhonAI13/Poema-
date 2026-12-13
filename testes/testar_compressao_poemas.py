# -*- coding: utf-8 -*-
"""
Poema² v3 - Refinamento do Vencedor:
  1) Testa dicionários Zstd de 20 KB até 40 KB (preenchendo os 15 KB reais das 2 páginas)
  2) Remove o Magic Number fixo de 4 bytes do Zstd (-4 bytes por poema!)
  3) Sobe para level=22 (--ultra) + [Foco5%] + Auditoria dos maiores poemas
"""

import os
import sys
import json
import time
import lzma
import sqlite3
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    import zstandard as zstd
except ImportError:
    print("ERRO: Este script precisa do pacote 'zstandard'. Instale com: pip install zstandard")
    sys.exit(1)


# ==============================================================================
# 1. CONFIGURAÇÕES
# ==============================================================================
DB_PATH = "poemas_selecionados.db"
REPORT_JSON = "resultado_refinado.json"

MAX_LIB_BYTES = 15_000          # Orçamento das 2 primeiras páginas
TARGET_QR_VERSION = 30          # Meta: caber em 1 QR V30-M (1.370 B) — ajuste se quiser 15, 20 ou 40

QR_CAPACITIES_M = {
    1: 14, 2: 26, 3: 42, 4: 62, 5: 84, 6: 106, 7: 122, 8: 152, 9: 180, 10: 213,
    12: 287, 15: 412, 20: 666, 25: 998, 30: 1370, 35: 1806, 40: 2331,
}
V40_L_CAPACITY = 2953           # Referência se usar correção de erro L (7%)

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
HARD_TOP_RATIO = 0.05
HARD_WEIGHT_MULT = 6
MAX_WORKERS = max(1, min(10, (os.cpu_count() or 4) - 2))


# ==============================================================================
# 2. LEITURA SEGURA DO BANCO (TEXTO + TÍTULO)
# ==============================================================================
def carregar_poemas(db_path: str):
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Banco não encontrado: {os.path.abspath(db_path)}")

    uri = f"file:{os.path.abspath(db_path)}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        tabelas = [r[0] for r in cur.fetchall()]
        tabela = "poemas" if "poemas" in tabelas else tabelas[0]

        cur.execute(f"PRAGMA table_info({tabela})")
        colunas = [r[1] for r in cur.fetchall()]
        candidatos = ["texto", "poema", "conteudo", "corpo", "text", "content", "verso", "versos"]
        col_texto = next((c for c in candidatos if c.lower() in [x.lower() for x in colunas]), None)

        if col_texto is None:
            melhor_col, melhor_media = None, -1
            for c in colunas:
                try:
                    cur.execute(f"SELECT AVG(LENGTH({c})) FROM {tabela} WHERE typeof({c})='text'")
                    media = cur.fetchone()[0]
                    if media and media > melhor_media:
                        melhor_media, melhor_col = media, c
                except sqlite3.Error:
                    continue
            col_texto = melhor_col

        col_titulo = next((c for c in colunas if c.lower() in ("titulo", "title", "nome")), None)
        sel = f"{col_texto}" + (f", {col_titulo}" if col_titulo else "")
        cur.execute(f"SELECT {sel} FROM {tabela} WHERE {col_texto} IS NOT NULL AND LENGTH(TRIM({col_texto})) > 0")

        poemas, titulos = [], []
        for row in cur.fetchall():
            txt = row[0]
            if isinstance(txt, bytes):
                txt = txt.decode("utf-8", errors="replace")
            if txt and txt.strip():
                poemas.append(txt)
                titulos.append(str(row[1]).strip() if col_titulo and row[1] else f"Poema #{len(poemas)}")
        return poemas, titulos
    finally:
        conn.close()


# ==============================================================================
# 3. REGRAS VENCEDORAS (CASE -> PUNCT -> QU) + TABLE_1B
# ==============================================================================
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


def _is_foldable_alpha(ch: str) -> bool:
    if len(ch) != 1 or not ch.isalpha():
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

    out = [mode]
    expect_upper = True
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
    mode = text[0]
    out, expect_upper, n, i = [], True, len(text), 1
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


def preprocess_forward(text: str) -> str:
    return apply_qu(apply_punct_space(apply_smart_case(text)))


def preprocess_backward(text: str) -> str:
    return revert_smart_case(revert_punct_space(revert_qu(text)))


# ==============================================================================
# 4. WORKER PARALELO (COM EMPACOTAMENTO REAL DA BIBLIOTECA DAS 2 PÁGINAS)
# ==============================================================================
_G_POEMS = []
_G_PRE_TEXTS = []
_G_HARD_INDICES = set()
_G_RAW_BYTES = []
_G_QR_LIMIT = 1370
_G_MAX_LIB = 15000


def _init_worker(poems, pre_texts, hard_indices, raw_bytes, qr_limit, max_lib):
    global _G_POEMS, _G_PRE_TEXTS, _G_HARD_INDICES, _G_RAW_BYTES, _G_QR_LIMIT, _G_MAX_LIB
    _G_POEMS = poems
    _G_PRE_TEXTS = pre_texts
    _G_HARD_INDICES = hard_indices
    _G_RAW_BYTES = raw_bytes
    _G_QR_LIMIT = qr_limit
    _G_MAX_LIB = max_lib


def avaliar_zstd_cfg(cfg):
    dict_size, level, focus_hard, strip_magic = cfg
    t0 = time.perf_counter()
    try:
        # 1. Tabela 1 byte
        freq = Counter()
        for idx, t in enumerate(_G_PRE_TEXTS):
            w = HARD_WEIGHT_MULT if (focus_hard and idx in _G_HARD_INDICES) else 1
            if w == 1:
                freq.update(t)
            else:
                for ch, c in Counter(t).items():
                    freq[ch] += c * w

        chars = [ch for ch, _ in freq.most_common(255)]
        char_to_id = {ch: idx for idx, ch in enumerate(chars)}
        stage_bytes = [encode_table_1b(t, char_to_id) for t in _G_PRE_TEXTS]

        # 2. Amostras para o dicionário Zstd
        samples = []
        for idx, b in enumerate(stage_bytes):
            if len(b) >= 8:
                w = HARD_WEIGHT_MULT if (focus_hard and idx in _G_HARD_INDICES) else 1
                samples.extend([b] * min(w, 4))

        dict_obj = zstd.train_dictionary(dict_size, samples)

        # 3. Empacota A BIBLIOTECA REAL (Tabela 1B + Dicionário Zstd) com LZMA máximo
        tbl_bytes = json.dumps(chars, ensure_ascii=False).encode("utf-8")
        raw_dict = dict_obj.as_bytes()
        packed_lib = len(tbl_bytes).to_bytes(4, "big") + tbl_bytes + raw_dict
        lib_blob = lzma.compress(packed_lib, preset=9)
        lib_bytes = len(lib_blob)

        # 4. Comprime todos os poemas (sem content_size, sem checksum, sem dict_id)
        cctx = zstd.ZstdCompressor(
            level=level,
            dict_data=dict_obj,
            write_content_size=False,
            write_checksum=False,
            write_dict_id=False,
        )

        compressed_list = []
        for b in stage_bytes:
            comp = cctx.compress(b)
            if strip_magic:
                if not comp.startswith(ZSTD_MAGIC):
                    return {"ok": False, "cfg": cfg, "erro": "Frame Zstd sem magic number esperado"}
                comp = comp[4:]
            compressed_list.append(comp)

        # 5. PROVA REAL DE LEITURA: reconstrói o decodificador DO ZERO usando só lib_blob!
        unpacked = lzma.decompress(lib_blob)
        t_len = int.from_bytes(unpacked[:4], "big")
        dec_chars = json.loads(unpacked[4:4 + t_len].decode("utf-8"))
        dec_dict = zstd.ZstdCompressionDict(unpacked[4 + t_len:])
        dctx = zstd.ZstdDecompressor(dict_data=dec_dict)

        for orig_txt, payload in zip(_G_POEMS, compressed_list):
            frame = (ZSTD_MAGIC + payload) if strip_magic else payload
            rec_b = dctx.decompressobj().decompress(frame)
            rec_t = preprocess_backward(decode_table_1b(rec_b, dec_chars))
            if rec_t != orig_txt:
                return {"ok": False, "cfg": cfg, "erro": "Falha na reconstrução exata!"}

        sizes = [len(c) for c in compressed_list]
        total_orig = sum(_G_RAW_BYTES)
        total_comp = sum(sizes)
        overflow_count = sum(1 for s in sizes if s > _G_QR_LIMIT)
        overflow_excess = sum(max(0, s - _G_QR_LIMIT) for s in sizes)

        fits_by_qr = {v: sum(1 for s in sizes if s <= cap) for v, cap in QR_CAPACITIES_M.items()}
        fits_v40_l = sum(1 for s in sizes if s <= V40_L_CAPACITY)

        return {
            "ok": True,
            "cfg": cfg,
            "label": (
                f"ZSTD(dict={dict_size//1000}K, lvl={level}"
                f"{', -4B_Magic' if strip_magic else ''}"
                f"{', Foco5%' if focus_hard else ''})"
            ),
            "lib_bytes": lib_bytes,
            "lib_fits": lib_bytes <= _G_MAX_LIB,
            "total_orig": total_orig,
            "total_comp": total_comp,
            "reducao_pct": (1.0 - total_comp / total_orig) * 100.0,
            "overflow_count": overflow_count,
            "overflow_pct": (overflow_count / len(sizes)) * 100.0,
            "overflow_excess": overflow_excess,
            "avg_poem_bytes": total_comp / len(sizes),
            "max_poem_bytes": max(sizes),
            "fits_by_qr": fits_by_qr,
            "fits_v40_l": fits_v40_l,
            "sizes": sizes,
            "tempo_s": round(time.perf_counter() - t0, 2),
        }
    except Exception as exc:
        return {"ok": False, "cfg": cfg, "erro": f"{type(exc).__name__}: {exc}"}


def self_test():
    txt = "Quero cantar à noite!! Que lua, meu coração — 3,14?\nFim."
    pre = preprocess_forward(txt)
    assert preprocess_backward(pre) == txt, "Falha no pré-processamento!"

    b = pre.encode("utf-8")
    samples = [b * 4] * 12
    d_obj = zstd.train_dictionary(512, samples)
    packed = b"\x00\x00\x00\x02[]" + d_obj.as_bytes()
    blob = lzma.compress(packed, preset=9)

    cctx = zstd.ZstdCompressor(level=22, dict_data=d_obj, write_content_size=False, write_checksum=False, write_dict_id=False)
    comp = cctx.compress(b)
    assert comp.startswith(ZSTD_MAGIC)
    comp_magicless = comp[4:]

    unpacked = lzma.decompress(blob)
    dec_dict = zstd.ZstdCompressionDict(unpacked[6:])
    dctx = zstd.ZstdDecompressor(dict_data=dec_dict)
    rec = dctx.decompressobj().decompress(ZSTD_MAGIC + comp_magicless)
    assert rec == b


def main():
    print("=" * 95)
    print("  POEMA² v3 — REFINAMENTO DO VENCEDOR (DICIONÁRIO MAIOR + LEVEL 22 + SEM MAGIC 4B)")
    print("=" * 95)
    self_test()

    poemas, titulos = carregar_poemas(DB_PATH)
    raw_bytes = [len(p.encode("utf-8")) for p in poemas]
    n_poems = len(poemas)
    pre_texts = [preprocess_forward(p) for p in poemas]

    sorted_idx = sorted(range(n_poems), key=lambda i: raw_bytes[i], reverse=True)
    hard_indices = set(sorted_idx[:max(1, int(n_poems * HARD_TOP_RATIO))])

    qr_limit = QR_CAPACITIES_M[TARGET_QR_VERSION]
    print(f"Poemas: {n_poems:,} ({sum(raw_bytes):,} B) | Orçamento Lib: {MAX_LIB_BYTES:,} B | Alvo: QR V{TARGET_QR_VERSION}-M (<= {qr_limit} B)")

    configs = []
    # Referência anterior (20k, lvl 19, com magic)
    configs.append((20000, 19, False, False))
    # Nova bateria: 20k a 40k, level 19 e 22, normal e Foco5%, sem os 4B do magic number
    for dsz in (20000, 24000, 28000, 32000, 36000, 40000):
        for lvl in (19, 22):
            for focus in (False, True):
                configs.append((dsz, lvl, focus, True))

    print(f"Testando {len(configs)} configurações em {MAX_WORKERS} workers...\n")
    t_start = time.perf_counter()
    results, errors = [], []

    with ProcessPoolExecutor(
        max_workers=MAX_WORKERS,
        initializer=_init_worker,
        initargs=(poemas, pre_texts, hard_indices, raw_bytes, qr_limit, MAX_LIB_BYTES),
    ) as pool:
        futures = {pool.submit(avaliar_zstd_cfg, cfg): cfg for cfg in configs}
        for done, fut in enumerate(as_completed(futures), 1):
            res = fut.result()
            (results if res.get("ok") else errors).append(res)
            print(f"  Progresso: {done}/{len(configs)}...", end="\r")

    print(f"\nConcluído em {time.perf_counter() - t_start:.1f}s | Válidos: {len(results)} | Erros: {len(errors)}")
    if errors:
        for e in errors[:5]:
            print(f"  [ERRO] {e['cfg']} -> {e['erro']}")
    if not results:
        return

    results.sort(
        key=lambda r: (
            not r["lib_fits"],
            r["overflow_count"],
            r["overflow_excess"],
            r["total_comp"],
        )
    )

    print("\n" + "=" * 112)
    print(f"RANKING (Meta: Lib <= {MAX_LIB_BYTES:,} B | Poema <= {qr_limit} B [QR V{TARGET_QR_VERSION}-M])")
    print("=" * 112)
    print(f"{'#':>2} | {'Lib(B)':>7} | {'Cabe':>4} | {'Estouro':>12} | {'Redução':>7} | {'Média':>6} | {'Máx':>6} | Configuração")
    print("-" * 112)
    for rank, r in enumerate(results[:15], 1):
        print(
            f"{rank:>2} | {r['lib_bytes']:>7,} | {'SIM' if r['lib_fits'] else 'NÃO':>4} | "
            f"{r['overflow_count']:>5} ({r['overflow_pct']:4.1f}%) | {r['reducao_pct']:>6.2f}% | "
            f"{r['avg_poem_bytes']:>6.1f} | {r['max_poem_bytes']:>6} | {r['label']}"
        )

    best = results[0]
    print("\n" + "-" * 112)
    print(f"MELHOR RECEITA FINAL: {best['label']}")
    print(f"  Biblioteca (2 págs): {best['lib_bytes']:,} / {MAX_LIB_BYTES:,} bytes ({'CABE!' if best['lib_fits'] else 'PASSOU!'})")
    print(f"  Redução global     : {best['reducao_pct']:.2f}% ({best['total_orig']:,} B -> {best['total_comp']:,} B)")
    print("  Cobertura por QR Code:")
    for v in (8, 12, 15, 20, 25, 30, 35, 40):
        qtd = best["fits_by_qr"][v]
        print(f"    - QR V{v:<2}-M (<= {QR_CAPACITIES_M[v]:>4} B): {qtd:>5}/{n_poems} ({qtd/n_poems*100:5.2f}%)")
    print(f"    - QR V40-L (<= {V40_L_CAPACITY:>4} B): {best['fits_v40_l']:>5}/{n_poems} ({best['fits_v40_l']/n_poems*100:5.2f}%)")

    # Auditoria dos 10 maiores poemas após a compressão vencedora
    best_sizes = best["sizes"]
    top10_idx = sorted(range(n_poems), key=lambda i: best_sizes[i], reverse=True)[:10]
    print("\nAUDITORIA DOS 10 MAIORES POEMAS DO BANCO (pós-compressão):")
    print(f"  {'Orig(B)':>8} -> {'Comp(B)':>8} | {'Red%':>6} | Título / Início")
    for idx in top10_idx:
        o, c = raw_bytes[idx], best_sizes[idx]
        red = (1 - c / o) * 100
        preview = titulos[idx][:42].replace("\n", " ")
        print(f"  {o:>8,} -> {c:>8,} | {red:5.1f}% | {preview}")

    # Remove lista grande de tamanhos antes de salvar JSON
    export_data = [{k: v for k, v in r.items() if k != "sizes"} for r in results]
    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(export_data, f, ensure_ascii=False, indent=2)
    print(f"\nRelatório salvo em: {REPORT_JSON}")


if __name__ == "__main__":
    main()