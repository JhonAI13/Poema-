import logging
import os
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==============================================================================
# CONFIGURAÇÕES GERAIS (SOMENTE PORTUGUÊS)
# ==============================================================================
PASTA_BRUTOS = Path("corpora_brutos")
PASTA_SAIDA_TXT = Path("corpora_prontos_txt")
SEPARADOR = "\n\n<<<FIM_POEMA>>>\n\n"
TIMEOUT_HTTP = (10, 120)

PASTA_BRUTOS.mkdir(parents=True, exist_ok=True)
PASTA_SAIDA_TXT.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("download_corpora.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("corpora_pt")


# ==============================================================================
# UTILITÁRIOS DE REDE, VALIDAÇÃO E CONVERSÃO
# ==============================================================================
def criar_sessao_http() -> requests.Session:
    sessao = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=2.0,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "HEAD"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    sessao.mount("https://", adapter)
    sessao.mount("http://", adapter)
    sessao.headers.update({"User-Agent": "PoetryCorpusDownloaderPT/1.0"})
    return sessao


def baixar_arquivo_seguro(
    sessao: requests.Session,
    url: str,
    destino: Path,
    tipo_esperado: Optional[str] = None,
) -> Path:
    if destino.exists() and destino.stat().st_size > 0:
        log.info(f"Arquivo já existe, pulando download: {destino.name}")
        return destino

    tmp = destino.with_suffix(destino.suffix + ".part")
    if tmp.exists():
        tmp.unlink()

    log.info(f"Baixando: {url}")
    try:
        with sessao.get(url, stream=True, timeout=TIMEOUT_HTTP, allow_redirects=True) as resp:
            if resp.status_code >= 400:
                raise requests.HTTPError(f"HTTP {resp.status_code} ao acessar {url}", response=resp)

            content_type = resp.headers.get("Content-Type", "").lower()
            if tipo_esperado in {"json", "zip", "txt", "csv"} and "text/html" in content_type:
                raise ValueError(f"Link retornou HTML em vez de {tipo_esperado}.")

            tamanho_esperado = resp.headers.get("Content-Length")
            tamanho_esperado = int(tamanho_esperado) if tamanho_esperado and tamanho_esperado.isdigit() else None

            baixado = 0
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 64):
                    if chunk:
                        f.write(chunk)
                        baixado += len(chunk)

        if baixado == 0:
            raise ValueError("Arquivo baixado veio vazio (0 bytes).")

        if tamanho_esperado is not None and baixado != tamanho_esperado:
            raise IOError(f"Download incompleto: esperado {tamanho_esperado} B, recebido {baixado} B.")

        if tipo_esperado in {"json", "txt", "csv"}:
            with open(tmp, "rb") as f:
                inicio = f.read(256).lstrip().lower()
            if inicio.startswith(b"<!doctype html") or inicio.startswith(b"<html"):
                raise ValueError("O arquivo baixado contém HTML em vez de dados válidos.")

        if tipo_esperado == "zip":
            with zipfile.ZipFile(tmp, "r") as zf:
                erro_zip = zf.testzip()
                if erro_zip is not None:
                    raise zipfile.BadZipFile(f"Arquivo corrompido dentro do ZIP: {erro_zip}")

        os.replace(tmp, destino)
        log.info(f"Download concluído ({baixado / (1024*1024):.2f} MB): {destino.name}")
        return destino

    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def detectar_colunas(colunas) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    mapa = {str(c).strip().lower(): c for c in colunas}

    def achar(candidatos):
        for cand in candidatos:
            if cand in mapa:
                return mapa[cand]
        return None

    col_texto = achar(["content", "poem", "text", "body", "poema", "texto", "verse"])
    col_titulo = achar(["title", "titulo", "título", "name", "nome"])
    col_autor = achar(["author", "poet", "autor", "poeta", "writer"])
    return col_titulo, col_autor, col_texto


