import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
from sklearn.feature_extraction.text import TfidfVectorizer

DB_PATH = Path("poemas.db")

STOPWORDS_PT = {
    "a", "o", "as", "os", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "e", "que", "um", "uma", "uns", "umas", "para", "por", "com", "sem", "se", "nao", "não",
    "mais", "mas", "como", "ao", "aos", "à", "às", "eu", "tu", "ele", "ela", "nos", "nós",
    "vos", "eles", "elas", "meu", "minha", "meus", "minhas", "teu", "tua", "teus", "tuas",
    "seu", "sua", "seus", "suas", "me", "te", "lhe", "lhes", "este", "esta", "isto", "esse",
    "essa", "isso", "aquele", "aquela", "aquilo", "ja", "já", "so", "só", "eh", "é", "ser",
    "ter", "ha", "há", "foi", "sao", "são", "era", "esta", "está", "entre", "sobre", "ate",
    "até", "quando", "onde", "quem", "qual", "ou", "nem", "pois", "porque", "muito", "muita",
    "muitos", "muitas", "pouco", "todo", "toda", "todos", "todas", "outro", "outra", "tambem",
    "também", "assim", "bem", "mal", "ainda", "sempre", "nunca", "cada", "mesmo", "mesma",
    "num", "numa", "pelo", "pela", "pelos", "pelas", "dum", "duma", "dele", "dela", "deles",
    "delas", "aqui", "ali", "la", "lá", "entao", "então", "tao", "tão", "vai", "vao", "vão",
    "tem", "tinha", "havia", "pra", "pro", "comigo", "contigo", "vos", "vós", "si", "ti",
}

st.set_page_config(page_title="Acervo Poético em Português", page_icon="📜", layout="wide")


def remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def conectar():
    return sqlite3.connect(DB_PATH)


@st.cache_resource(show_spinner="Indexando busca inteligente (TF-IDF)...")
def carregar_indice_semantico():
    with conectar() as conn:
        df = pd.read_sql_query("SELECT id, texto_norm FROM poemas ORDER BY id", conn)

    ids = df["id"].to_numpy()
    vetorizador = TfidfVectorizer(
        max_features=45000,
        min_df=2,
        ngram_range=(1, 2),
        dtype=np.float32,
        stop_words=list(STOPWORDS_PT),
    )
    matriz = vetorizador.fit_transform(df["texto_norm"].tolist())
    id_para_pos = {int(pid): idx for idx, pid in enumerate(ids)}
    return ids, id_para_pos, vetorizador, matriz


@st.cache_data
def listar_autores_e_fontes():
    with conectar() as conn:
        autores = pd.read_sql_query(
            "SELECT autor, COUNT(*) AS qtd FROM poemas GROUP BY autor ORDER BY qtd DESC", conn
        )
        fontes = pd.read_sql_query("SELECT DISTINCT fonte FROM poemas ORDER BY fonte", conn)
    return autores, fontes["fonte"].tolist()


def buscar_por_ids(ids_ordenados, scores=None, filtro_autor="Todos", filtro_fonte="Todas", min_v=0, max_v=99999):
    if not ids_ordenados:
        return pd.DataFrame()

    placeholders = ",".join("?" for _ in ids_ordenados)
    sql = f"""
        SELECT id, titulo, autor, fonte, texto, num_versos, num_palavras
        FROM poemas
        WHERE id IN ({placeholders})
          AND num_versos BETWEEN ? AND ?
    """
    params = list(map(int, ids_ordenados)) + [min_v, max_v]

    if filtro_autor != "Todos":
        sql += " AND autor = ?"
        params.append(filtro_autor)
    if filtro_fonte != "Todas":
        sql += " AND fonte = ?"
        params.append(filtro_fonte)

    with conectar() as conn:
        df = pd.read_sql_query(sql, conn, params=params)

    if df.empty:
        return df

    ordem = {int(pid): pos for pos, pid in enumerate(ids_ordenados)}
    df["_ordem"] = df["id"].map(ordem)
    if scores:
        df["relevancia"] = df["id"].map(scores)
    df = df.sort_values("_ordem").drop(columns=["_ordem"])
    return df


