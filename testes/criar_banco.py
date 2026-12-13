import hashlib
import re
import sqlite3
import unicodedata
from pathlib import Path

PASTA_TXT = Path("corpora_prontos_txt")
ARQUIVO_DB = Path("poemas.db")
SEPARADOR = "<<<FIM_POEMA>>>"

# Arquivos separados poema a poema (o pt_pessoana_obras.txt fica de fora por misturar prosa)
FONTES_POESIA = [
    ("pt_stichotheque", PASTA_TXT / "pt_stichotheque.txt"),
    ("pt_poems_in_portuguese", PASTA_TXT / "pt_poems_in_portuguese.txt"),
]


def remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def limpar_autor(autor: str) -> str:
    autor = " ".join(autor.split()).strip()
    if not autor or autor.lower() in {"nan", "none", "null", "desconhecido", "unknown", "-"}:
        return "Autor Desconhecido"
    return autor


def limpar_titulo(titulo: str) -> str:
    titulo = " ".join(titulo.split()).strip()
    if not titulo or titulo.lower() in {"nan", "none", "null"}:
        return "Sem título"
    return titulo


def parsear_bloco_poema(bloco: str):
    """Separa metadados (Título/Obra/Autor) do corpo do poema sem perder estrofes."""
    linhas = bloco.strip().splitlines()
    if not linhas:
        return None

    titulo = "Sem título"
    autor = "Autor Desconhecido"
    idx_inicio_corpo = 0
    achou_cabecalho = False

    for i, linha in enumerate(linhas):
        low = linha.strip().lower()
        if low.startswith("título:") or low.startswith("titulo:"):
            titulo = limpar_titulo(linha.split(":", 1)[1])
            achou_cabecalho = True
        elif low.startswith("obra:") and titulo == "Sem título":
            titulo = limpar_titulo(linha.split(":", 1)[1])
            achou_cabecalho = True
        elif low.startswith("autor:"):
            autor = limpar_autor(linha.split(":", 1)[1])
            achou_cabecalho = True
        elif achou_cabecalho and linha.strip() == "":
            idx_inicio_corpo = i + 1
            break
        else:
            if not achou_cabecalho:
                idx_inicio_corpo = 0
            else:
                idx_inicio_corpo = i
            break

    texto = "\n".join(linhas[idx_inicio_corpo:]).strip()
    if not texto:
        return None

    versos = [v for v in texto.splitlines() if v.strip()]
    palavras = re.findall(r"\b\w+\b", texto, flags=re.UNICODE)

    # Hash do texto normalizado para evitar contar poemas duplicados
    texto_canonico = re.sub(r"\s+", " ", remover_acentos(texto)).strip()
    hash_conteudo = hashlib.sha256(texto_canonico.encode("utf-8")).hexdigest()

    return {
        "titulo": titulo,
        "autor": autor,
        "autor_norm": remover_acentos(autor),
        "texto": texto,
        "texto_norm": remover_acentos(f"{titulo} {autor} {texto}"),
        "num_versos": len(versos),
        "num_palavras": len(palavras),
        "num_caracteres": len(texto),
        "hash_conteudo": hash_conteudo,
    }


def criar_banco():
    if ARQUIVO_DB.exists():
        ARQUIVO_DB.unlink()

    conn = sqlite3.connect(ARQUIVO_DB)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE poemas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL,
            autor TEXT NOT NULL,
            autor_norm TEXT NOT NULL,
            fonte TEXT NOT NULL,
            texto TEXT NOT NULL,
            texto_norm TEXT NOT NULL,
            num_versos INTEGER NOT NULL,
            num_palavras INTEGER NOT NULL,
            num_caracteres INTEGER NOT NULL,
            hash_conteudo TEXT UNIQUE NOT NULL
        )
    """)

    cur.execute("CREATE INDEX idx_autor ON poemas(autor)")
    cur.execute("CREATE INDEX idx_autor_norm ON poemas(autor_norm)")
    cur.execute("CREATE INDEX idx_fonte ON poemas(fonte)")

    fts_habilitado = True
    try:
        cur.execute("""
            CREATE VIRTUAL TABLE poemas_fts USING fts5(
                titulo,
                autor,
                texto_norm,
                content='poemas',
                content_rowid='id',
                tokenize='unicode61'
            )
        """)
    except sqlite3.OperationalError:
        fts_habilitado = False
        print("Aviso: FTS5 indisponível nesta versão do SQLite; usando busca padrão.")

    inseridos = 0
    duplicados = 0

    for nome_fonte, caminho in FONTES_POESIA:
        if not caminho.exists():
            print(f"[PULADO] Arquivo não encontrado: {caminho}")
            continue

        print(f"Processando {caminho.name}...")
        conteudo = caminho.read_text(encoding="utf-8", errors="replace")
        blocos = conteudo.split(SEPARADOR)

        lote = []
        for bloco in blocos:
            dados = parsear_bloco_poema(bloco)
            if not dados:
                continue
            lote.append((
                dados["titulo"],
                dados["autor"],
                dados["autor_norm"],
                nome_fonte,
                dados["texto"],
                dados["texto_norm"],
                dados["num_versos"],
                dados["num_palavras"],
                dados["num_caracteres"],
                dados["hash_conteudo"],
            ))

        for item in lote:
            try:
                cur.execute("""
                    INSERT INTO poemas (
                        titulo, autor, autor_norm, fonte, texto, texto_norm,
                        num_versos, num_palavras, num_caracteres, hash_conteudo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, item)
                inseridos += 1
            except sqlite3.IntegrityError:
                duplicados += 1

    if fts_habilitado:
        print("Construindo índice de busca rápida (FTS5)...")
        cur.execute("INSERT INTO poemas_fts(poemas_fts) VALUES('rebuild')")

    conn.commit()
    conn.close()

    tamanho_mb = ARQUIVO_DB.stat().st_size / (1024 * 1024)
    print("\n" + "=" * 55)
    print(f"Banco '{ARQUIVO_DB}' criado com sucesso ({tamanho_mb:.2f} MB)!")
    print(f"Poemas únicos salvos : {inseridos}")
    print(f"Duplicatas ignoradas : {duplicados}")
    print("=" * 55)


if __name__ == "__main__":
    criar_banco()