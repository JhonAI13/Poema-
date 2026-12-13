#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Análise completa de viabilidade de transformar poemas_selecionados.db em um livro de QR Codes
com dicionário de compressão nas 2 primeiras páginas e diagramação adaptativa (tamanhos mistos).
"""

import argparse
import csv
import math
import re
import sqlite3
import sys
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

try:
    import zstandard as zstd
    TEM_ZSTD = True
except ImportError:
    TEM_ZSTD = False


# ==============================================================================
# TABELA OFICIAL ISO/IEC 18004 — CAPACIDADE MODO ALFANUMÉRICO (Base45)
# Nível de Correção de Erro M (~15% de recuperação — recomendado para papel)
# Índice 1..40 -> máximo de caracteres alfanuméricos (0-9, A-Z, espaço, $%*+-./:)
# ==============================================================================
QR_CAP_ALNUM_M = {
    1: 20,    2: 38,    3: 61,    4: 90,    5: 122,
    6: 154,   7: 178,   8: 221,   9: 262,   10: 311,
    11: 366,  12: 419,  13: 483,  14: 528,  15: 600,
    16: 656,  17: 734,  18: 816,  19: 909,  20: 970,
    21: 1035, 22: 1134, 23: 1248, 24: 1326, 25: 1451,
    26: 1542, 27: 1637, 28: 1732, 29: 1839, 30: 1994,
    31: 2113, 32: 2238, 33: 2369, 34: 2506, 35: 2632,
    36: 2780, 37: 2894, 38: 3054, 39: 3220, 40: 3391,
}

# Capacidade em bytes no nível L (7%) caso queira comparação de limite máximo
QR_CAP_ALNUM_L = {
    40: 4296
}

# Dimensões físicas dos 4 Tiers de QR Code (calculados para módulo padrão 0.45 mm + zona de silêncio + legenda)
# Cada Tier define: (versao_max, label, modulos_lado, folga_e_legenda_w_cm, folga_e_legenda_h_cm)
TIERS_BASE = [
    ("P",  8,  49, 0.70, 1.30),   # Pequeno:  V1-V8   (até 221 chars Base45  ~147 B) -> ~2.9 x 3.5 cm
    ("M",  14, 73, 0.70, 1.30),   # Médio:    V9-V14  (até 528 chars Base45  ~352 B) -> ~4.0 x 4.6 cm
    ("G",  21, 101, 0.85, 1.45),  # Grande:   V15-V21 (até 1035 chars Base45 ~690 B) -> ~5.4 x 6.0 cm
    ("XG", 28, 129, 0.40, 1.00),  # ExtraG:   V22-V28 (até 1732 chars Base45 ~1154 B)-> ~6.2 x 6.8 cm
]

# Formatos de livro (largura útil x altura útil em cm, já descontando margens de encadernação/corte)
FORMATOS_LIVRO = {
    "16x23": (12.6, 19.2),  # Livro literário padrão brasileiro (16 x 23 cm)
    "A5":    (11.6, 17.6),  # Formato bolso/A5 (14.8 x 21 cm)
    "A4":    (17.6, 25.7),  # Formato catálogo/álbum (21 x 29.7 cm)
}


def base45_len(n_bytes: int) -> int:
    """Tamanho exato em caracteres alfanuméricos após codificação Base45."""
    return (n_bytes // 2) * 3 + (2 if n_bytes % 2 else 0)


def max_bytes_para_versao(versao: int) -> int:
    """Máximo de bytes binários que cabem em Base45 na versão informada (EC-M)."""
    cap_chars = QR_CAP_ALNUM_M[versao]
    return (cap_chars // 3) * 2 + (1 if (cap_chars % 3) == 2 else 0)


def versao_qr_para_bytes(n_bytes_com_header: int, max_version: int = 28) -> int:
    """Retorna a menor versão QR (1..40) em EC-M capaz de guardar n_bytes em Base45, ou 0 se exceder max_version."""
    b45 = base45_len(n_bytes_com_header)
    for v in range(1, max_version + 1):
        if QR_CAP_ALNUM_M[v] >= b45:
            return v
    return 0


# ==============================================================================
# AUTO-DESCOBERTA DO SCHEMA SQLITE
# ==============================================================================
def carregar_banco(db_path: Path):
    if not db_path.exists():
        sys.exit(f"ERRO: Banco '{db_path}' não encontrado.")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    tabelas = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "poemas" not in tabelas:
        sys.exit(f"ERRO: Tabela 'poemas' não encontrada. Tabelas existentes: {sorted(tabelas)}")

    cols_poemas = {r["name"] for r in cur.execute("PRAGMA table_info(poemas)").fetchall()}

    def escolher(opcoes, disponiveis, obrigatorio=True):
        for op in opcoes:
            if op in disponiveis:
                return op
        if obrigatorio:
            sys.exit(f"ERRO: Nenhuma das colunas {opcoes} encontrada em {sorted(disponiveis)}")
        return None

    col_texto = escolher(["texto", "conteudo", "poema", "corpo", "body"], cols_poemas)
    col_titulo = escolher(["titulo", "title", "nome"], cols_poemas, obrigatorio=False)
    col_versos = escolher(["versos", "num_versos", "qtd_versos", "linhas"], cols_poemas, obrigatorio=False)

    tem_autores = "autores" in tabelas
    if tem_autores and "autor_id" in cols_poemas:
        cols_autores = {r["name"] for r in cur.execute("PRAGMA table_info(autores)").fetchall()}
        col_aut_nome = escolher(["nome", "autor", "name"], cols_autores)
        col_aut_pais = escolher(["pais", "origem", "nacionalidade", "country"], cols_autores, obrigatorio=False)
        pais_expr = f"COALESCE(a.{col_aut_pais}, '')" if col_aut_pais else "''"
        titulo_expr = f"COALESCE(p.{col_titulo}, '')" if col_titulo else "''"
        versos_expr = f"p.{col_versos}" if col_versos else "NULL"

        sql = f"""
            SELECT
                p.id AS id,
                a.id AS autor_id,
                a.{col_aut_nome} AS autor,
                {pais_expr} AS pais,
                {titulo_expr} AS titulo,
                COALESCE(p.{col_texto}, '') AS texto,
                {versos_expr} AS versos
            FROM poemas p
            JOIN autores a ON p.autor_id = a.id
            ORDER BY a.{col_aut_nome}, p.id
        """
    else:
        col_aut_direto = escolher(["autor", "autor_normalizado", "author"], cols_poemas)
        col_pais_direto = escolher(["pais", "origem", "nacionalidade"], cols_poemas, obrigatorio=False)
        pais_expr = f"COALESCE({col_pais_direto}, '')" if col_pais_direto else "''"
        titulo_expr = f"COALESCE({col_titulo}, '')" if col_titulo else "''"
        versos_expr = f"{col_versos}" if col_versos else "NULL"

        sql = f"""
            SELECT
                id AS id,
                0 AS autor_id,
                {col_aut_direto} AS autor,
                {pais_expr} AS pais,
                {titulo_expr} AS titulo,
                COALESCE({col_texto}, '') AS texto,
                {versos_expr} AS versos
            FROM poemas
            ORDER BY {col_aut_direto}, id
        """

    rows = [dict(r) for r in cur.execute(sql).fetchall()]
    conn.close()
    return rows


# ==============================================================================
# CONSTRUTOR DE DICIONÁRIO PARA ZLIB (32 KB) — ESTRATÉGIA OTIMIZADA PARA POESIA
# ==============================================================================
def construir_dicionario_zlib(poemas: list, dict_size: int = 32768) -> bytes:
    """
    Constrói um dicionário de 32 KB para zlib.compressobj(zdict=...).
    No algoritmo Deflate/zlib, tokens colocados NO FINAL do buffer zdict
    têm distância menor e comprimem melhor. Portanto, ordenamos os tokens
    do menos frequente para o MAIS frequente no final do buffer!
    """
    freq_tokens = Counter()
    freq_pares = Counter()

    # Regex captura palavras com pontuação/quebra adjacente e palavras puras
    re_tok = re.compile(r"\S+\s*|\n+")

    for p in poemas:
        bloco = (p["titulo"] + "\n" + p["texto"]) if p["titulo"] else p["texto"]
        tokens = re_tok.findall(bloco)
        for t in tokens:
            if len(t) >= 3:
                freq_tokens[t] += 1
        # Também captura bigramas comuns (ex: "de um ", "que não ", "na minha ")
        for i in range(len(tokens) - 1):
            par = tokens[i] + tokens[i + 1]
            if 5 <= len(par) <= 28:
                freq_pares[par] += 1

    # Pontuação por economia real estimada: (freq - 1) * (len_bytes - 2)
    candidatos = []
    vistos = set()

    for tok, cnt in freq_tokens.most_common(14000):
        if cnt < 3:
            continue
        b = tok.encode("utf-8")
        if len(b) >= 3 and b not in vistos:
            score = (cnt - 1) * max(1, len(b) - 2)
            candidatos.append((score, b))
            vistos.add(b)

    for par, cnt in freq_pares.most_common(8000):
        if cnt < 5:
            continue
        b = par.encode("utf-8")
        if len(b) >= 5 and b not in vistos:
            score = (cnt - 1) * max(1, len(b) - 3)
            candidatos.append((score, b))
            vistos.add(b)

    # Ordena do MAIOR score para selecionar os melhores que cabem em 32 KB
    candidatos.sort(key=lambda x: x[0], reverse=True)

    selecionados = []
    total = 0
    for score, b in candidatos:
        if total + len(b) > dict_size:
            continue
        selecionados.append(b)
        total += len(b)
        if total >= dict_size - 8:
            break

    # Inverte para colocar os tokens MAIS quentes no FINAL do buffer de 32 KB
    selecionados.reverse()
    zdict = b"".join(selecionados)
    return zdict[-dict_size:]


# ==============================================================================
# SIMULADOR DE DIAGRAMAÇÃO ADAPTATIVA (BIN-PACKING POR LINHAS NA PÁGINA)
# ==============================================================================
def obter_tier_e_dimensoes(qr_version: int, modulo_mm: float, max_qr_version: int):
    """Retorna (tier_nome, largura_celula_cm, altura_celula_cm) para uma versão QR."""
    # Ajusta os 4 tiers proporcionalmente caso o usuário altere max_qr_version
    tiers = list(TIERS_BASE)
    if max_qr_version != 28:
        tiers[-1] = ("XG", max_qr_version, 4 * max_qr_version + 17, 0.40, 1.00)

    for nome, v_max, mod_ref, folga_w, folga_h in tiers:
        if qr_version <= v_max:
            # Tamanho real do QR do limite superior do tier (padroniza a grade visual!)
            qr_cm = (mod_ref * modulo_mm) / 10.0
            return nome, qr_cm + folga_w, qr_cm + folga_h

    # Fallback se passar do último tier
    mod_real = 4 * qr_version + 17
    qr_cm = (mod_real * modulo_mm) / 10.0
    return "XG", qr_cm + 0.40, qr_cm + 1.00


def simular_paginas_adaptativas(
    itens_dimensoes: list,
    largura_util_cm: float,
    altura_util_cm: float,
    ordenar_por_tamanho: bool = True,
) -> int:
    """
    Simula o posicionamento real dos QR Codes linha a linha (Shelf Next-Fit)
    em uma página com largura_util_cm x altura_util_cm.
    Se ordenar_por_tamanho=True, agrupa QRs pequenos juntos dentro do capítulo do autor,
    evitando desperdício vertical quando um QR grande fica ao lado de um pequeno.
    """
    if not itens_dimensoes:
        return 0

    itens = sorted(itens_dimensoes, key=lambda x: (x[1], x[0])) if ordenar_por_tamanho else list(itens_dimensoes)

    paginas = 1
    x_atual = 0.0
    y_atual = 0.0
    altura_linha = 0.0

    for w, h in itens:
        # Proteção caso um QR isolado exceda levemente a largura útil
        w_eff = min(w, largura_util_cm)
        h_eff = min(h, altura_util_cm)

        if x_atual + w_eff > largura_util_cm + 1e-6:
            # Quebra de linha
            y_atual += altura_linha
            x_atual = 0.0
            altura_linha = 0.0

        if y_atual + h_eff > altura_util_cm + 1e-6:
            # Quebra de página
            paginas += 1
            x_atual = 0.0
            y_atual = 0.0
            altura_linha = 0.0

        x_atual += w_eff
        if h_eff > altura_linha:
            altura_linha = h_eff

    return paginas


# ==============================================================================
# EXECUÇÃO PRINCIPAL
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description="Analisa viabilidade de livro em QR Codes para poemas_selecionados.db")
    parser.add_argument("--db", default="poemas_selecionados.db", help="Caminho para o banco SQLite")
    parser.add_argument("--modulo-mm", type=float, default=0.45, help="Tamanho de cada quadradinho do QR em mm (padrão: 0.45)")
    parser.add_argument("--max-qr-version", type=int, default=28, help="Versão máxima do QR por bloco (padrão: 28 = 129x129, ~5.8 cm)")
    parser.add_argument("--header-bytes", type=int, default=4, help="Bytes de cabeçalho por QR (autor_id, parte, flags) (padrão: 4)")
    parser.add_argument("--exportar-csv", default="relatorio_autores_qr.csv", help="Nome do CSV de saída por autor")
    args = parser.parse_args()

    t0 = time.time()
    db_path = Path(args.db)
    poemas = carregar_banco(db_path)
    if not poemas:
        sys.exit("Banco vazio!")

    # Mapeia autores para IDs de 1 byte (0..255)
    autores_unicos = sorted({p["autor"] for p in poemas})
    autor_to_id = {a: i for i, a in enumerate(autores_unicos)}
    autor_pais = {}
    for p in poemas:
        if p["autor"] not in autor_pais:
            autor_pais[p["autor"]] = p["pais"]

    # Tabela de autores compactada (para ir junto nas 2 primeiras páginas!)
    tabela_autores_txt = "\n".join(f"{autor_to_id[a]}|{a}|{autor_pais[a]}" for a in autores_unicos).encode("utf-8")

    print("=" * 86)
    print(f"ANÁLISE DE VIABILIDADE: LIVRO DE POEMAS EM QR CODE")
    print(f"Banco: {db_path.name} | Poemas: {len(poemas)} | Autores: {len(autores_unicos)}")
    print(f"Configuração QR: EC-M (15%), Base45, Módulo={args.modulo_mm:.2f} mm, Versão Máx=V{args.max_qr_version}")
    print("=" * 86)

    # 1. Treinar Dicionário zlib (32 KB)
    t_dict = time.time()
    zdict = construir_dicionario_zlib(poemas, dict_size=32768)
    pacote_primeiras_paginas = zdict + b"\x00---AUTORES---\x00" + tabela_autores_txt
    pacote_comprimido_p12 = zlib.compress(pacote_primeiras_paginas, level=9)
    b45_p12 = base45_len(len(pacote_comprimido_p12))
    qrs_v40_m_dict = math.ceil(b45_p12 / QR_CAP_ALNUM_M[40])
    qrs_v35_m_dict = math.ceil(b45_p12 / QR_CAP_ALNUM_M[35])

    # Opcional: Zstd
    zstd_cctx = None
    zstd_dict_bytes = None
    if TEM_ZSTD:
        amostras = [
            ((p["titulo"] + "\n" + p["texto"]) if p["titulo"] else p["texto"]).encode("utf-8")
            for p in poemas
        ]
        zstd_dict = zstd.train_dictionary(32768, amostras)
        zstd_dict_bytes = zstd_dict.as_bytes()
        zstd_cctx = zstd.ZstdCompressor(level=19, dict_data=zstd_dict)

    print(f"\n[1] DICIONÁRIO DAS 2 PRIMEIRAS PÁGINAS (treinado em {time.time() - t_dict:.2f}s)")
    print(f" - Tamanho do dicionário zlib (zdict) + tabela 86 autores : {len(pacote_primeiras_paginas):,} bytes")
    print(f" - Comprimido para impressão nos QRs iniciais (zlib -9)  : {len(pacote_comprimido_p12):,} bytes ({b45_p12:,} chars Base45)")
    print(f" - QRs necessários (V40-M, ~7.1 cm com 0.40 mm/mod)      : {qrs_v40_m_dict} QR Codes ({math.ceil(qrs_v40_m_dict/2)} por página)")
    print(f" - QRs necessários (V35-M, ~6.2 cm com 0.40 mm/mod)      : {qrs_v35_m_dict} QR Codes ({math.ceil(qrs_v35_m_dict/2)} por página)")
    if TEM_ZSTD:
        zstd_pkg = zlib.compress(zstd_dict_bytes + b"\x00" + tabela_autores_txt, 9)
        print(f" - [Extra Zstd] Dicionário 32KB comprimido p/ página     : {len(zstd_pkg):,} bytes ({math.ceil(base45_len(len(zstd_pkg))/QR_CAP_ALNUM_M[40])} QRs V40-M)")

    # 2. Comprimir todos os poemas e validar round-trip!
    max_bytes_chunk = max_bytes_para_versao(args.max_qr_version) - args.header_bytes
    if max_bytes_chunk <= 0:
        sys.exit("Erro: max-qr-version muito baixo para caber o cabeçalho.")

    stats_autor = defaultdict(lambda: {
        "pais": "",
        "poemas": 0,
        "raw_bytes": 0,
        "zlib_nodict_bytes": 0,
        "zlib_dict_bytes": 0,
        "zstd_dict_bytes": 0,
        "qrs_total": 0,
        "poemas_multi_qr": 0,
        "versos_1_qtd": 0,
        "versos_1_longos": 0,  # versos == 1 mas texto > 120 chars (provável falta de \n)
        "tiers": Counter(),
        "dims_qrs": [],
        "versoes_qr": [],
    })

    total_raw = 0
    total_zlib_nodict = 0
    total_zlib_dict = 0
    total_zstd_dict = 0
    total_qrs = 0
    total_multi_qr = 0
    erros_integridade = 0
    maiores_poemas = []
    tiers_global = Counter()
    versoes_global = Counter()
    dims_global = []

    for p in poemas:
        autor = p["autor"]
        st = stats_autor[autor]
        st["pais"] = p["pais"]
        st["poemas"] += 1

        # Verifica anomalia de 1 verso
        texto = p["texto"]
        v_qtd = p["versos"] if p["versos"] is not None else (texto.count("\n") + 1 if texto else 0)
        if v_qtd == 1:
            st["versos_1_qtd"] += 1
            if len(texto) > 120:
                st["versos_1_longos"] += 1

        # Payload do poema (título + corpo; autor vai no cabeçalho como 1 byte!)
        conteudo = ((p["titulo"].strip() + "\n" + texto) if p["titulo"].strip() else texto).encode("utf-8")
        raw_len = len(conteudo)

        # Compressão SEM dicionário
        c_nodict = zlib.compress(conteudo, level=9)
        nodict_len = len(c_nodict)

        # Compressão COM dicionário zdict
        comp_obj = zlib.compressobj(level=9, zdict=zdict)
        c_dict = comp_obj.compress(conteudo) + comp_obj.flush()
        dict_len = len(c_dict)

        # Validação 100% sem perdas
        decomp_obj = zlib.decompressobj(zdict=zdict)
        if decomp_obj.decompress(c_dict) + decomp_obj.flush() != conteudo:
            erros_integridade += 1

        zstd_len = 0
        if TEM_ZSTD:
            zstd_len = len(zstd_cctx.compress(conteudo))

        total_raw += raw_len
        total_zlib_nodict += nodict_len
        total_zlib_dict += dict_len
        total_zstd_dict += zstd_len

        st["raw_bytes"] += raw_len
        st["zlib_nodict_bytes"] += nodict_len
        st["zlib_dict_bytes"] += dict_len
        st["zstd_dict_bytes"] += zstd_len

        # Quantos QR Codes esse poema gera?
        if dict_len <= max_bytes_chunk:
            chunks = [dict_len]
        else:
            n_chunks = math.ceil(dict_len / max_bytes_chunk)
            base_sz = dict_len // n_chunks
            resto = dict_len % n_chunks
            chunks = [base_sz + (1 if i < resto else 0) for i in range(n_chunks)]
            st["poemas_multi_qr"] += 1
            total_multi_qr += 1

        for ch_bytes in chunks:
            qr_ver = versao_qr_para_bytes(ch_bytes + args.header_bytes, args.max_qr_version)
            tier, w_cm, h_cm = obter_tier_e_dimensoes(qr_ver, args.modulo_mm, args.max_qr_version)
            st["qrs_total"] += 1
            st["tiers"][tier] += 1
            st["dims_qrs"].append((w_cm, h_cm))
            st["versoes_qr"].append(qr_ver)
            total_qrs += 1
            tiers_global[tier] += 1
            versoes_global[qr_ver] += 1
            dims_global.append((w_cm, h_cm))

        maiores_poemas.append((dict_len, raw_len, len(chunks), autor, p["titulo"][:45] or "(sem título)"))

    # 3. Resumo Global de Compressão e Viabilidade
    ganho_sobre_bruto = (1 - total_zlib_dict / total_raw) * 100
    ganho_sobre_nodict = (1 - total_zlib_dict / total_zlib_nodict) * 100

    print(f"\n[2] RESULTADO REAL DA COMPRESSÃO (7.630 POEMAS)")
    print(f" - Texto bruto UTF-8 (título + poema)   : {total_raw / (1024*1024):.2f} MB ({total_raw:,} bytes)")
    print(f" - zlib comum (sem dicionário)          : {total_zlib_nodict / (1024*1024):.2f} MB ({total_zlib_nodict:,} bytes) -> {(1-total_zlib_nodict/total_raw)*100:.1f}% redução")
    print(f" - zlib + Dicionário 32KB (2 páginas)   : {total_zlib_dict / (1024*1024):.2f} MB ({total_zlib_dict:,} bytes) -> {ganho_sobre_bruto:.1f}% redução")
    print(f" - GANHO EXTRA DO DICIONÁRIO vs zlib    : -{ganho_sobre_nodict:.1f}% de espaço ({(total_zlib_nodict - total_zlib_dict):,} bytes economizados!)")
    if TEM_ZSTD:
        ganho_zstd_nodict = (1 - total_zstd_dict / total_zlib_nodict) * 100
        print(f" - [Extra Zstd + Dict 32KB]             : {total_zstd_dict / (1024*1024):.2f} MB ({total_zstd_dict:,} bytes) -> -{ganho_zstd_nodict:.1f}% vs zlib puro!")
    print(f" - Verificação 100% sem perdas (lossless): {'OK (0 erros!)' if erros_integridade == 0 else f'FALHOU ({erros_integridade} erros)'}")

    print(f"\n[3] DISTRIBUIÇÃO DOS QR CODES GERADOS (Total: {total_qrs:,} QRs para {len(poemas):,} poemas)")
    print(f" - Poemas que cabem em 1 único QR Code  : {len(poemas) - total_multi_qr:,} ({(len(poemas)-total_multi_qr)/len(poemas)*100:.2f}%)")
    print(f" - Poemas longos (precisam 2+ QRs)      : {total_multi_qr:,} ({total_multi_qr/len(poemas)*100:.2f}%)")
    for t_nome, v_max, mod_ref, fw, fh in TIERS_BASE:
        qtd = tiers_global[t_nome]
        w_t, h_t = (mod_ref * args.modulo_mm)/10 + fw, (mod_ref * args.modulo_mm)/10 + fh
        print(f"   * Tier {t_nome:2s} (até V{v_max:<2d}, célula {w_t:.1f}x{h_t:.1f} cm) : {qtd:5,} QRs ({qtd/total_qrs*100:5.1f}%)")

    maiores_poemas.sort(reverse=True)
    print(f"\n - Top 8 maiores poemas (que geram mais QRs encadeados):")
    for d_len, r_len, n_qrs, aut, tit in maiores_poemas[:8]:
        print(f"   * {n_qrs:2d} QRs | {r_len:6,} B -> {d_len:5,} B | {aut}: {tit}")

    # 4. Cálculo de Páginas nos Múltiplos Cenários (Tamanhos Mistos vs Grade Fixa)
    print(f"\n[4] QUANTAS PÁGINAS TERIA O LIVRO? (Incluindo multi-QRs de poemas longos)")

    cenarios = []
    # Grade fixa 6/pág e 12/pág
    fixa6_cont = math.ceil(total_qrs / 6)
    fixa6_cap = sum(math.ceil(st["qrs_total"] / 6) for st in stats_autor.values())
    fixa12_cont = math.ceil(total_qrs / 12)
    fixa12_cap = sum(math.ceil(st["qrs_total"] / 12) for st in stats_autor.values())

    # Adaptativos (com tamanhos P/M/G/XG reais)
    adapt = {}
    for nome_fmt, (lu, au) in FORMATOS_LIVRO.items():
        cont_ord = simular_paginas_adaptativas(dims_global, lu, au, ordenar_por_tamanho=False)
        cont_otm = simular_paginas_adaptativas(dims_global, lu, au, ordenar_por_tamanho=True)
        cap_ord = sum(simular_paginas_adaptativas(st["dims_qrs"], lu, au, ordenar_por_tamanho=False) for st in stats_autor.values())
        cap_otm = sum(simular_paginas_adaptativas(st["dims_qrs"], lu, au, ordenar_por_tamanho=True) for st in stats_autor.values())
        adapt[nome_fmt] = (cont_ord, cont_otm, cap_ord, cap_otm)

    # Extra: Agrupando autores pequenos (<= 6 QRs) em seção Antologia no cenário 16x23 otimizado
    dims_pequenos = []
    pags_grandes_16x23 = 0
    for st in stats_autor.values():
        if st["qrs_total"] <= 6:
            dims_pequenos.extend(st["dims_qrs"])
        else:
            pags_grandes_16x23 += simular_paginas_adaptativas(st["dims_qrs"], *FORMATOS_LIVRO["16x23"], ordenar_por_tamanho=True)
    pags_antologia_16x23 = pags_grandes_16x23 + simular_paginas_adaptativas(dims_pequenos, *FORMATOS_LIVRO["16x23"], ordenar_por_tamanho=True)

    print(f" {'Cenário de Diagramação':<44} | {'Fluxo Contínuo':>14} | {'1 Cap./Autor':>13} | {'Com Capa+Dict(+6p)':>18}")
    print("-" * 98)
    print(f" {'Grade Fixa Confortável (6 QR/pág - 16x23)':<44} | {fixa6_cont:>10} pág | {fixa6_cap:>9} pág | {fixa6_cap+6:>14} pág")
    print(f" {'Grade Fixa Compacta   (12 QR/pág - 16x23)':<44} | {fixa12_cont:>10} pág | {fixa12_cap:>9} pág | {fixa12_cap+6:>14} pág")
    for nome_fmt, label in [("16x23", "Adaptativo Misto (16x23 cm - ordem texto)"),
                            ("A5",    "Adaptativo Misto (A5 14.8x21 - ordem texto)"),
                            ("A4",    "Adaptativo Misto (A4 21x29.7 - ordem texto)")]:
        co, cot, capo, capot = adapt[nome_fmt]
        print(f" {label:<44} | {co:>10} pág | {capo:>9} pág | {capo+6:>14} pág")
        label2 = label.replace("ordem texto", "agrup. P/M/G")
        print(f" {label2:<44} | {cot:>10} pág | {capot:>9} pág | {capot+6:>14} pág")
    print(f" {'Adaptativo 16x23 (agrup. P/M/G + Antologia)':<44} | {'—':>14} | {pags_antologia_16x23:>9} pág | {pags_antologia_16x23+6:>14} pág")

    # 5. Alerta de versos=1 suspeitos
    autores_suspeitos = [(a, st["versos_1_longos"], st["versos_1_qtd"], st["poemas"])
                         for a, st in stats_autor.items() if st["versos_1_longos"] > 0]
    if autores_suspeitos:
        autores_suspeitos.sort(key=lambda x: x[1], reverse=True)
        print(f"\n[5] ALERTA DE DADOS: POEMAS COM 1 ÚNICA LINHA E >120 CARACTERES (provável perda de '\\n')")
        for a, longos, v1, tot in autores_suspeitos[:12]:
            print(f"   * {a:<34} : {longos:3d} longos de {v1:3d} com versos=1 (total {tot} poemas)")

    # 6. Tabela detalhada de TODOS os 86 autores + CSV
    print(f"\n[6] DETALHAMENTO COMPLETO POR AUTOR (86 AUTORES)")
    cab = (f" {'Autor':<30} | {'Poem':>4} | {'QRs':>4} | {'Bruto':>7} | {'NoDict':>7} | {'ComDict':>7} | "
           f"{'Ganho':>6} | {'P/M/G/XG':<13} | {'Fix6':>4} | {'Fix12':>5} | {'Ad16x23':>7} | {'AdA5':>4} | {'AdA4':>4}")
    print(cab)
    print("-" * len(cab))

    linhas_csv = []
    ordenados = sorted(stats_autor.items(), key=lambda x: (-x[1]["poemas"], x[0]))

    for autor, st in ordenados:
        ganho_autor = (1 - st["zlib_dict_bytes"] / st["zlib_nodict_bytes"]) * 100 if st["zlib_nodict_bytes"] else 0.0
        fix6 = math.ceil(st["qrs_total"] / 6)
        fix12 = math.ceil(st["qrs_total"] / 12)
        ad_16 = simular_paginas_adaptativas(st["dims_qrs"], *FORMATOS_LIVRO["16x23"], ordenar_por_tamanho=True)
        ad_a5 = simular_paginas_adaptativas(st["dims_qrs"], *FORMATOS_LIVRO["A5"], ordenar_por_tamanho=True)
        ad_a4 = simular_paginas_adaptativas(st["dims_qrs"], *FORMATOS_LIVRO["A4"], ordenar_por_tamanho=True)

        pmg = f"{st['tiers']['P']}/{st['tiers']['M']}/{st['tiers']['G']}/{st['tiers']['XG']}"
        nome_curto = (autor[:28] + "..") if len(autor) > 30 else autor

        print(f" {nome_curto:<30} | {st['poemas']:>4} | {st['qrs_total']:>4} | "
              f"{st['raw_bytes']/1024:>6.1f}K | {st['zlib_nodict_bytes']/1024:>6.1f}K | {st['zlib_dict_bytes']/1024:>6.1f}K | "
              f"{ganho_autor:>5.1f}% | {pmg:<13} | {fix6:>4} | {fix12:>5} | {ad_16:>7} | {ad_a5:>4} | {ad_a4:>4}")

        linhas_csv.append({
            "autor": autor,
            "pais": st["pais"],
            "poemas": st["poemas"],
            "qrs_necessarios": st["qrs_total"],
            "poemas_multi_qr": st["poemas_multi_qr"],
            "bytes_brutos": st["raw_bytes"],
            "bytes_zlib_sem_dict": st["zlib_nodict_bytes"],
            "bytes_zlib_com_dict": st["zlib_dict_bytes"],
            "ganho_dicionario_pct": round(ganho_autor, 2),
            "bytes_zstd_com_dict": st["zstd_dict_bytes"] if TEM_ZSTD else "",
            "qr_tier_P": st["tiers"]["P"],
            "qr_tier_M": st["tiers"]["M"],
            "qr_tier_G": st["tiers"]["G"],
            "qr_tier_XG": st["tiers"]["XG"],
            "pags_fixa_6": fix6,
            "pags_fixa_12": fix12,
            "pags_adaptativo_16x23": ad_16,
            "pags_adaptativo_A5": ad_a5,
            "pags_adaptativo_A4": ad_a4,
            "versos_1_longos_suspeitos": st["versos_1_longos"],
        })

    csv_path = Path(args.exportar_csv)
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(linhas_csv[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(linhas_csv)

    print(f"\nRelatório completo salvo em: {csv_path.resolve()} (tempo total: {time.time() - t0:.2f}s)")


if __name__ == "__main__":
    main()