def buscar_inteligente(consulta: str, limite: int, filtro_autor: str, filtro_fonte: str, min_v: int, max_v: int):
    ids, _, vetorizador, matriz = carregar_indice_semantico()
    q_norm = remover_acentos(consulta)
    q_vec = vetorizador.transform([q_norm])
    if q_vec.nnz == 0:
        return pd.DataFrame()

    similaridades = (matriz @ q_vec.T).toarray().ravel()
    # Pega mais candidatos antes dos filtros para garantir resultados suficientes
    top_k = min(len(similaridades), max(limite * 10, 500))
    indices_top = np.argpartition(similaridades, -top_k)[-top_k:]
    indices_top = indices_top[np.argsort(similaridades[indices_top])[::-1]]

    ids_cand = [int(ids[i]) for i in indices_top if similaridades[i] > 0.01]
    scores = {int(ids[i]): float(similaridades[i]) for i in indices_top if similaridades[i] > 0.01}

    df = buscar_por_ids(ids_cand, scores, filtro_autor, filtro_fonte, min_v, max_v)
    return df.head(limite)


def buscar_parecidos(poema_id: int, limite: int = 10):
    ids, id_para_pos, _, matriz = carregar_indice_semantico()
    if poema_id not in id_para_pos:
        return pd.DataFrame()

    pos = id_para_pos[poema_id]
    vec = matriz[pos]
    similaridades = (matriz @ vec.T).toarray().ravel()
    similaridades[pos] = -1.0  # exclui o próprio poema

    top_k = min(len(similaridades), limite + 5)
    indices_top = np.argpartition(similaridades, -top_k)[-top_k:]
    indices_top = indices_top[np.argsort(similaridades[indices_top])[::-1]]

    ids_cand = [int(ids[i]) for i in indices_top if similaridades[i] > 0.01][:limite]
    scores = {int(ids[i]): float(similaridades[i]) for i in indices_top if similaridades[i] > 0.01}
    return buscar_por_ids(ids_cand, scores)


def buscar_exata(consulta: str, limite: int, filtro_autor: str, filtro_fonte: str, min_v: int, max_v: int):
    q_norm = remover_acentos(consulta)
    tokens = re.findall(r"\w+", q_norm)
    if not tokens:
        return pd.DataFrame()

    with conectar() as conn:
        tem_fts = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='poemas_fts'"
        ).fetchone() is not None

        if tem_fts:
            fts_query = " AND ".join(f'"{t}"' for t in tokens)
            sql = """
                SELECT p.id, p.titulo, p.autor, p.fonte, p.texto, p.num_versos, p.num_palavras
                FROM poemas_fts f
                JOIN poemas p ON p.id = f.rowid
                WHERE poemas_fts MATCH ?
                  AND p.num_versos BETWEEN ? AND ?
            """
            params = [fts_query, min_v, max_v]
        else:
            clausulas = " AND ".join("texto_norm LIKE ?" for _ in tokens)
            sql = f"""
                SELECT id, titulo, autor, fonte, texto, num_versos, num_palavras
                FROM poemas
                WHERE {clausulas}
                  AND num_versos BETWEEN ? AND ?
            """
            params = [f"%{t}%" for t in tokens] + [min_v, max_v]

        if filtro_autor != "Todos":
            sql += " AND autor = ?"
            params.append(filtro_autor)
        if filtro_fonte != "Todas":
            sql += " AND fonte = ?"
            params.append(filtro_fonte)

        sql += " LIMIT ?"
        params.append(limite)
        return pd.read_sql_query(sql, conn, params=params)


