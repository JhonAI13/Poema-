
<div align="center">

# Poema²

**Um livro inteiro com 7.588 poemas compactados em QR Codes — para imprimir e ler 100% offline no celular.**

[![Abrir Leitor no Celular](https://img.shields.io/badge/1._Abrir_Leitor_(PWA)-22d3ee?style=for-the-badge&labelColor=000000)](https://jhonai13.github.io/Poema-/pwa/)
[![Baixar Livro PDF](https://img.shields.io/badge/2._Abrir_Livro_(PDF)-34d399?style=for-the-badge&labelColor=000000)](./Poema2_Livro.pdf)

![Poemas](https://img.shields.io/badge/Poemas-7.588-c084fc?style=flat-square&labelColor=000000)
![Densidade](https://img.shields.io/badge/Até_48_QRs_por_página-22d3ee?style=flat-square&labelColor=000000)
![Compressão](https://img.shields.io/badge/Redução-~58%25-34d399?style=flat-square&labelColor=000000)
![Offline](https://img.shields.io/badge/Modo_Avião-100%25_Offline-fbbf24?style=flat-square&labelColor=000000)

</div>

---

## Como usar o Livro (`Poema2_Livro.pdf`)

### 1. Abra o Livro
Baixe ou abra o arquivo [**`Poema2_Livro.pdf`**](./Poema2_Livro.pdf) na tela do computador (ou imprima em papel A4):
* **Páginas 1 e 2:** guardam a [**Biblioteca Compartilhada**](#glossario "Um pequeno dicionário de ~9 KB dividido em 12 QR Codes que ensina o celular a descompactar todos os poemas do livro.") (**12 QR Codes** grandes).
* **Páginas 3 em diante:** trazem os **7.588 poemas** em grade compacta (até **48 QR Codes por página**).

### 2. Abra o Leitor no Celular
* Acesse [**`https://jhonai13.github.io/Poema-/pwa/`**](https://jhonai13.github.io/Poema-/pwa/) no navegador do celular.
* *(Opcional)* Para funcionar até em **Modo Avião**, toque no menu do navegador (<kbd>⋮</kbd> no Android ou <kbd>Compartilhar</kbd> no iPhone) $\to$ **Adicionar à tela inicial / Instalar aplicativo**.

### 3. Leia qualquer Poema
1. O leitor já abre com a biblioteca pronta (<mark>Pronta</mark>).
2. Toque em **Abrir Câmera** e enquadre **1 único QR Code** dentro do quadrado azul.
3. **Dica de foco:** se a câmera embaçar muito perto da tela ou do papel, **afaste o celular uns 20 cm** e arraste o controle de **Zoom** (`1.8x` a `2.4x`).
4. Alternativa rápida: toque em **Tirar Foto / Imagem** para usar a foto de alta resolução da câmera do celular.

> [!TIP]
> **Poemas longos (`[1/2]`, `[2/2]`):** alguns poemas maiores foram divididos em 2 ou mais QR Codes. Basta escanear uma parte depois a outra (em qualquer ordem) que o app junta tudo automaticamente.

### Extra: Testando o carregamento das 2 primeiras páginas
Quer provar que o livro funciona só com o papel, mesmo sem nada salvo no app?
1. No app, toque em **Apagar Biblioteca** (o status muda para <mark>Sem Biblioteca</mark>).
2. Vá nas **Páginas 1 e 2** do `Poema2_Livro.pdf` e escaneie os **12 QR Codes** (`Biblioteca 1/12` até `12/12`, em qualquer ordem — ou use **Tirar Foto** da página inteira para ler vários de uma vez!).
3. Assim que completar `12/12`, a biblioteca é remontada no aparelho e salva offline.

---

## Como o projeto funciona (em 30 segundos)

Um `ZIP` comum não comprime bem textos curtos porque precisa repetir o dicionário dentro de cada arquivo. O **Poema²** separa o "dicionário" do livro inteiro nas **2 primeiras páginas** e transforma o texto dos poemas com [**regras do português**](#glossario "Regras 100% reversíveis: minúsculas inteligentes (Smart Case), remoção de espaço após pontuação e remoção do 'u' após 'q'.") + [**compressão compartilhada**](#glossario "Mapeamento de acentos para 1 byte (TABLE_1B) + blocos frequentes (BPE) + repetições internas (LZSS) + Huffman Canônico em Base45.").

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'background': '#000000', 'primaryColor': '#0c0c12', 'primaryTextColor': '#f3f4f8', 'primaryBorderColor': '#22d3ee', 'lineColor': '#22d3ee', 'fontFamily': 'system-ui' }}}%%
flowchart LR
    A["Banco de Poemas<br/>(7.588 textos)"] --> B["construir_poema2.py<br/>Regras PT-BR + Compressão"]
    B --> C["Poema2_Livro.pdf<br/>Págs 1-2: Biblioteca<br/>Págs 3+: Até 48 QRs/pág"]
    B --> D["App PWA<br/>(Já sincronizado)"]
    C -. "Câmera ou Foto<br/>(100% Offline)" .-> D

    style A fill:#000000,stroke:#22d3ee,stroke-width:2px,color:#f3f4f8
    style B fill:#000000,stroke:#c084fc,stroke-width:2px,color:#f3f4f8
    style C fill:#000000,stroke:#34d399,stroke-width:2px,color:#f3f4f8
    style D fill:#000000,stroke:#fbbf24,stroke-width:2px,color:#22d3ee
```

```diff
@@ Resultado real no banco de 7.588 poemas (7,23 MB -> 2,90 MB) @@
- Texto puro (UTF-8) : acentos gastam 2 bytes + sem dicionário compartilhado
+ Poema² (100% fiel) : ~58% de redução | 98,7% dos poemas cabem em 1 único QR Code!
```

<a id="glossario"></a>

<details>
<summary><strong>Glossário rápido (passe o mouse nos termos azuis acima ou abra aqui no celular)</strong></summary>

* **Biblioteca Compartilhada:** arquivo compacto (~9 KB) impresso em 12 QRs nas 2 primeiras páginas com tabela de caracteres, blocos frequentes e tabela Huffman.
* **Regras do português (`CASE`, `PUNCT`, `QU`):** removem maiúsculas previsíveis, espaço automático depois de vírgula/ponto e o `u` após `q`, restaurando tudo na leitura sem perder nenhuma letra.
* **Compressão compartilhada (`TABLE_1B` + `BPE` + `LZSS` + `Huffman`):** elimina os 2 bytes de acentos do UTF-8, troca pedaços frequentes da poesia por códigos curtos, reaproveita refrões internos e empacota em bits com cabeçalho de apenas 3 bits.
* **Base45 & `deflate-raw`:** `Base45` usa apenas 45 caracteres seguros no modo alfanumérico do QR Code; `deflate-raw` é o formato nativo usado para compactar a Biblioteca e decodificá-la direto no navegador.
* **PWA & `ZXing-WASM`:** aplicativo instalável que roda sem internet usando o leitor industrial `zxing-cpp` em WebAssembly + filtro de nitidez na câmera.

</details>

---
---

## Documentação Técnica para Devs e IAs (Manutenção Futura)

> [!IMPORTANT]
> Esta seção descreve **todos os arquivos da árvore do repositório** e o **contrato binário** entre Python e JavaScript para qualquer pessoa ou IA evoluir o projeto sem quebrar a leitura dos QR Codes.

### Mapa Completo dos Arquivos do Repositório

#### Raiz (`Poema²/`)
| Arquivo / Pasta | Papel no Projeto | Notas de Manutenção |
| :--- | :--- | :--- |
| **`construir_poema2.py`** | **Script mestre único (build completo).** Recria `pwa/`, baixa leitores offline (`zxing_reader.*`, `jsQR.js`), lê `poemas_selecionados.db`, constrói a biblioteca, audita 100% dos poemas em ida/volta, grava `pwa/lib_default.js` e renderiza `Poema2_Livro.pdf`. | **Fonte única da verdade.** Os arquivos de `pwa/` ficam embutidos em strings dentro dele — se editar `pwa/` à mão, espelhe em `construir_poema2.py`. |
| **`Poema2_Livro.pdf`** | **Livro vetorial A4 pronto para impressão (versionado no Git).** Págs. 1–2: Biblioteca (`2×3`, 12 QRs `V~20-L`); Págs. 3+: Poemas (`6×8` = 48/pág até `V11-L`; `2×2` para `V12–V40`; divisão automática em `M...` se passar de `2.700 B`). | Gerado por `construir_poema2.py` e liberado no `.gitignore` para acesso direto no GitHub. |
| **`poemas_selecionados.db`** | **Banco SQLite relacional curado** (tabelas `poemas` e `autores` com 86 autores filtrados). | Entrada principal de `construir_poema2.py` (mantido no `.gitignore`). |
| **`README.md`** | Guia de uso do PDF/PWA (topo) e especificação técnica para devs/IAs (base). | Versionado no Git. |
| **`.gitignore`** | Ignora `.venv/`, `*.db`, `corpora_*`, `*.log`, `__pycache__/`. | **Liberados no Git:** `Poema2_Livro.pdf` e toda a pasta `pwa/` (incluindo `.wasm`). |
| **`.gitattributes`** | Regras de normalização de texto/binários do Git. | Versionado no Git. |
| **`.vscode/settings.json`** | Preferências locais do editor (ex.: interpretador `.venv`). | Local. |
| **`.venv/`** | Ambiente virtual Python (`segno`, `reportlab`, `zstandard`, etc.). | Local (ignorado no Git). |
| **`state/`** | Pasta auxiliar de estado/checkpoints de scripts de coleta/análise. | Local. |

#### Pasta `pwa/` *(Publicada no GitHub Pages: `main` $\to$ `/pwa`)*
| Arquivo | Função |
| :--- | :--- |
| **`index.html`** | Interface AMOLED (`#000000`) com gerenciador da Biblioteca (`Apagar`/`Restaurar`, slots `1/12..12/12`), mira azul da câmera, slider de zoom, lanterna, upload de foto e exibição do poema. |
| **`app.js`** | Motor cliente completo: Base45, `DecompressionStream('deflate-raw')`, Trie Huffman (`BigInt`), LZSS, `TABLE_1B`, reversão `QU`/`PUNCT`/`CASE`, filtro de nitidez/contraste (`enhanceImageData`), multi-recorte (`60%`/`44%`) e cascata `ZXing-WASM` $\to$ `BarcodeDetector` $\to$ `jsQR`. |
| **`lib_default.js`** | Exporta `window.DEFAULT_LIBRARY_CHUNKS` com as mesmas 12 strings `L1/12:...` das 2 primeiras páginas do PDF. |
| **`zxing_reader.js`** & **`zxing_reader.wasm`** | Binário WebAssembly e wrapper IIFE do `zxing-wasm` (`v3.1.8`) para decodificação offline. |
| **`jsQR.js`** | Decodificador `jsQR` (`v1.4.0`) salvo localmente como fallback offline. |
| **`manifest.json`** & **`icon.svg`** | Manifesto instalável (`display: standalone`, `#000000`) e ícone vetorial `P²`. |
| **`sw.js`** | Service Worker offline (`CACHE = "poema2-v6"`). **Regra:** sempre incremente a versão de `CACHE` ao atualizar `pwa/`. |

#### Dados Brutos e Experimentos (`corpora_*` e `testes/`)
> [!WARNING]
> **Cuidado com caminhos relativos em `testes/`:** os scripts abaixo originalmente ficavam na raiz e foram movidos para `testes/`. Caso precise rodá-los novamente, ajuste os caminhos (`../`) ou execute a partir do diretório correto.

* **`corpora_brutos/`** (`stichotheque-pt/`, `stichotheque-pt.zip`): downloads originais brutos.
* **`corpora_prontos_txt/`** (`pt_pessoana_obras.txt`, `pt_poems_in_portuguese.txt`, `pt_stichotheque.txt`): textos limpos separados por `<<<FIM_POEMA>>>`.
* **`testes/baixar_corpora.py`** & **`download_corpora.log`**: coleta inicial das fontes online + log.
* **`testes/criar_banco.py`** & **`testes/poemas.db`**: gera banco SQLite geral com desduplicação por hash e índice `FTS5`.
* **`testes/filtrar_autores.py`**: extrai os 86 autores curados (agrupando heterônimos de Fernando Pessoa) para criar `poemas_selecionados.db`.
* **`testes/app.py`**: dashboard Streamlit para busca semântica (TF-IDF), busca exata (FTS5) e estatísticas em `poemas.db`.
* **`testes/testar_compressao_poemas.py`** & **`resultado_compressao.json`**: benchmark paralelo com 131 combinações (`HUFFMAN_BPE`, `ZLIB_DICT`, `ZSTD_DICT`, `BWT+MTF`).
* **`testes/resultado_refinado.json`**: refinamento do `ZSTD_DICT` (`dict=32K`, `58,68%` de redução) que revelou os 10 Cantos d'*Os Lusíadas* (`25–46 KB`).
* **`testes/analisar_viabilidade_qr.py`** & **`relatorio_autores_qr.csv`**: relatório CSV de viabilidade por autor/QR Code.

---

### Contrato Binário (Crítico: Python $\leftrightarrow$ JavaScript)

> [!CAUTION]
> Alterar qualquer regra abaixo em `construir_poema2.py` exige alteração idêntica em `PWA_APP_JS`, caso contrário os QR Codes antigos ou novos falharão na leitura.

1. **Prefixos e Base45 (Modo Alfanumérico):**
   * Biblioteca: `L{idx}/{total}:{base45}` | Poema único: `P:{base45}` | Poema longo: `M{pid}/{part}/{total}:{base45}`
   * O caractere espaço (<kbd> </kbd>, índice `36` do alfabeto Base45) é um símbolo válido: **nunca** use `.trim()` ao limpar o retorno do scanner — remova apenas `\r\n\t`.
2. **Estrutura de `lib_blob` (comprimido em `zlib wbits=-15`):**
   ```text
   [4B Magic: "PM2\x01"] [1B flags: 0x0F] [1B n_chars]
   [n_chars x (1B len_utf8 + utf8)] [2B uint16_be n_dict]
   [n_dict x (1B len_tok + tok_bytes)] [(256 + n_dict + 1)B comprimentos Huffman]
   ```
3. **Bitstream do Poema (MSB-first):**
   * Os 3 bits mais altos do byte `0` armazenam `pad` (`0..7`).
   * Símbolos: `0..255` = byte cru; `256..(256+n_dict-1)` = bloco BPE; `sym_lz = 256+n_dict` = cópia LZSS com `10 bits` (`dist - 1`, `1..1024`) + `4 bits` (`len - 5`, `5..20`).
   * A Trie em JS usa `BigInt` (`code <<= BigInt(...)`) para evitar overflow de 32 bits.
4. **Ordem de Regras & Escapes:**
   * Ida: `apply_smart_case` (`\x03`) $\to$ `apply_punct_space` (`\x02`) $\to$ `apply_qu` (`\x01`) $\to$ `TABLE_1B`.
   * Volta: `TABLE_1B` $\to$ `revert_qu` $\to$ `revert_punct_space` $\to$ `revert_smart_case`.
   * Escapes literais usam sempre `ESC + ESC` (ex.: `\x02\x02`). O case-folding restringe-se à faixa Latin (`ASCII + 0x00C0..0x024F`, exceto `×`/`÷`) e o JS usa `Array.from(text)` para paridade de índices Unicode.
5. **Geração de QR:**
   * Sempre use `segno.make_qr(..., error="l", mode="alphanumeric")` (nunca `segno.make(...)`) para impedir geração automática de *Micro QR* em poemas minúsculos.

---

### Parâmetros Rápidos & Próximos Passos

* **Como regenerar tudo localmente:**
  ```bash
  pip install segno reportlab
  python construir_poema2.py
  ```
* **Ajustes no topo de `construir_poema2.py`:** `MAX_POEM_ORIG_BYTES` (`10_000`), `MAX_LIB_BYTES` (`9_500`), `NUM_LIB_QRS` (`12`), `GRID_COLS/ROWS` (`6×8`), `DENSE_QR_VERSION_THRESHOLD` (`12`) e `MAX_POEMS_BOOK` (`None`).
* **Ideias para evoluções futuras:**
  - [ ] Tratar os 42 textos `> 10 KB` (ex.: dividir os 10 Cantos d'*Os Lusíadas* por estrofe para caberem em 1 QR pequeno cada).
  - [ ] Exibir título/autor dentro do leitor PWA e adicionar histórico/busca offline de poemas escaneados.
  - [ ] Avaliar suporte a Zstd com dicionário em `.wasm` no navegador (ou evoluir para o projeto *"100 Livros em 1 Livro"* com blocos por capítulo + LZMA/PPM + Modo Binário).
