import re
import sqlite3
import statistics
import unicodedata
from pathlib import Path

DB_ORIGEM = Path("poemas.db")
DB_DESTINO = Path("poemas_selecionados.db")

# Mapeamento dos 86 autores: nome canônico -> (região/idioma, lista de variações aceitas)
AUTORES_ALVO = {
    # --- LÍNGUA PORTUGUESA (BRASIL / PORTUGAL / MOÇAMBIQUE) ---
    "Fernando Pessoa": ("Portugal", [
        "fernando pessoa", "alberto caeiro", "alvaro de campos", "ricardo reis", "bernardo soares"
    ]),
    "Luís de Camões": ("Portugal", ["luis de camoes", "luis vaz de camoes", "camoes"]),
    "Carlos Drummond de Andrade": ("Brasil", ["carlos drummond de andrade", "drummond"]),
    "Manuel Bandeira": ("Brasil", ["manuel bandeira"]),
    "João Cabral de Melo Neto": ("Brasil", ["joao cabral de melo neto", "joao cabral"]),
    "Cecília Meireles": ("Brasil", ["cecilia meireles"]),
    "Sophia de Mello Breyner Andresen": ("Portugal", [
        "sophia de mello breyner andresen", "sophia de mello breyner"
    ]),
    "Herberto Helder": ("Portugal", ["herberto helder"]),
    "Eugénio de Andrade": ("Portugal", ["eugenio de andrade"]),
    "Gregório de Matos": ("Brasil", ["gregorio de matos", "gregorio de matos guerra"]),
    "Cruz e Sousa": ("Brasil", ["cruz e sousa", "cruz e souza", "joao da cruz e sousa"]),
    "Augusto dos Anjos": ("Brasil", ["augusto dos anjos"]),
    "Castro Alves": ("Brasil", ["castro alves", "antonio frederico de castro alves"]),
    "Gonçalves Dias": ("Brasil", ["goncalves dias", "antonio goncalves dias"]),
    "Álvares de Azevedo": ("Brasil", ["alvares de azevedo", "manuel antonio alvares de azevedo"]),
    "Ferreira Gullar": ("Brasil", ["ferreira gullar"]),
    "Mário Quintana": ("Brasil", ["mario quintana"]),
    "Hilda Hilst": ("Brasil", ["hilda hilst"]),
    "Manoel de Barros": ("Brasil", ["manoel de barros"]),
    "Paulo Leminski": ("Brasil", ["paulo leminski"]),
    "Vinicius de Moraes": ("Brasil", ["vinicius de moraes", "vinicius de morais"]),
    "Adélia Prado": ("Brasil", ["adelia prado"]),
    "Murilo Mendes": ("Brasil", ["murilo mendes"]),
    "Jorge de Lima": ("Brasil", ["jorge de lima"]),
    "Mário de Andrade": ("Brasil", ["mario de andrade"]),
    "Oswald de Andrade": ("Brasil", ["oswald de andrade"]),
    "Olavo Bilac": ("Brasil", ["olavo bilac", "olavo braz martins dos guimaraes bilac"]),
    "Tomás Antônio Gonzaga": ("Brasil", ["tomas antonio gonzaga", "tomaz antonio gonzaga"]),
    "Cláudio Manuel da Costa": ("Brasil", ["claudio manuel da costa", "claudio manoel da costa"]),
    "Cora Coralina": ("Brasil", ["cora coralina"]),
    "Ana Cristina Cesar": ("Brasil", ["ana cristina cesar", "ana cristina cesar ana c"]),
    "Orides Fontela": ("Brasil", ["orides fontela"]),
    "Cesário Verde": ("Portugal", ["cesario verde"]),
    "Camilo Pessanha": ("Portugal", ["camilo pessanha", "camillo pessanha"]),
    "Florbela Espanca": ("Portugal", ["florbela espanca"]),
    "Bocage": ("Portugal", ["bocage", "manuel maria barbosa du bocage"]),
    "Antero de Quental": ("Portugal", ["antero de quental", "anthero de quental"]),
    "Mário de Sá-Carneiro": ("Portugal", ["mario de sa carneiro"]),
    "Ruy Belo": ("Portugal", ["ruy belo"]),
    "Jorge de Sena": ("Portugal", ["jorge de sena"]),
    "Alexandre O'Neill": ("Portugal", ["alexandre o neill", "alexandre oneill"]),
    "Almeida Garrett": ("Portugal", ["almeida garrett", "joao baptista da silva leitao de almeida garrett"]),
    "Gil Vicente": ("Portugal", ["gil vicente"]),
    "José Craveirinha": ("Moçambique", ["jose craveirinha"]),

    # --- INTERNACIONAIS ---
    "William Shakespeare": ("Internacional", ["william shakespeare", "shakespeare"]),
    "Charles Baudelaire": ("Internacional", ["charles baudelaire", "baudelaire"]),
    "Arthur Rimbaud": ("Internacional", ["arthur rimbaud", "rimbaud"]),
    "Stéphane Mallarmé": ("Internacional", ["stephane mallarme", "mallarme"]),
    "Paul Verlaine": ("Internacional", ["paul verlaine", "verlaine"]),
    "Federico García Lorca": ("Internacional", ["federico garcia lorca", "garcia lorca"]),
    "Pablo Neruda": ("Internacional", ["pablo neruda"]),
    "Jorge Luis Borges": ("Internacional", ["jorge luis borges"]),
    "César Vallejo": ("Internacional", ["cesar vallejo"]),
    "Octavio Paz": ("Internacional", ["octavio paz"]),
    "Rubén Darío": ("Internacional", ["ruben dario"]),
    "Antonio Machado": ("Internacional", ["antonio machado"]),
    "Gabriela Mistral": ("Internacional", ["gabriela mistral"]),
    "Alejandra Pizarnik": ("Internacional", ["alejandra pizarnik"]),
    "Emily Dickinson": ("Internacional", ["emily dickinson"]),
    "Walt Whitman": ("Internacional", ["walt whitman"]),
    "T. S. Eliot": ("Internacional", ["t s eliot", "ts eliot", "thomas stearns eliot"]),
    "Ezra Pound": ("Internacional", ["ezra pound"]),
    "William Butler Yeats": ("Internacional", ["william butler yeats", "w b yeats", "wb yeats"]),
    "Edgar Allan Poe": ("Internacional", ["edgar allan poe"]),
    "William Blake": ("Internacional", ["william blake"]),
    "John Keats": ("Internacional", ["john keats"]),
    "Sylvia Plath": ("Internacional", ["sylvia plath"]),
    "Elizabeth Bishop": ("Internacional", ["elizabeth bishop"]),
    "W. H. Auden": ("Internacional", ["w h auden", "wh auden", "wystan hugh auden"]),
    "Rainer Maria Rilke": ("Internacional", ["rainer maria rilke", "rilke"]),
    "Goethe": ("Internacional", ["goethe", "johann wolfgang von goethe"]),
    "Friedrich Hölderlin": ("Internacional", ["friedrich holderlin", "holderlin"]),
    "Paul Celan": ("Internacional", ["paul celan"]),
    "Bertolt Brecht": ("Internacional", ["bertolt brecht", "brecht"]),
    "Giacomo Leopardi": ("Internacional", ["giacomo leopardi", "leopardi"]),
    "Eugenio Montale": ("Internacional", ["eugenio montale", "montale"]),
    "Anna Akhmatova": ("Internacional", ["anna akhmatova", "akhmatova"]),
    "Marina Tsvetaeva": ("Internacional", ["marina tsvetaeva", "tsvetaeva"]),
    "Vladimir Maiakovski": ("Internacional", ["vladimir maiakovski", "vladimir mayakovsky", "maiakovski"]),
    "Alexandre Pushkin": ("Internacional", ["alexandre pushkin", "aleksandr pushkin", "alexander pushkin", "pushkin"]),
    "Wisława Szymborska": ("Internacional", ["wislawa szymborska", "szymborska"]),
    "Konstantínos Kaváfis": ("Internacional", ["konstantinos kavafis", "kavafis", "cavafy", "constantine cavafy"]),
    "Safo": ("Internacional", ["safo", "sappho"]),
    "Ovídio": ("Internacional", ["ovidio", "ovid", "publio ovidio nasao"]),
    "Francesco Petrarca": ("Internacional", ["francesco petrarca", "petrarca", "petrarch"]),
    "Li Po": ("Internacional", ["li po", "li bai"]),
}