def calcular_analise_completa():
    with conectar() as conn:
        df = pd.read_sql_query(
            "SELECT id, titulo, autor, fonte, num_versos, num_palavras, num_caracteres FROM poemas",
            conn,
        )
        # Amostra/leitura para contagem de vocabulário
        textos = conn.execute("SELECT texto FROM poemas").fetchall()

    por_autor = (
        df.groupby("autor", as_index=False)
        .agg(
            qtd_poemas=("id", "count"),
            media_versos=("num_versos", "mean"),
            mediana_versos=("num_versos", "median"),
            media_palavras=("num_palavras", "mean"),
            total_palavras=("num_palavras", "sum"),
        )
        .sort_values("qtd_poemas", ascending=False)
    )

    por_autor_conhecidos = por_autor[por_autor["autor"] != "Autor Desconhecido"]

    # Estatísticas de poemas por autor (sem 'Autor Desconhecido' para não distorcer)
    s = por_autor_conhecidos["qtd_poemas"]
    modas = s.mode()
    stats_autores = {
        "total_autores": len(por_autor_conhecidos),
        "media": float(s.mean()),
        "mediana": float(s.median()),
        "moda": int(modas.iloc[0]) if not modas.empty else 0,
        "desvio_padrao": float(s.std(ddof=1)) if len(s) > 1 else 0.0,
        "minimo": int(s.min()),
        "q1": float(s.quantile(0.25)),
        "q3": float(s.quantile(0.75)),
        "maximo": int(s.max()),
        "autor_max": por_autor_conhecidos.iloc[0]["autor"],
        "poemas_sem_autor": int(
            por_autor.loc[por_autor["autor"] == "Autor Desconhecido", "qtd_poemas"].sum()
        ),
    }

    # Estatísticas de tamanho dos poemas
    stats_poemas = {
        "total_poemas": len(df),
        "total_versos": int(df["num_versos"].sum()),
        "total_palavras": int(df["num_palavras"].sum()),
        "media_versos": float(df["num_versos"].mean()),
        "mediana_versos": float(df["num_versos"].median()),
        "media_palavras": float(df["num_palavras"].mean()),
        "mediana_palavras": float(df["num_palavras"].median()),
        "mais_longo": df.loc[df["num_versos"].idxmax()].to_dict(),
        "mais_curto": df.loc[df["num_versos"].idxmin()].to_dict(),
    }

    # Faixas de produtividade dos autores
    bins = [0, 1, 5, 20, 100, 100000]
    labels = ["1 poema", "2 a 5", "6 a 20", "21 a 100", "Mais de 100"]
    faixas = pd.cut(s, bins=bins, labels=labels).value_counts().reindex(labels, fill_value=0)

    # Top palavras (sem stopwords)
    contador_palavras = Counter()
    vocabulario_total = set()
    for (txt,) in textos:
        pals = re.findall(r"\b[a-zà-úç]{3,}\b", txt.lower())
        vocabulario_total.update(pals)
        filtradas = [p for p in pals if p not in STOPWORDS_PT and remover_acentos(p) not in STOPWORDS_PT]
        contador_palavras.update(filtradas)

    top_palavras = pd.DataFrame(contador_palavras.most_common(25), columns=["Palavra", "Frequência"])

    return {
        "df_fontes": df["fonte"].value_counts().rename_axis("Fonte").reset_index(name="Poemas"),
        "por_autor": por_autor,
        "stats_autores": stats_autores,
        "stats_poemas": stats_poemas,
        "faixas_autores": faixas.rename_axis("Faixa").reset_index(name="Qtd Autores"),
        "top_palavras": top_palavras,
        "vocab_unico": len(vocabulario_total),
    }


# ==============================================================================
# INTERFACE STREAMLIT
# ==============================================================================
st.title("📜 Sistema Inteligente de Poesia em Português")

if not DB_PATH.exists():
    st.error("Banco de dados `poemas.db` ainda não existe. Rode primeiro: `python criar_banco.py`")
    st.stop()

autores_df, fontes_lista = listar_autores_e_fontes()