def ler_dataframe_robusto(caminho: Path) -> pd.DataFrame:
    sufixo = caminho.suffix.lower()
    if sufixo == ".json":
        try:
            return pd.read_json(caminho, encoding="utf-8")
        except ValueError:
            return pd.read_json(caminho, lines=True, encoding="utf-8")

    if sufixo == ".csv":
        for enc in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
            try:
                return pd.read_csv(caminho, encoding=enc, on_bad_lines="skip")
            except UnicodeDecodeError:
                continue
        raise ValueError(f"Não foi possível decodificar o CSV {caminho.name}.")

    raise ValueError(f"Formato não suportado: {caminho}")


def exportar_df_para_txt(df: pd.DataFrame, destino_txt: Path) -> int:
    col_titulo, col_autor, col_texto = detectar_colunas(df.columns)
    if col_texto is None:
        raise ValueError(f"Coluna de texto não encontrada. Colunas: {list(df.columns)}")

    total = 0
    with open(destino_txt, "w", encoding="utf-8") as out:
        for _, row in df.iterrows():
            texto_raw = row.get(col_texto)
            if pd.isna(texto_raw):
                continue
            texto = str(texto_raw).strip()
            if not texto:
                continue

            cabecalho = []
            if col_titulo and pd.notna(row.get(col_titulo)):
                cabecalho.append(f"Título: {str(row[col_titulo]).strip()}")
            if col_autor and pd.notna(row.get(col_autor)):
                cabecalho.append(f"Autor: {str(row[col_autor]).strip()}")

            bloco = ("\n".join(cabecalho) + "\n\n" + texto) if cabecalho else texto
            out.write(bloco + SEPARADOR)
            total += 1

    return total


# ==============================================================================
# CORPORA EM PORTUGUÊS
# ==============================================================================
def _tag_sem_ns(elem) -> str:
    return elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag


def baixar_stichotheque_pt(sessao: requests.Session) -> Tuple[bool, str]:
    """[PT] Poemas em domínio público (GitLab - stichotheque-pt)."""
    urls_tentativa = [
        "https://gitlab.com/stichotheque/stichotheque-pt/-/archive/master/stichotheque-pt-master.zip",
        "https://gitlab.com/stichotheque/stichotheque-pt/-/archive/main/stichotheque-pt-main.zip",
    ]
    zip_path = PASTA_BRUTOS / "stichotheque-pt.zip"
    extract_dir = PASTA_BRUTOS / "stichotheque-pt"
    saida = PASTA_SAIDA_TXT / "pt_stichotheque.txt"

    ultimo_erro = None
    if not zip_path.exists() or zip_path.stat().st_size == 0:
        for url in urls_tentativa:
            try:
                baixar_arquivo_seguro(sessao, url, zip_path, tipo_esperado="zip")
                ultimo_erro = None
                break
            except Exception as e:
                ultimo_erro = e
                log.warning(f"Falha ao tentar {url}: {e}")
        if ultimo_erro:
            raise ultimo_erro

    extract_dir.mkdir(parents=True, exist_ok=True)
    destino_base = extract_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            alvo = (destino_base / member.filename).resolve()
            if not alvo.is_relative_to(destino_base):
                raise ValueError(f"Caminho inseguro detectado no ZIP: {member.filename}")
        zf.extractall(destino_base)

    xmls = sorted(extract_dir.rglob("*.xml"))
    if not xmls:
        raise FileNotFoundError("Nenhum XML encontrado dentro do stichotheque-pt.")

    total_poemas = 0
    erros_xml = 0
    with open(saida, "w", encoding="utf-8") as out:
        for xml_file in xmls:
            try:
                root = ET.parse(xml_file).getroot()
            except ET.ParseError as e:
                erros_xml += 1
                log.warning(f"XML inválido ignorado ({xml_file.name}): {e}")
                continue

            autor_global = ""
            titulo_obra = ""
            for elem in root.iter():
                t = _tag_sem_ns(elem)
                if t == "author" and not autor_global and elem.text:
                    autor_global = elem.text.strip()
                elif t == "title" and not titulo_obra and elem.text:
                    titulo_obra = elem.text.strip()

            divs_com_verso = []
            for div in root.iter():
                if _tag_sem_ns(div) == "div":
                    tem_verso = any(_tag_sem_ns(c) == "l" for c in div.iter())
                    filho_div_com_verso = any(
                        _tag_sem_ns(sub) == "div" and any(_tag_sem_ns(l) == "l" for l in sub.iter())
                        for sub in list(div)
                    )
                    if tem_verso and not filho_div_com_verso:
                        divs_com_verso.append(div)

            blocos = divs_com_verso if divs_com_verso else [root]
            for bloco_elem in blocos:
                titulo_poema = ""
                for child in bloco_elem:
                    if _tag_sem_ns(child) == "head":
                        titulo_poema = "".join(child.itertext()).strip()
                        break

                versos = [
                    "".join(l.itertext()).strip()
                    for l in bloco_elem.iter()
                    if _tag_sem_ns(l) == "l"
                ]
                versos = [v for v in versos if v]
                if not versos:
                    continue

                cab = []
                if titulo_poema:
                    cab.append(f"Título: {titulo_poema}")
                elif titulo_obra:
                    cab.append(f"Obra: {titulo_obra}")
                if autor_global:
                    cab.append(f"Autor: {autor_global}")

                texto_poema = ("\n".join(cab) + "\n\n" if cab else "") + "\n".join(versos)
                out.write(texto_poema + SEPARADOR)
                total_poemas += 1

    msg = f"{total_poemas} blocos/poemas salvos em {saida.name}"
    if erros_xml:
        msg += f" ({erros_xml} XMLs ignorados)"
    return True, msg


