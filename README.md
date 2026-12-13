# Poema²

O projeto que montamos funciona como um **pipeline de dados em 4 etapas**, indo da coleta bruta na internet até um banco organizado e um sistema de busca/análise:

```text
Fontes online ──▶ baixar_corpora.py ──▶ criar_banco.py ──▶ filtrar_autores.py ──▶ Seu futuro programa
                    (.txt prontos)        (poemas.db)       (poemas_selecionados.db)
                                               │
                                               ▼
                                            app.py (Busca inteligente + Estatísticas)
```

---

### O que cada arquivo da sua pasta faz

1. **`baixar_corpora.py` — Coleta e Limpeza**
   * Baixa os corpora de poesia em português (GitLab, Kaggle e Hugging Face) com proteção contra quedas de conexão, retentativas automáticas e verificação de arquivos corrompidos/HTML falso.
   * Registra tudo em **`download_corpora.log`**, guarda os originais em **`corpora_brutos/`** e gera os textos padronizados em **`corpora_prontos_txt/`**, separando poema por poema com `<<<FIM_POEMA>>>`.

2. **`criar_banco.py` — Banco Geral (`poemas.db`)**
   * Lê os arquivos de poesia pura (`pt_stichotheque.txt` e `pt_poems_in_portuguese.txt`).
   * Remove poemas duplicados (via hash do texto), normaliza títulos/autores, pré-calcula quantidade de **versos, palavras e caracteres**, e cria o banco SQLite **`poemas.db`** já com índice de busca rápida (**FTS5**).

3. **`filtrar_autores.py` — Banco Curado (`poemas_selecionados.db`)**
   * Lê o `poemas.db` e extrai apenas os poemas dos **86 autores** da sua lista, tratando variações de nome, acentos e agrupando os heterônimos de *Fernando Pessoa*.
   * Cria um banco menor e relacional (**`poemas_selecionados.db`**) com tabelas separadas de **`autores`** (já com média e mediana de versos) e **`poemas`**, pronto para o próximo programa que você vai desenvolver.

4. **`app.py` — Interface Web de Pesquisa e Análise (Streamlit)**
   * Lê o `poemas.db` e entrega uma interface no navegador com:
     * **Busca Inteligente (TF-IDF):** encontra poemas por tema/assunto e permite achar *"poemas parecidos"*.
     * **Busca Exata (FTS5):** pesquisa rápida sem acento, com filtros por autor, fonte e número de versos.
     * **Análise Completa:** calcula **média, mediana, moda, desvio padrão e quartis** de poemas por autor, tamanho dos poemas, palavras mais usadas e exportação em CSV.

---

**Dica rápida sobre o Git (que aparece no seu VS Code):** como você tem um `.gitignore`, vale colocar `corpora_brutos/`, `corpora_prontos_txt/`, `*.db` e `download_corpora.log` dentro dele se for subir o projeto para o GitHub — assim você versiona só os **4 scripts** (que são leves e recriam tudo) sem subir arquivos pesados nem textos de terceiros.