# Barra lateral (Filtros + Botão de Análise)
with st.sidebar:
    st.header("🎛️ Filtros e Ações")

    if st.button("📊 Fazer Análise Completa", type="primary", use_container_width=True):
        st.session_state["mostrar_analise"] = True

    if st.session_state.get("mostrar_analise"):
        if st.button("🔎 Voltar só para Pesquisa", use_container_width=True):
            st.session_state["mostrar_analise"] = False

    st.divider()

    opcoes_autores = ["Todos"] + autores_df["autor"].tolist()
    filtro_autor = st.selectbox("Filtrar por Autor", opcoes_autores)
    filtro_fonte = st.selectbox("Filtrar por Fonte", ["Todas"] + fontes_lista)

    col_v1, col_v2 = st.columns(2)
    min_versos = col_v1.number_input("Mín. versos", min_value=0, value=0, step=1)
    max_versos = col_v2.number_input("Máx. versos", min_value=1, value=5000, step=10)
    limite = st.slider("Máx. resultados", 5, 100, 20, step=5)


# Painel de Análise Completa
if st.session_state.get("mostrar_analise"):
    st.subheader("📊 Análise Estatística Completa do Corpus")
    with st.spinner("Calculando médias, medianas, quartis e vocabulário..."):
        res = calcular_analise_completa()

    sa = res["stats_autores"]
    sp = res["stats_poemas"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Poemas Únicos", f"{sp['total_poemas']:,}".replace(",", "."))
    c2.metric("Autores Identificados", f"{sa['total_autores']:,}".replace(",", "."))
    c3.metric("Média Poemas/Autor", f"{sa['media']:.2f}")
    c4.metric("Mediana Poemas/Autor", f"{sa['mediana']:.1f}")

    c5, c6, c7, c8 = st.columns(4)
    c5.metric("Desvio Padrão (Autores)", f"{sa['desvio_padrao']:.2f}")
    c6.metric("Moda (Poemas/Autor)", f"{sa['moda']}")
    c7.metric("Média Versos/Poema", f"{sp['media_versos']:.1f}")
    c8.metric("Mediana Versos/Poema", f"{sp['mediana_versos']:.1f}")

    st.info(
        f"**Resumo estatístico dos autores (excluindo {sa['poemas_sem_autor']} poemas sem autor):** "
        f"Mínimo = **{sa['minimo']}** | Q1 (25%) = **{sa['q1']:.1f}** | "
        f"Mediana (50%) = **{sa['mediana']:.1f}** | Q3 (75%) = **{sa['q3']:.1f}** | "
        f"Máximo = **{sa['maximo']}** (*{sa['autor_max']}*). "
        f"Total de palavras no acervo: **{sp['total_palavras']:,}** "
        f"(**{res['vocab_unico']:,}** palavras distintas).".replace(",", ".")
    )

    tab1, tab2, tab3, tab4 = st.tabs([
        "🏆 Top Autores",
        "📈 Distribuição",
        "💬 Palavras Mais Frequentes",
        "📋 Tabela Completa + Exportar",
    ])

    with tab1:
        top15 = res["por_autor"][res["por_autor"]["autor"] != "Autor Desconhecido"].head(15)
        st.bar_chart(top15.set_index("autor")["qtd_poemas"])
        st.dataframe(top15, hide_index=True)

    with tab2:
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.markdown("**Autores por faixa de quantidade de poemas**")
            st.bar_chart(res["faixas_autores"].set_index("Faixa"))
        with col_g2:
            st.markdown("**Poemas por fonte**")
            st.bar_chart(res["df_fontes"].set_index("Fonte"))

        st.markdown(
            f"- **Poema mais longo:** *{sp['mais_longo']['titulo']}* ({sp['mais_longo']['autor']}) — **{sp['mais_longo']['num_versos']} versos**\n"
            f"- **Poema mais curto:** *{sp['mais_curto']['titulo']}* ({sp['mais_curto']['autor']}) — **{sp['mais_curto']['num_versos']} versos**\n"
            f"- **Palavras por poema:** Média = **{sp['media_palavras']:.1f}** | Mediana = **{sp['mediana_palavras']:.1f}**"
        )

    with tab3:
        st.bar_chart(res["top_palavras"].set_index("Palavra"))
        st.dataframe(res["top_palavras"], hide_index=True)

    with tab4:
        tabela = res["por_autor"].copy()
        tabela["media_versos"] = tabela["media_versos"].round(2)
        tabela["media_palavras"] = tabela["media_palavras"].round(2)
        st.dataframe(tabela, hide_index=True)

        csv_bytes = tabela.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "⬇️ Baixar Estatísticas por Autor (CSV)",
            data=csv_bytes,
            file_name="estatisticas_autores_poemas.csv",
            mime="text/csv",
        )

    st.divider()