def normalizar_nome(texto: str) -> str:
    # Remove conteúdo entre parênteses/colchetes (ex.: datas "1888-1935")
    sem_obs = re.sub(r"[\(\[].*?[\)\]]", " ", texto)
    nfkd = unicodedata.normalize("NFKD", sem_obs)
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    # Troca pontuação/hífens por espaço e colapsa espaços
    limpo = re.sub(r"[^a-z0-9\s]", " ", sem_acento)
    return " ".join(limpo.split())


def construir_mapa_aliases():
    mapa = {}
    for canonico, (_, aliases) in AUTORES_ALVO.items():
        for alias in aliases:
            mapa[normalizar_nome(alias)] = canonico
        mapa[normalizar_nome(canonico)] = canonico
    return mapa


def criar_banco_filtrado():
    if not DB_ORIGEM.exists():
        raise FileNotFoundError(
            f"Banco '{DB_ORIGEM}' não encontrado. Execute primeiro 'python criar_banco.py'."
        )

    mapa_aliases = construir_mapa_aliases()

    conn_orig = sqlite3.connect(DB_ORIGEM)
    conn_orig.row_factory = sqlite3.Row
    rows = conn_orig.execute("""
        SELECT titulo, autor, fonte, texto, texto_norm, num_versos, num_palavras, num_caracteres, hash_conteudo
        FROM poemas
    """).fetchall()
    conn_orig.close()

    poemas_por_autor = {canonico: [] for canonico in AUTORES_ALVO}

    for r in rows:
        autor_norm = normalizar_nome(r["autor"])
        canonico = mapa_aliases.get(autor_norm)
        if canonico:
            poemas_por_autor[canonico].append(r)

    if DB_DESTINO.exists():
        DB_DESTINO.unlink()

    conn_dest = sqlite3.connect(DB_DESTINO)
    cur = conn_dest.cursor()

    cur.execute("""
        CREATE TABLE autores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT UNIQUE NOT NULL,
            regiao TEXT NOT NULL,
            qtd_poemas INTEGER NOT NULL,
            media_versos REAL NOT NULL,
            mediana_versos REAL NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE poemas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            autor_id INTEGER NOT NULL,
            autor TEXT NOT NULL,
            autor_original TEXT NOT NULL,
            titulo TEXT NOT NULL,
            fonte TEXT NOT NULL,
            texto TEXT NOT NULL,
            texto_norm TEXT NOT NULL,
            num_versos INTEGER NOT NULL,
            num_palavras INTEGER NOT NULL,
            num_caracteres INTEGER NOT NULL,
            hash_conteudo TEXT UNIQUE NOT NULL,
            FOREIGN KEY (autor_id) REFERENCES autores(id)
        )
    """)

    cur.execute("CREATE INDEX idx_sel_autor_id ON poemas(autor_id)")
    cur.execute("CREATE INDEX idx_sel_autor ON poemas(autor)")
    cur.execute("CREATE INDEX idx_sel_titulo ON poemas(titulo)")

    fts_ok = True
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
        fts_ok = False

    total_inseridos = 0
    encontrados = []
    nao_encontrados = []

    for canonico, (regiao, _) in AUTORES_ALVO.items():
        lista = poemas_por_autor[canonico]
        if not lista:
            nao_encontrados.append((canonico, regiao))
            continue

        versos_lista = [item["num_versos"] for item in lista]
        media_v = statistics.mean(versos_lista)
        mediana_v = statistics.median(versos_lista)

        cur.execute(
            """
            INSERT INTO autores (nome, regiao, qtd_poemas, media_versos, mediana_versos)
            VALUES (?, ?, ?, ?, ?)
            """,
            (canonico, regiao, len(lista), round(media_v, 2), round(mediana_v, 2)),
        )
        autor_id = cur.lastrowid

        inseridos_autor = 0
        for item in lista:
            try:
                cur.execute(
                    """
                    INSERT INTO poemas (
                        autor_id, autor, autor_original, titulo, fonte, texto,
                        texto_norm, num_versos, num_palavras, num_caracteres, hash_conteudo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        autor_id,
                        canonico,
                        item["autor"],
                        item["titulo"],
                        item["fonte"],
                        item["texto"],
                        item["texto_norm"],
                        item["num_versos"],
                        item["num_palavras"],
                        item["num_caracteres"],
                        item["hash_conteudo"],
                    ),
                )
                inseridos_autor += 1
                total_inseridos += 1
            except sqlite3.IntegrityError:
                pass

        encontrados.append((canonico, regiao, inseridos_autor, media_v, mediana_v))

    if fts_ok:
        cur.execute("INSERT INTO poemas_fts(poemas_fts) VALUES('rebuild')")

    conn_dest.commit()
    conn_dest.close()

    encontrados.sort(key=lambda x: x[2], reverse=True)

    print("\n" + "=" * 72)
    print(f"BANCO GERADO: {DB_DESTINO} ({DB_DESTINO.stat().st_size / (1024*1024):.2f} MB)")
    print(f"Total de poemas separados : {total_inseridos}")
    print(f"Autores encontrados       : {len(encontrados)} de {len(AUTORES_ALVO)}")
    print(f"Autores com 0 poemas      : {len(nao_encontrados)}")
    print("=" * 72)

    if encontrados:
        print("\nAUTORES ENCONTRADOS:")
        for nome, reg, qtd, med, medn in encontrados:
            print(f" - {nome:<34} ({reg:<13}) -> {qtd:>5} poemas | média {med:>5.1f} versos | mediana {medn:>5.1f}")

    if nao_encontrados:
        print("\nAUTORES NÃO ENCONTRADOS NA BASE ATUAL (0 poemas):")
        for nome, reg in nao_encontrados:
            print(f" - {nome} ({reg})")


if __name__ == "__main__":
    criar_banco_filtrado()