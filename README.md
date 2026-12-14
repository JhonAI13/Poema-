<div align="center">

# Poema²

**Um livro inteiro de poesia em português compactado em QR Codes — lido 100% offline no celular.**

[![Abrir PWA](https://img.shields.io/badge/Abrir_Leitor_PWA-22d3ee?style=for-the-badge&logo=googlechrome&logoColor=000000&labelColor=000000)](https://jhonai13.github.io/Poema-/pwa/)
![Poemas](https://img.shields.io/badge/Poemas-7.588-34d399?style=for-the-badge&labelColor=000000)
![Compressão](https://img.shields.io/badge/Compressão-57.99%25-c084fc?style=for-the-badge&labelColor=000000)
![Offline](https://img.shields.io/badge/Modo_Avião-100%25_Offline-fbbf24?style=for-the-badge&labelColor=000000)

</div>

---

## 1. O que é este projeto?

> [!NOTE]
> **Dica de leitura (estilo Obsidian):** passe o mouse sobre qualquer termo azul destacado abaixo (como [**Biblioteca Compartilhada**](#glossario "Pequeno arquivo de ~9 KB impresso em 12 QR Codes nas 2 primeiras páginas do livro, compartilhado por todos os poemas.")) para abrir um pop-up rápido com a explicação. Se estiver no celular, clique no termo para pular direto ao Glossário.

O **Poema²** transforma um [**corpus**](#glossario "Coleção organizada de mais de 7.500 poemas em português reunidos em um banco SQLite.") de poesia brasileira em um **livro físico imprimível em PDF** (`Poema2_Livro.pdf`), onde cada poema vira um [**QR Code**](#glossario "Código 2D impresso no papel. Aqui ele guarda o poema comprimido em Base45 para leitura rápida e sem falhas.") compacto — cabendo até **48 poemas por página A4**.

### Por que os QR Codes ficam tão pequenos?

Comprimir textos curtos (como um poema de 300 letras) com um `ZIP` comum funciona mal, porque todo compressor precisa guardar o "dicionário" dentro de cada arquivo. O **Poema²** resolve isso dividindo o livro em **duas partes**:

1. **As 2 Primeiras Páginas (<mark>O Cérebro do Livro</mark>):** guardam **12 QR Codes** com a [**Biblioteca Compartilhada**](#glossario "Contém 3 peças: tabela de 255 caracteres em 1 byte, blocos BPE mais comuns da poesia e tabela de comprimentos Huffman."), comprimida em [**deflate-raw**](#glossario "Formato padrão de compressão que os navegadores de celular decodificam nativamente sem precisar de bibliotecas externas.").
2. **As Páginas Seguintes (<mark>Os Poemas</mark>):** cada poema passa por **regras reversíveis do português** ([**Smart Case**](#glossario "Passa tudo para minúsculas e só marca letras maiúsculas fora do início de frase ou verso."), [**Punct-Space**](#glossario "Apaga o espaço automático após vírgulas e pontos finais e o restaura na leitura."), [**Regra QU**](#glossario "Apaga o 'u' previsível depois de 'q'/'Q', usando escape seguro para exceções como 'Qatar'.")), troca acentos de 2 bytes por 1 byte ([**TABLE_1B**](#glossario "Mapeia os 255 símbolos mais comuns da poesia, incluindo acentos e travessões, para apenas 1 byte cada.")), compacta repetições com [**BPE**](#glossario "Substitui sílabas, pedaços e palavras frequentes da língua por códigos curtos da Biblioteca.") + [**LZSS**](#glossario "Referencia repetições e refrões dentro do próprio poema usando distância e tamanho.") + [**Huffman Canônico**](#glossario "Usa códigos de poucos bits para os símbolos mais comuns, com cabeçalho de apenas 3 bits por poema.") e vira texto seguro em [**Base45**](#glossario "Codificação oficial de 45 caracteres do Modo Alfanumérico do QR Code, evitando falhas ao ler dados binários.").

```diff
@@ Comparação real nos 7.588 poemas do banco (7,23 MB -> 2,90 MB) @@
- Antes (UTF-8 puro): acentos gastam 2 bytes + repetições soltas + sem dicionário compartilhado
+ Depois (Poema²)  : redução de ~58% | 98,7% dos poemas cabem em 1 único QR Code!
```

> [!TIP]
> Todo o processo é **100% [**lossless**](#glossario "Sem perda nenhuma: o poema reconstruído no celular é garantidamente idêntico, letra por letra, ao texto original.")** — o script gerador testa a ida e a volta de **todos os 7.588 poemas** antes de criar o PDF.

---

## 2. Como funciona na prática

```mermaid
%%{init: {'theme': 'base', 'themeVariables': { 'background': '#000000', 'primaryColor': '#0c0c12', 'primaryTextColor': '#f3f4f8', 'primaryBorderColor': '#22d3ee', 'lineColor': '#22d3ee', 'fontFamily': 'system-ui' }}}%%
flowchart LR
    A["poemas_selecionados.db<br/>7.588 poemas"] --> B["construir_poema2.py<br/>Regras PT-BR + BPE + LZSS + Huffman"]
    B --> C["Poema2_Livro.pdf<br/>Págs 1-2: Biblioteca (12 QRs)<br/>Págs 3+: Grade 6x8 (48 QRs/pág)"]
    B --> D["pwa/lib_default.js<br/>Espelho das 2 páginas"]
    C -. "Câmera / Foto<br/>ZXing-WASM + Nitidez" .-> E["App PWA no Celular<br/>100% Offline"]
    D --> E

    style A fill:#000000,stroke:#22d3ee,stroke-width:2px,color:#f3f4f8
    style B fill:#000000,stroke:#c084fc,stroke-width:2px,color:#f3f4f8
    style C fill:#000000,stroke:#34d399,stroke-width:2px,color:#f3f4f8
    style D fill:#000000,stroke:#fbbf24,stroke-width:2px,color:#f3f4f8
    style E fill:#000000,stroke:#22d3ee,stroke-width:2px,color:#22d3ee
```

### Passo a passo de uso

1. **No PC (gerar o livro e sincronizar o app):**
   ```bash
   pip install segno reportlab
   python construir_poema2.py
   ```
2. **No Celular (ler offline):**
   * Abra [**https://jhonai13.github.io/Poema-/pwa/**](https://jhonai13.github.io/Poema-/pwa/) no navegador e instale na tela inicial ([**PWA**](#glossario "Aplicativo Web Progressivo: instala na tela inicial e funciona sem internet graças ao Service Worker.")).
   * Toque em **Abrir Câmera** (ou **Tirar Foto / Imagem**) e enquadre 1 QR Code na mira azul. Use o controle de **Zoom** se a câmera perder o foco de perto.
3. **Testando a Biblioteca do Zero:**
   * No app, toque em **`Apagar Biblioteca`** e escaneie os **12 QR Codes** das páginas 1 e 2 do `Poema2_Livro.pdf`. O leitor [**ZXing-WASM**](#glossario "Motor C++ zxing-cpp compilado para WebAssembly que lê QR Codes densos ou com reflexo de tela offline.") remonta toda a biblioteca offline no aparelho.

<a id="glossario"></a>

<details>
<summary><strong>Glossário completo (clique para abrir no celular)</strong></summary>

* **Corpus:** coleção organizada dos poemas em português reunidos no banco SQLite.
* **Biblioteca Compartilhada:** pacote de ~9 KB impresso em 12 QRs nas 2 primeiras páginas com a tabela de caracteres, blocos frequentes e tabela Huffman.
* **Smart Case / Punct-Space / Regra QU:** regras 100% reversíveis que removem redundâncias previsíveis da língua portuguesa antes da compressão.
* **TABLE_1B:** mapeamento dos 255 símbolos mais frequentes (incluindo acentos e travessões) para 1 byte cada.
* **BPE + LZSS + Huffman Canônico:** substitui sílabas/palavras repetidas da língua (`BPE`), repetições internas do poema (`LZSS`) e usa códigos de bits mínimos (`Huffman`) com apenas 3 bits de cabeçalho.
* **Base45:** codificação de 45 caracteres alfanuméricos do QR Code.
* **deflate-raw:** compressão padrão suportada nativamente pelo navegador via `DecompressionStream`.
* **Lossless:** compressão sem perdas (reconstrução exata caractere por caractere).
* **PWA & ZXing-WASM:** aplicativo web offline com leitor industrial `zxing-cpp` em WebAssembly salvo em cache local.

</details>

---
---

## 3. Documentação Técnica para Devs e IAs (Manutenção Futura)

> [!IMPORTANT]
> Esta seção descreve **cada arquivo e pasta do projeto**, o **contrato binário** entre Python e JavaScript e os pontos críticos para qualquer pessoa ou IA evoluir o sistema sem quebrar a leitura dos QR Codes.

### Mapa Completo dos Arquivos do Repositório

#### Raiz (`Poema²/`)
| Arquivo / Pasta | Papel no Projeto | Notas de Manutenção |
| :--- | :--- | :--- |
| **`construir_poema2.py`** | **Script mestre único (build completo).** Gera os arquivos de `pwa/`, baixa os leitores offline (`zxing_reader.*`, `jsQR.js`), lê `poemas_selecionados.db`, constrói a biblioteca, audita 100% dos poemas em ida/volta, escreve `pwa/lib_default.js` e renderiza `Poema2_Livro.pdf`. | **Fonte única da verdade.** Os arquivos de `pwa/` ficam embutidos em strings dentro dele — se editar algo direto em `pwa/`, atualize também `construir_poema2.py`. |
| **`Poema2_Livro.pdf`** | **Livro vetorial A4 pronto para impressão.** Págs. 1–2: Biblioteca (`2×3`, 12 QRs `V~20-L`); Págs. 3+: Poemas (`6×8` = 48/pág até `V11-L`; `2×2` para `V12–V40`; divisão automática em `M...` se passar de `2.700 B`). | Gerado localmente (mantido no `.gitignore`). |
| **`poemas_selecionados.db`** | **Banco SQLite relacional curado** (tabelas `poemas` e `autores` com 86 autores filtrados). | Entrada principal de `construir_poema2.py` (no `.gitignore`). |
| **`README.md`** | Documentação visual (topo) e guia técnico para humanos/IAs (base). | Versionado no Git. |
| **`.gitignore`** | Ignora `.venv/`, `*.db`, `*.pdf`, `corpora_*`, `*.log`, `__pycache__/`. | **Não** ignore `pwa/` nem `.wasm`, pois o GitHub Pages publica essa pasta. |
| **`.gitattributes`** | Regras de normalização de texto/binários do Git. | Versionado no Git. |
| **`.vscode/settings.json`** | Preferências locais do editor (ex.: caminho do interpretador `.venv`). | Local. |
| **`.venv/`** | Ambiente virtual Python (`segno`, `reportlab`, `zstandard`, etc.). | Local (ignorado no Git). |
| **`state/`** | Pasta auxiliar de estado/checkpoints de scripts de coleta e testes. | Local. |

#### Pasta `pwa/` *(Publicada no GitHub Pages: `main` $\to$ `/pwa`)*
| Arquivo | Função |
| :--- | :--- |
| **`index.html`** | Interface AMOLED (`#000000`) com gerenciador da Biblioteca (`Apagar`/`Restaurar`, slots `1/12..12/12`), mira da câmera, zoom, lanterna, upload de foto e leitor. |
| **`app.js`** | Motor cliente completo: Base45, `DecompressionStream('deflate-raw')`, Trie Huffman (`BigInt`), LZSS, `TABLE_1B`, reversão `QU`/`PUNCT`/`CASE`, filtro de nitidez (`enhanceImageData`), multi-recorte (`60%`/`44%`) e cascata `ZXing-WASM` $\to$ `BarcodeDetector` $\to$ `jsQR`. |
| **`lib_default.js`** | Exporta `window.DEFAULT_LIBRARY_CHUNKS` com as mesmas 12 strings `L1/12:...` das 2 primeiras páginas do PDF. |
| **`zxing_reader.js`** & **`zxing_reader.wasm`** | Binário WebAssembly e wrapper IIFE do `zxing-wasm` (`v3.1.8`) para decodificação offline. |
| **`jsQR.js`** | Decodificador `jsQR` (`v1.4.0`) salvo localmente como fallback offline. |
| **`manifest.json`** & **`icon.svg`** | Manifesto instalável (`display: standalone`) e ícone vetorial `P²`. |
| **`sw.js`** | Service Worker offline (`CACHE = "poema2-v6"`). **Regra:** sempre incremente a versão do `CACHE` ao alterar arquivos de `pwa/`. |

#### Dados Brutos e Histórico de Experimentos (`corpora_*` e `testes/`)
> [!WARNING]
> **Cuidado com caminhos relativos em `testes/`:** os scripts abaixo originalmente ficavam na raiz e foram movidos para `testes/`. Caso precise rodá-los novamente, ajuste os caminhos (`../`) ou execute a partir da pasta correta.

* **`corpora_brutos/`** (`stichotheque-pt/`, `stichotheque-pt.zip`): downloads originais brutos.
* **`corpora_prontos_txt/`** (`pt_pessoana_obras.txt`, `pt_poems_in_portuguese.txt`, `pt_stichotheque.txt`): textos limpos separados por `<<<FIM_POEMA>>>`.
* **`testes/baixar_corpora.py`** & **`download_corpora.log`**: coleta inicial das fontes online + log.
* **`testes/criar_banco.py`** & **`testes/poemas.db`**: gera banco SQLite geral com desduplicação por hash e índice `FTS5`.
* **`testes/filtrar_autores.py`**: extrai os 86 autores curados (agrupando heterônimos de Fernando Pessoa) para criar `poemas_selecionados.db`.
* **`testes/app.py`**: interface web Streamlit de busca inteligente (TF-IDF), busca exata (FTS5) e estatísticas em `poemas.db`.
* **`testes/testar_compressao_poemas.py`** & **`resultado_compressao.json`**: benchmark paralelo com 131 combinações (`HUFFMAN_BPE`, `ZLIB_DICT`, `ZSTD_DICT`, `BWT+MTF`).
* **`testes/resultado_refinado.json`**: refinamento do `ZSTD_DICT` (`dict=32K`, `58,68%` de redução) que revelou os 10 Cantos d'*Os Lusíadas* (`25–46 KB`).
* **`testes/analisar_viabilidade_qr.py`** & **`relatorio_autores_qr.csv`**: relatório CSV de viabilidade por autor/QR Code.

---

### Contrato Binário (Crítico: Python $\leftrightarrow$ JavaScript)

> [!CAUTION]
> Alterar qualquer regra abaixo em `construir_poema2.py` exige alteração idêntica em `PWA_APP_JS`, caso contrário os QR Codes antigos ou novos falharão na leitura.

1. **Prefixos e Base45 (Modo Alfanumérico):**
   * Biblioteca: `L{idx}/{total}:{base45}` | Poema único: `P:{base45}` | Poema longo: `M{pid}/{part}/{total}:{base45}`
   * O caractere espaço (<kbd> </kbd>, índice `36` do alfabeto Base45) é um caractere válido: **nunca** use `.trim()` ao limpar o retorno do scanner — remova apenas `\r\n\t`.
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

* **Ajustes principais no topo de `construir_poema2.py`:** `MAX_POEM_ORIG_BYTES` (`10_000`), `MAX_LIB_BYTES` (`9_500`), `NUM_LIB_QRS` (`12`), `GRID_COLS/ROWS` (`6×8`), `DENSE_QR_VERSION_THRESHOLD` (`12`) e `MAX_POEMS_BOOK` (`None`).
* **Checklist para melhorias futuras:**
  - [ ] Tratar os 42 textos `> 10 KB` (ex.: dividir os 10 Cantos d'*Os Lusíadas* por estrofe para caberem em 1 QR pequeno cada).
  - [ ] Exibir título/autor dentro do leitor PWA ou adicionar histórico/busca offline de poemas já escaneados.
  - [ ] Avaliar suporte opcional a Zstd com dicionário em `.wasm` no navegador (para subir de `~58%` para `~58,7%–60%`).