# Sistema de Pesquisa Inteligente
st.subheader("🔍 Pesquisa no Acervo")

col_q, col_m = st.columns([3, 1.5])
consulta = col_q.text_input(
    "Digite um tema, sentimento, trecho ou palavra-chave:",
    placeholder="Ex.: saudade do mar e noite solidão",
)
modo = col_m.radio(
    "Modo de busca",
    ["Inteligente (Tema / TF-IDF)", "Exata (Sem acento / FTS5)"],
    horizontal=False,
)

# Se clicou em "Ver parecidos" em algum poema
poema_ref_id = st.session_state.get("poema_referencia_id")
if poema_ref_id is not None:
    col_info, col_limpar = st.columns([4, 1])
    col_info.info(f"Mostrando poemas semanticamente parecidos com o poema **ID #{poema_ref_id}**.")
    if col_limpar.button("Limpar parecido"):
        st.session_state["poema_referencia_id"] = None
        st.rerun()
    resultados = buscar_parecidos(poema_ref_id, limite=limite)
elif consulta.strip():
    if modo.startswith("Inteligente"):
        resultados = buscar_inteligente(consulta, limite, filtro_autor, filtro_fonte, min_versos, max_versos)
    else:
        resultados = buscar_exata(consulta, limite, filtro_autor, filtro_fonte, min_versos, max_versos)
else:
    # Se não digitou busca mas escolheu um autor ou filtro, lista poemas daquele filtro
    if filtro_autor != "Todos" or filtro_fonte != "Todas":
        with conectar() as conn:
            sql = """
                SELECT id, titulo, autor, fonte, texto, num_versos, num_palavras
                FROM poemas
                WHERE num_versos BETWEEN ? AND ?
            """
            params = [min_versos, max_versos]
            if filtro_autor != "Todos":
                sql += " AND autor = ?"
                params.append(filtro_autor)
            if filtro_fonte != "Todas":
                sql += " AND fonte = ?"
                params.append(filtro_fonte)
            sql += " LIMIT ?"
            params.append(limite)
            resultados = pd.read_sql_query(sql, conn, params=params)
    else:
        resultados = pd.DataFrame()
        st.caption("Digite algo acima para pesquisar, selecione um autor na barra lateral ou clique em **📊 Fazer Análise Completa**.")

# Exibição dos resultados
if not resultados.empty:
    st.success(f"Exibindo **{len(resultados)}** resultado(s).")
    for _, row in resultados.iterrows():
        rel_txt = f" | Relevância: {row['relevancia']*100:.1f}%" if "relevancia" in row and pd.notna(row["relevancia"]) else ""
        header = f"📖 {row['titulo']} — {row['autor']} ({row['num_versos']} versos{rel_txt})"
        with st.expander(header):
            st.caption(f"ID #{row['id']} • Fonte: `{row['fonte']}` • {row['num_palavras']} palavras")
            st.text(row["texto"])
            if st.button("✨ Encontrar poemas parecidos com este", key=f"sim_{row['id']}"):
                st.session_state["poema_referencia_id"] = int(row["id"])
                st.rerun()
elif consulta.strip():
    st.warning("Nenhum poema encontrado com esses filtros. Tente outro termo ou troque o modo de busca.")