def baixar_pessoana(sessao: requests.Session) -> Tuple[bool, str]:
    """[PT] Obras clássicas já em .txt limpo (mistura prosa e poesia)."""
    url = "https://huggingface.co/datasets/vreabernardo/pessoana/resolve/main/data/full.txt"
    saida = PASTA_SAIDA_TXT / "pt_pessoana_obras.txt"
    baixar_arquivo_seguro(sessao, url, saida, tipo_esperado="txt")
    return True, f"Obras salvas diretamente em {saida.name}"


def baixar_poems_in_portuguese() -> Tuple[bool, str]:
    """[PT] ~15.500 poemas em português (Kaggle)."""
    try:
        import kagglehub
    except ImportError:
        return False, "Biblioteca 'kagglehub' não instalada (rode: pip install kagglehub)."

    try:
        caminho_cache = Path(kagglehub.dataset_download("oliveirasp6/poems-in-portuguese"))
    except Exception as e:
        return False, f"Falha no Kaggle: {e}. Dica: configure ~/.kaggle/kaggle.json ou rode kagglehub.login()."

    arquivos = list(caminho_cache.rglob("*.csv")) + list(caminho_cache.rglob("*.json"))
    if not arquivos:
        return False, f"Nenhum CSV/JSON encontrado em {caminho_cache}."

    dfs = [ler_dataframe_robusto(arq) for arq in arquivos]
    df_unico = pd.concat(dfs, ignore_index=True)

    saida = PASTA_SAIDA_TXT / "pt_poems_in_portuguese.txt"
    qtd = exportar_df_para_txt(df_unico, saida)
    return True, f"{qtd} poemas salvos em {saida.name}"


# ==============================================================================
# EXECUÇÃO PRINCIPAL
# ==============================================================================
def main():
    sessao = criar_sessao_http()

    tarefas = [
        ("PT - Stichotheque-pt (GitLab)", lambda: baixar_stichotheque_pt(sessao)),
        ("PT - Poems in Portuguese (Kaggle)", baixar_poems_in_portuguese),
        # Comente a linha abaixo se quiser APENAS arquivos separados poema a poema:
        ("PT - Pessoana (Hugging Face)", lambda: baixar_pessoana(sessao)),
    ]

    resultados = []
    for nome, funcao in tarefas:
        log.info(f"--- Iniciando: {nome} ---")
        try:
            ok, msg = funcao()
            resultados.append((nome, ok, msg))
        except Exception as e:
            log.exception(f"[ERRO CRÍTICO ISOLADO] {nome} falhou: {e}")
            resultados.append((nome, False, str(e)))

    print("\n" + "=" * 70)
    print("RESUMO FINAL DO DOWNLOAD (SOMENTE PORTUGUÊS)")
    print("=" * 70)
    for nome, ok, msg in resultados:
        status = "OK  " if ok else "ERRO"
        print(f"[{status}] {nome:<38} -> {msg}")
    print("=" * 70)


if __name__ == "__main__":
    main()