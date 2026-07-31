"""
=============================================================================
Keyword Searcher - Ferramenta de Seleção de Keywords e Cobertura de Artigos
=============================================================================
Autor: Gerado com auxílio de IA
Versão: 4.0
Descrição: Lê um CSV com artigos e keywords, permite construir expressões
           booleanas complexas por blocos e gera strings para 5 bases.

Novidades v4.0:
  - Construtor de expressão por BLOCOS:
      * Cada bloco contém keywords unidas por OR internamente
      * Entre blocos o operador (AND / OR / AND NOT) é configurável
      * Resultado: (A OR B) AND (C OR D) AND NOT E
  - Clique na keyword abre menu "adicionar ao bloco X"
  - Botão "+ Novo Bloco" cria bloco vazio
  - Preview em tempo real da expressão completa
  - Geração de strings para 5 bases (IEEE, ACM, Scopus, WoS, SciELO)
  - Cobertura por OR semântico (independente dos operadores entre blocos)
  - Filtro de intervalo de anos por base
  - Fix: NoneType no CSV reader
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import csv
import os


# =============================================================================
# MÓDULO 1: Leitura de CSV
# =============================================================================

class CSVReader:
    """Responsável por ler e validar o arquivo CSV de entrada."""

    REQUIRED_COLUMNS = {"artigo", "keywords"}

    def read(self, filepath: str) -> list[dict]:
        """
        Lê o CSV e retorna lista de dicts com:
            'artigo'   : str  — título original
            'keywords' : list[str] — keywords do CSV
            'abstract' : str  — abstract completo (vazio se coluna ausente)
            'title_tokens' : set[str] — palavras do título em lowercase
            'abstract_tokens' : set[str] — palavras do abstract em lowercase

        Fix v4.0: ignora chaves None geradas por vírgulas extras nas linhas.
        v5.0: suporte à coluna 'abstract'; tokenização de título e abstract
              para busca de cobertura por campo.
        """
        if not os.path.isfile(filepath):
            raise FileNotFoundError(f"Arquivo não encontrado: {filepath}")

        records = []
        with open(filepath, newline="", encoding="utf-8-sig") as csvfile:
            reader = csv.DictReader(csvfile)

            fieldnames = {f.strip().lower() for f in (reader.fieldnames or []) if f}
            missing = self.REQUIRED_COLUMNS - fieldnames
            if missing:
                raise ValueError(
                    f"Colunas obrigatórias ausentes: {missing}\n"
                    f"Colunas encontradas: {fieldnames}"
                )
            has_abstract = "abstract" in fieldnames

            for row in reader:
                # Ignora chaves None (linhas com vírgulas extras)
                normalized = {
                    k.strip().lower(): v
                    for k, v in row.items()
                    if k is not None
                }
                artigo = normalized.get("artigo", "").strip()
                keywords_raw = normalized.get("keywords", "")
                abstract = normalized.get("abstract", "").strip() if has_abstract else ""

                keywords = [
                    kw.strip().lower()
                    for kw in keywords_raw.split(",")
                    if kw.strip()
                ]

                if artigo:
                    records.append({
                        "artigo":           artigo,
                        "keywords":         keywords,
                        "abstract":         abstract,
                        # Tokens para busca de cobertura (v5.0)
                        "title_tokens":    self._tokenize(artigo),
                        "abstract_tokens": self._tokenize(abstract),
                    })

        return records

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        """
        Converte texto em conjunto de tokens normalizados.
        Remove pontuação, colapsa espaços e gera n-gramas de 1 a 4 palavras
        para detectar frases compostas como 'virtual reality' ou '3d model'.

        IMPORTANTE: o mesmo processo de normalização é aplicado tanto ao texto
        quanto às keywords na hora da comparação (_kw_variants), garantindo
        que 'Cultural Heritage (CH)' bata com 'cultural heritage' no título.
        """
        import re
        text = text.lower()
        text = re.sub(r"[^\w\s]", " ", text)   # remove pontuação
        text = re.sub(r"\s+", " ", text).strip()  # colapsa espaços múltiplos
        words = text.split()

        tokens: set[str] = set(words)
        # Adiciona n-gramas (2 a 4 palavras) para detectar keywords compostas
        for n in range(2, 5):
            for i in range(len(words) - n + 1):
                tokens.add(" ".join(words[i:i + n]))
        return tokens


# =============================================================================
# MÓDULO 2: Processamento de Keywords
# =============================================================================

class KeywordProcessor:
    """Extrai keywords únicas e ordenadas dos registros."""

    def extract_unique_keywords(self, records: list[dict]) -> list[str]:
        seen = set()
        for record in records:
            for kw in record.get("keywords", []):
                seen.add(kw)
        return sorted(seen)


# =============================================================================
# MÓDULO 3: Modelo de Bloco e Expressão
# =============================================================================

class Block:
    """
    Representa um bloco da expressão booleana.

    Cada bloco contém:
        - keywords: lista de strings (unidas por OR dentro do bloco)
        - inter_op: operador que une ESTE bloco ao bloco ANTERIOR
                    ("AND" | "OR" | "AND NOT")
                    O primeiro bloco ignora inter_op.

    Exemplo com 3 blocos:
        Bloco 1: ["virtual reality", "VR"]          inter_op=None
        Bloco 2: ["photogrammetry", "3D model"]     inter_op="AND"
        Bloco 3: ["deep learning"]                  inter_op="AND NOT"
        → (\"virtual reality\" OR \"VR\") AND (\"photogrammetry\" OR \"3D model\") AND NOT \"deep learning\"
    """

    def __init__(self, name: str, inter_op: str = "AND"):
        self.name = name                    # ex: "Bloco 1"
        self.inter_op = inter_op            # AND | OR | AND NOT
        self.keywords: list[str] = []       # keywords dentro do bloco

    def add_keyword(self, kw: str):
        if kw not in self.keywords:
            self.keywords.append(kw)

    def remove_keyword(self, kw: str):
        if kw in self.keywords:
            self.keywords.remove(kw)

    def is_empty(self) -> bool:
        return len(self.keywords) == 0

    def all_keywords_set(self) -> set[str]:
        return set(self.keywords)


class ExpressionModel:
    """
    Gerencia a lista ordenada de blocos e gera a expressão final.
    É a fonte de verdade para o estado da expressão.
    """

    def __init__(self):
        self.blocks: list[Block] = []

    def add_block(self, name: str | None = None, inter_op: str = "AND") -> Block:
        """Cria e adiciona um novo bloco. Retorna o bloco criado."""
        idx = len(self.blocks) + 1
        label = name or f"Bloco {idx}"
        block = Block(label, inter_op=inter_op)
        self.blocks.append(block)
        return block

    def remove_block(self, block: Block):
        if block in self.blocks:
            self.blocks.remove(block)

    def clear(self):
        self.blocks.clear()

    def all_included_keywords(self) -> set[str]:
        """
        Todas as keywords presentes em blocos com inter_op != 'AND NOT'.
        Usado para cobertura semântica (OR simples).
        """
        result = set()
        for i, block in enumerate(self.blocks):
            if i == 0 or block.inter_op != "AND NOT":
                result.update(block.keywords)
        return result

    def all_keywords_anywhere(self) -> set[str]:
        """Todas as keywords em todos os blocos, independente do operador."""
        result = set()
        for block in self.blocks:
            result.update(block.keywords)
        return result

    def to_preview(self) -> str:
        """
        Gera string de preview legível da expressão completa.
        Exemplo: ("virtual reality" OR "VR") AND ("photogrammetry") AND NOT "deep learning"
        """
        if not self.blocks:
            return "(vazio — adicione keywords a um bloco)"

        parts = []
        for i, block in enumerate(self.blocks):
            if block.is_empty():
                block_str = f"[{block.name}: vazio]"
            elif len(block.keywords) == 1:
                block_str = f'"{block.keywords[0]}"'
            else:
                inner = " OR ".join(f'"{kw}"' for kw in block.keywords)
                block_str = f"({inner})"

            if i == 0:
                parts.append(block_str)
            else:
                parts.append(f"{block.inter_op} {block_str}")

        return " ".join(parts)


# =============================================================================
# MÓDULO 4: Cobertura de Artigos
# =============================================================================

class CoverageEngine:
    """
    Calcula cobertura avaliando a expressão booleana completa por blocos.

    Lógica:
      - Dentro de cada bloco as keywords são unidas por OR
        (o artigo precisa conter AO MENOS UMA keyword do bloco)
      - Entre blocos o operador (AND / OR / AND NOT) é respeitado:
          AND     → o artigo precisa satisfazer AMBOS os blocos
          OR      → o artigo precisa satisfazer UM OU OUTRO bloco
          AND NOT → o artigo NÃO pode satisfazer o bloco seguinte

    A verificação de presença de keyword é feita nos 3 campos:
        título, keywords do CSV, abstract.
    """

    FIELD_LABELS = {
        "keyword":  "via keyword",
        "title":    "via título",
        "abstract": "via abstract",
    }

    def compute_coverage(
        self,
        records: list[dict],
        blocks: list,           # list[Block]
    ) -> dict:
        """
        Avalia cada artigo contra a expressão de blocos completa.

        Retorna dict com:
            'covered'  : list[dict] — {artigo, match_fields: list[str]}
            'uncovered': list[str]
            'total'    : int
        """
        covered   = []
        uncovered = []

        # Filtra blocos não-vazios para avaliação
        active_blocks = [b for b in blocks if not b.is_empty()]

        for record in records:
            if not active_blocks:
                uncovered.append(record["artigo"])
                continue

            is_covered, match_fields = self._evaluate_record(record, active_blocks)

            if is_covered:
                covered.append({
                    "artigo":       record["artigo"],
                    "match_fields": match_fields,
                })
            else:
                uncovered.append(record["artigo"])

        return {
            "covered":   covered,
            "uncovered": uncovered,
            "total":     len(records),
        }

    def _evaluate_record(
        self,
        record: dict,
        active_blocks: list,
    ) -> tuple[bool, list[str]]:
        """
        Avalia se um artigo satisfaz a expressão de blocos, respeitando
        AND / OR / AND NOT entre blocos.

        Retorna (is_covered: bool, match_fields: list[str]).
        """
        all_match_fields: set[str] = set()

        # Avalia o primeiro bloco (sem operador precedente)
        first_ok, first_fields = self._block_matches(record, active_blocks[0])
        result = first_ok
        all_match_fields.update(first_fields)

        # Avalia os blocos seguintes combinando com o resultado acumulado
        for block in active_blocks[1:]:
            block_ok, block_fields = self._block_matches(record, block)

            if block.inter_op == "AND":
                # Ambos devem ser verdadeiros
                result = result and block_ok
                if block_ok:
                    all_match_fields.update(block_fields)

            elif block.inter_op == "OR":
                # Pelo menos um deve ser verdadeiro
                if block_ok:
                    all_match_fields.update(block_fields)
                result = result or block_ok

            elif block.inter_op == "AND NOT":
                # O bloco NOT não pode estar presente
                result = result and not block_ok
                # Campos matched pelo NOT não são reportados como cobertura

        # Monta rótulos na ordem canônica
        match_fields_list = []
        for field in ("keyword", "title", "abstract"):
            if field in all_match_fields:
                match_fields_list.append(self.FIELD_LABELS[field])

        return result, match_fields_list

    def _block_matches(self, record: dict, block) -> tuple[bool, set[str]]:
        """
        Verifica se o artigo contém AO MENOS UMA keyword do bloco
        em qualquer dos 3 campos (keyword, título, abstract).

        Retorna (matched: bool, campos_onde_houve_match: set[str]).
        """
        matched_fields: set[str] = set()

        kw_set     = set(record.get("keywords", []))
        title_toks = record.get("title_tokens", set())
        abs_toks   = record.get("abstract_tokens", set())

        for kw in block.keywords:
            variants = self._kw_variants(kw)

            if any(v in kw_set for v in variants) or kw.strip().lower() in kw_set:
                matched_fields.add("keyword")

            if any(v in title_toks for v in variants):
                matched_fields.add("title")

            if any(v in abs_toks for v in variants):
                matched_fields.add("abstract")

            # Se encontrou nos 3 campos, pode parar
            if len(matched_fields) == 3:
                break

        return bool(matched_fields), matched_fields

    @staticmethod
    def _kw_variants(kw: str) -> set[str]:
        """
        Gera variantes normalizadas de uma keyword para matching robusto.
        Trata keywords com siglas entre parênteses, ex: 'cultural heritage (CH)'.
        """
        import re

        def _norm(t: str) -> str:
            t = t.lower()
            t = re.sub(r"[^\w\s]", " ", t)
            t = re.sub(r"\s+", " ", t).strip()
            return t

        variants: set[str] = set()
        full = _norm(kw)
        if full:
            variants.add(full)

        if "(" in kw:
            before = _norm(kw.split("(")[0])
            if before:
                variants.add(before)
            for inside in re.findall(r"\(([^)]+)\)", kw):
                s = _norm(inside)
                if s:
                    variants.add(s)

        return variants


# =============================================================================
# MÓDULO 5: Geração de Strings por Base
# =============================================================================

class SearchStringBuilder:
    """
    Gera strings de busca para cada base científica a partir de uma
    ExpressionModel (lista de blocos).

    Cada método recebe:
        model: ExpressionModel
        year_start, year_end: filtro de ano opcional
    """

    # ── Utilitários internos ──────────────────────────────────────────────────

    def _block_to_str_generic(self, block: Block, field_wrap) -> str:
        """
        Converte um bloco em string usando field_wrap(keyword) para formatar
        cada keyword com os campos desejados da base.
        """
        if block.is_empty():
            return ""
        terms = [field_wrap(kw) for kw in block.keywords]
        if len(terms) == 1:
            return terms[0]
        return "(" + " OR ".join(terms) + ")"

    def _build_from_blocks(
        self,
        model: ExpressionModel,
        field_wrap,          # callable: kw -> str formatado para a base
        not_prefix: str,     # ex: "AND NOT" para a maioria das bases
    ) -> str:
        """
        Monta a expressão completa a partir dos blocos.
        Blocos com AND NOT usam not_prefix antes do bloco.
        """
        parts = []
        for i, block in enumerate(model.blocks):
            if block.is_empty():
                continue
            block_str = self._block_to_str_generic(block, field_wrap)
            if i == 0:
                parts.append(block_str)
            elif block.inter_op == "AND NOT":
                parts.append(f"{not_prefix} {block_str}")
            else:
                parts.append(f"{block.inter_op} {block_str}")
        return " ".join(parts)

    # ── IEEE Xplore ───────────────────────────────────────────────────────────

    def build_ieee(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> str:
        """
        IEEE Xplore Advanced Search.
        Campos: "Document Title", "Abstract", "Author Keywords"
        Ref: https://ieeexplore.ieee.org/search/advanced
        """
        def wrap(kw: str) -> str:
            return (
                f'("Document Title":"{kw}" OR '
                f'"Abstract":"{kw}" OR '
                f'"Author Keywords":"{kw}")'
            )

        result = self._build_from_blocks(model, wrap, not_prefix="AND NOT")

        if year_start is not None and year_end is not None:
            result += f' AND (Publication_Year >= {year_start} AND Publication_Year <= {year_end})'
        elif year_start is not None:
            result += f' AND Publication_Year >= {year_start}'
        elif year_end is not None:
            result += f' AND Publication_Year <= {year_end}'

        return result

    # ── ACM Digital Library ───────────────────────────────────────────────────

    def build_acm(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> str:
        """
        ACM Digital Library Advanced Search.
        Campos: acmdlTitle, recordAbstract, keywords.author.keyword
        Ref: https://dl.acm.org/search/advanced
        """
        def wrap(kw: str) -> str:
            return (
                f'(Title:"{kw}" OR '
                f'Abstract:"{kw}" OR '
                f'Keyword:"{kw}")'
            )

        result = self._build_from_blocks(model, wrap, not_prefix="AND NOT")

        if year_start is not None and year_end is not None:
            result += f' AND publicationDate:[{year_start}-01-01 TO {year_end}-12-31]'
        elif year_start is not None:
            result += f' AND publicationDate:[{year_start}-01-01 TO *]'
        elif year_end is not None:
            result += f' AND publicationDate:[* TO {year_end}-12-31]'

        return result

    # ── Scopus ────────────────────────────────────────────────────────────────

    def build_scopus(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> str:
        """
        Scopus Advanced Search.
        Campo: TITLE-ABS-KEY
        Ano: PUBYEAR AFT / PUBYEAR BEF (exclusivos — ajuste ±1)
        Ref: https://www.scopus.com/search/form.uri#advanced
        """
        def wrap(kw: str) -> str:
            return f'TITLE-ABS-KEY("{kw}")'

        parts = []
        for i, block in enumerate(model.blocks):
            if block.is_empty():
                continue
            if len(block.keywords) == 1:
                block_str = wrap(block.keywords[0])
            else:
                inner = " OR ".join(wrap(kw) for kw in block.keywords)
                block_str = f"({inner})"

            if i == 0:
                parts.append(block_str)
            elif block.inter_op == "AND NOT":
                parts.append(f"AND NOT {block_str}")
            else:
                parts.append(f"{block.inter_op} {block_str}")

        result = " ".join(parts)

        if year_start is not None and year_end is not None:
            result += f' AND PUBYEAR AFT {year_start - 1} AND PUBYEAR BEF {year_end + 1}'
        elif year_start is not None:
            result += f' AND PUBYEAR AFT {year_start - 1}'
        elif year_end is not None:
            result += f' AND PUBYEAR BEF {year_end + 1}'

        return result

    # ── Web of Science ────────────────────────────────────────────────────────

    def build_wos(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> str:
        """
        Web of Science Advanced Search.
        Campos: TI (Title), AB (Abstract), AK (Author Keywords)
        Ano: PY=(AAAA-AAAA)
        Ref: https://www.webofscience.com/wos/woscc/advanced-search
        """
        def wrap(kw: str) -> str:
            return f'(TI="{kw}" OR AB="{kw}" OR AK="{kw}")'

        result = self._build_from_blocks(model, wrap, not_prefix="NOT")

        if year_start is not None and year_end is not None:
            result += f' AND PY=({year_start}-{year_end})'
        elif year_start is not None:
            result += f' AND PY=({year_start}-9999)'
        elif year_end is not None:
            result += f' AND PY=(1900-{year_end})'

        return result

    # ── SciELO ────────────────────────────────────────────────────────────────

    def build_scielo(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> str:
        """
        SciELO Search (Solr syntax).
        Campos: ti (title), ab (abstract), kw (keywords) — minúsculas
        Ano: year_cluster:[AAAA TO AAAA]
        Ref: https://search.scielo.org/
        """
        def wrap(kw: str) -> str:
            return f'(ti:"{kw}" OR ab:"{kw}" OR kw:"{kw}")'

        parts = []
        for i, block in enumerate(model.blocks):
            if block.is_empty():
                continue
            if len(block.keywords) == 1:
                block_str = wrap(block.keywords[0])
            else:
                inner = " or ".join(wrap(kw) for kw in block.keywords)
                block_str = f"({inner})"

            if i == 0:
                parts.append(block_str)
            elif block.inter_op == "AND NOT":
                parts.append(f"and not {block_str}")
            else:
                parts.append(f"{block.inter_op.lower()} {block_str}")

        result = " ".join(parts)

        if year_start is not None and year_end is not None:
            result += f' AND year_cluster:[{year_start} TO {year_end}]'
        elif year_start is not None:
            result += f' AND year_cluster:[{year_start} TO *]'
        elif year_end is not None:
            result += f' AND year_cluster:[* TO {year_end}]'

        return result

    # ── Gerador completo ──────────────────────────────────────────────────────

    def build_all(
        self,
        model: ExpressionModel,
        year_start: int | None = None,
        year_end: int | None = None,
    ) -> dict[str, str]:
        """Gera strings para todas as 5 bases de uma vez."""
        kw = dict(model=model, year_start=year_start, year_end=year_end)
        return {
            "IEEE":           self.build_ieee(**kw),
            "ACM":            self.build_acm(**kw),
            "Scopus":         self.build_scopus(**kw),
            "Web of Science": self.build_wos(**kw),
            "SciELO":         self.build_scielo(**kw),
        }


# =============================================================================
# MÓDULO 6: Interface Gráfica
# =============================================================================

class App(tk.Tk):
    """
    Janela principal. Layout em 3 colunas:
        [Keywords disponíveis] | [Construtor de blocos] | [Resultados]
    """

    # Paleta de cores para distinguir blocos visualmente
    BLOCK_COLORS = [
        "#d6eaf8", "#d5f5e3", "#fef9e7", "#f9ebea",
        "#e8daef", "#d1f2eb", "#fdebd0", "#eaecee",
    ]
    INTER_OPS = ["AND", "OR", "AND NOT"]

    def __init__(self):
        super().__init__()
        self.title("Keyword Searcher — Construtor de Expressão")
        self.geometry("1350x800")
        self.minsize(1100, 660)
        self.configure(bg="#f0f2f5")

        # Módulos de negócio
        self._csv_reader    = CSVReader()
        self._kw_processor  = KeywordProcessor()
        self._coverage_engine = CoverageEngine()
        self._search_builder  = SearchStringBuilder()

        # Modelo de dados
        self._records: list[dict] = []
        self._all_keywords: list[str] = []
        self._expression = ExpressionModel()

        # Mapeamento keyword → bloco (para saber onde está cada keyword)
        self._kw_to_block: dict[str, Block] = {}

        # Filtro de anos
        self._year_start_var = tk.IntVar(value=2019)
        self._year_end_var   = tk.IntVar(value=2026)
        self._use_year_var   = tk.BooleanVar(value=True)

        self._build_ui()

    # =========================================================================
    # Construção da Interface
    # =========================================================================

    def _build_ui(self):
        """Monta a janela: barra superior, corpo 3 colunas, barra de status."""

        # ── Barra superior ────────────────────────────────────────────────────
        top = tk.Frame(self, bg="#2c3e50", pady=8)
        top.pack(fill="x")
        tk.Label(
            top, text="🔍  Keyword Searcher",
            font=("Segoe UI", 16, "bold"), bg="#2c3e50", fg="white"
        ).pack(side="left", padx=16)
        ttk.Button(top, text="📂  Carregar CSV", command=self._load_csv
                   ).pack(side="right", padx=8)
        ttk.Button(top, text="🔄  Resetar Tudo", command=self._reset
                   ).pack(side="right", padx=4)

        # ── Corpo principal ───────────────────────────────────────────────────
        body = tk.Frame(self, bg="#f0f2f5")
        body.pack(fill="both", expand=True, padx=10, pady=8)
        body.columnconfigure(0, weight=2, minsize=220)
        body.columnconfigure(1, weight=4, minsize=380)
        body.columnconfigure(2, weight=3, minsize=320)
        body.rowconfigure(0, weight=1)

        self._build_panel_keywords(body)
        self._build_panel_builder(body)
        self._build_panel_results(body)

        # ── Barra de status ───────────────────────────────────────────────────
        status_bar = tk.Frame(self, bg="#dfe6e9", pady=3)
        status_bar.pack(fill="x", side="bottom")
        self._status_var = tk.StringVar(value="Aguardando carregamento de CSV...")
        tk.Label(
            status_bar, textvariable=self._status_var,
            font=("Segoe UI", 9), bg="#dfe6e9", fg="#636e72"
        ).pack(side="left", padx=10)

    # ── Painel esquerdo: keywords disponíveis ─────────────────────────────────

    def _build_panel_keywords(self, parent):
        frame = tk.LabelFrame(
            parent, text=" Keywords Disponíveis ",
            font=("Segoe UI", 10, "bold"), bg="#f0f2f5", fg="#2c3e50",
            padx=6, pady=6
        )
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        # Filtro
        ff = tk.Frame(frame, bg="#f0f2f5")
        ff.pack(fill="x", pady=(0, 4))
        tk.Label(ff, text="Filtrar:", font=("Segoe UI", 9), bg="#f0f2f5"
                 ).pack(side="left")
        self._filter_var = tk.StringVar()
        self._filter_var.trace_add("write", lambda *_: self._refresh_kw_list())
        ttk.Entry(ff, textvariable=self._filter_var, width=18
                  ).pack(side="left", padx=4)

        # Canvas com scroll para os botões de keyword
        cf = tk.Frame(frame, bg="#f0f2f5")
        cf.pack(fill="both", expand=True)
        self._kw_canvas = tk.Canvas(cf, bg="#f0f2f5", highlightthickness=0)
        sb = ttk.Scrollbar(cf, orient="vertical", command=self._kw_canvas.yview)
        self._kw_canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._kw_canvas.pack(side="left", fill="both", expand=True)

        self._kw_inner = tk.Frame(self._kw_canvas, bg="#f0f2f5")
        self._kw_win = self._kw_canvas.create_window(
            (0, 0), window=self._kw_inner, anchor="nw"
        )
        self._kw_inner.bind("<Configure>", lambda e: self._kw_canvas.configure(
            scrollregion=self._kw_canvas.bbox("all")))
        self._kw_canvas.bind("<Configure>", lambda e: self._kw_canvas.itemconfig(
            self._kw_win, width=e.width))
        self._kw_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Dica de uso
        tk.Label(
            frame,
            text="Clique numa keyword\npara adicioná-la a um bloco",
            font=("Segoe UI", 8), bg="#f0f2f5", fg="#95a5a6",
            justify="center"
        ).pack(pady=(6, 0))

    # ── Painel central: construtor de blocos ──────────────────────────────────

    def _build_panel_builder(self, parent):
        outer = tk.LabelFrame(
            parent, text=" Construtor de Expressão ",
            font=("Segoe UI", 10, "bold"), bg="#f0f2f5", fg="#2c3e50",
            padx=6, pady=6
        )
        outer.grid(row=0, column=1, sticky="nsew", padx=3)

        # Botão novo bloco
        top_bar = tk.Frame(outer, bg="#f0f2f5")
        top_bar.pack(fill="x", pady=(0, 6))
        ttk.Button(
            top_bar, text="➕  Novo Bloco", command=self._add_block
        ).pack(side="left")
        tk.Label(
            top_bar, text="Arraste keywords para os blocos clicando nelas",
            font=("Segoe UI", 8), bg="#f0f2f5", fg="#95a5a6"
        ).pack(side="left", padx=10)

        # Preview da expressão
        prev_frame = tk.Frame(outer, bg="#eaf2ff", relief="flat", bd=1)
        prev_frame.pack(fill="x", pady=(0, 8))
        tk.Label(
            prev_frame, text="Preview:",
            font=("Segoe UI", 8, "bold"), bg="#eaf2ff", fg="#2471a3"
        ).pack(anchor="w", padx=6, pady=(4, 0))
        self._txt_preview = tk.Text(
            prev_frame,
            font=("Courier New", 9), bg="#eaf2ff", fg="#1a5276",
            relief="flat", bd=0, wrap="word", state="disabled", height=3
        )
        self._txt_preview.pack(fill="x", padx=6, pady=(0, 4))

        # Canvas scrollável para os blocos
        bc = tk.Frame(outer, bg="#f0f2f5")
        bc.pack(fill="both", expand=True)
        self._blocks_canvas = tk.Canvas(bc, bg="#f0f2f5", highlightthickness=0)
        bsb = ttk.Scrollbar(bc, orient="vertical", command=self._blocks_canvas.yview)
        self._blocks_canvas.configure(yscrollcommand=bsb.set)
        bsb.pack(side="right", fill="y")
        self._blocks_canvas.pack(side="left", fill="both", expand=True)

        self._blocks_inner = tk.Frame(self._blocks_canvas, bg="#f0f2f5")
        self._blocks_win = self._blocks_canvas.create_window(
            (0, 0), window=self._blocks_inner, anchor="nw"
        )
        self._blocks_inner.bind("<Configure>", lambda e: self._blocks_canvas.configure(
            scrollregion=self._blocks_canvas.bbox("all")))
        self._blocks_canvas.bind("<Configure>", lambda e: self._blocks_canvas.itemconfig(
            self._blocks_win, width=e.width))

        # Referência para os frames visuais dos blocos: block → frame widget
        self._block_frames: dict[Block, tk.Frame] = {}

    # ── Painel direito: cobertura + resultados ────────────────────────────────

    def _build_panel_results(self, parent):
        frame = tk.LabelFrame(
            parent, text=" Cobertura e Strings de Busca ",
            font=("Segoe UI", 10, "bold"), bg="#f0f2f5", fg="#2c3e50",
            padx=6, pady=6
        )
        frame.grid(row=0, column=2, sticky="nsew", padx=(6, 0))

        # ── Contadores ────────────────────────────────────────────────────────
        counters = tk.Frame(frame, bg="#e8f4fd")
        counters.pack(fill="x", pady=(0, 6))
        self._lbl_total     = self._make_counter(counters, "Total", "0", "#2c3e50")
        self._lbl_covered   = self._make_counter(counters, "Cobertos", "0", "#27ae60")
        self._lbl_uncovered = self._make_counter(counters, "Não Cobertos", "0", "#e74c3c")

        # ── Listas de artigos ─────────────────────────────────────────────────
        tk.Label(frame, text="✅  Artigos Cobertos:",
                 font=("Segoe UI", 9, "bold"), bg="#f0f2f5", fg="#27ae60"
                 ).pack(anchor="w")
        tk.Label(
            frame,
            text="(indica em qual campo a keyword foi encontrada)",
            font=("Segoe UI", 7), bg="#f0f2f5", fg="#95a5a6"
        ).pack(anchor="w")
        self._lst_covered = self._make_listbox(frame, "#eafaf1", height=4)

        tk.Label(frame, text="❌  Artigos Não Cobertos:",
                 font=("Segoe UI", 9, "bold"), bg="#f0f2f5", fg="#e74c3c"
                 ).pack(anchor="w", pady=(4, 0))
        self._lst_uncovered = self._make_listbox(frame, "#fdf2f2", height=4)

        # ── Filtro de anos ────────────────────────────────────────────────────
        yf = tk.LabelFrame(frame, text=" Intervalo de Anos ",
                           font=("Segoe UI", 9, "bold"),
                           bg="#f0f2f5", fg="#2c3e50", padx=6, pady=4)
        yf.pack(fill="x", pady=(8, 4))

        tk.Checkbutton(yf, text="Aplicar filtro de ano",
                       variable=self._use_year_var,
                       font=("Segoe UI", 9), bg="#f0f2f5",
                       command=self._on_year_toggle
                       ).grid(row=0, column=0, columnspan=4, sticky="w")

        tk.Label(yf, text="De:", font=("Segoe UI", 9), bg="#f0f2f5"
                 ).grid(row=1, column=0, padx=(0, 2), sticky="e")
        self._spin_start = tk.Spinbox(
            yf, from_=1900, to=2100, textvariable=self._year_start_var,
            width=6, font=("Segoe UI", 9), command=self._on_year_change)
        self._spin_start.grid(row=1, column=1, padx=(0, 8), sticky="w")
        self._spin_start.bind("<FocusOut>", lambda _: self._on_year_change())
        self._spin_start.bind("<Return>",   lambda _: self._on_year_change())

        tk.Label(yf, text="Até:", font=("Segoe UI", 9), bg="#f0f2f5"
                 ).grid(row=1, column=2, padx=(0, 2), sticky="e")
        self._spin_end = tk.Spinbox(
            yf, from_=1900, to=2100, textvariable=self._year_end_var,
            width=6, font=("Segoe UI", 9), command=self._on_year_change)
        self._spin_end.grid(row=1, column=3, sticky="w")
        self._spin_end.bind("<FocusOut>", lambda _: self._on_year_change())
        self._spin_end.bind("<Return>",   lambda _: self._on_year_change())

        qf = tk.Frame(yf, bg="#f0f2f5")
        qf.grid(row=2, column=0, columnspan=4, pady=(4, 0), sticky="w")
        for label, y1, y2 in [("2019–2026", 2019, 2026), ("2020–2026", 2020, 2026)]:
            tk.Button(qf, text=label, font=("Segoe UI", 7), relief="flat",
                      bg="#d6eaf8", fg="#2c3e50", cursor="hand2", padx=4,
                      command=lambda a=y1, b=y2: self._set_year_range(a, b)
                      ).pack(side="left", padx=2)

        # ── Botão gerar ───────────────────────────────────────────────────────
        ttk.Button(frame, text="⚡  Gerar Strings de Busca",
                   command=self._generate_strings
                   ).pack(fill="x", pady=(6, 4))

        # ── Strings por base (scrollável) ─────────────────────────────────────
        rc = tk.Frame(frame, bg="#f0f2f5")
        rc.pack(fill="both", expand=True)
        rcanvas = tk.Canvas(rc, bg="#f0f2f5", highlightthickness=0)
        rsb = ttk.Scrollbar(rc, orient="vertical", command=rcanvas.yview)
        rcanvas.configure(yscrollcommand=rsb.set)
        rsb.pack(side="right", fill="y")
        rcanvas.pack(side="left", fill="both", expand=True)

        self._result_inner = tk.Frame(rcanvas, bg="#f0f2f5")
        rwin = rcanvas.create_window((0, 0), window=self._result_inner, anchor="nw")
        self._result_inner.bind("<Configure>", lambda e: rcanvas.configure(
            scrollregion=rcanvas.bbox("all")))
        rcanvas.bind("<Configure>", lambda e: rcanvas.itemconfig(rwin, width=e.width))

        self._result_widgets: dict[str, tk.Text] = {}
        BASE_COLORS = {
            "IEEE":           "#eaf4fb",
            "ACM":            "#fef9e7",
            "Scopus":         "#eafaf1",
            "Web of Science": "#fdf2f8",
            "SciELO":         "#fdf5e6",
        }
        for base, bg in BASE_COLORS.items():
            self._build_result_row(self._result_inner, base, bg)

        # Histórico
        tk.Label(frame, text="Histórico:",
                 font=("Segoe UI", 9, "bold"), bg="#f0f2f5"
                 ).pack(anchor="w", pady=(6, 0))
        self._txt_history = tk.Text(
            frame, font=("Courier New", 8), bg="#f9f9f9",
            relief="flat", bd=1, wrap="word", state="disabled", height=3, fg="#636e72"
        )
        self._txt_history.pack(fill="x")

    # ── Helpers de widget ─────────────────────────────────────────────────────

    def _make_counter(self, parent, label, value, color):
        cell = tk.Frame(parent, bg="#e8f4fd", padx=8, pady=4)
        cell.pack(side="left", expand=True, fill="both")
        tk.Label(cell, text=label, font=("Segoe UI", 8),
                 bg="#e8f4fd", fg="#7f8c8d").pack()
        lbl = tk.Label(cell, text=value, font=("Segoe UI", 16, "bold"),
                       bg="#e8f4fd", fg=color)
        lbl.pack()
        return lbl

    def _make_listbox(self, parent, bg, height=5):
        container = tk.Frame(parent, bg=bg)
        container.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(container, orient="vertical")
        lb = tk.Listbox(container, yscrollcommand=sb.set,
                        font=("Segoe UI", 9), bg=bg, relief="flat",
                        selectmode="browse", activestyle="none", height=height)
        sb.configure(command=lb.yview)
        sb.pack(side="right", fill="y")
        lb.pack(fill="both", expand=True)
        return lb

    def _build_result_row(self, parent, base_name, bg):
        rf = tk.Frame(parent, bg=bg, relief="flat", bd=1)
        rf.pack(fill="x", pady=2, padx=2)
        header = tk.Frame(rf, bg=bg)
        header.pack(fill="x", padx=6, pady=(4, 0))
        tk.Label(header, text=base_name,
                 font=("Segoe UI", 9, "bold"), bg=bg, fg="#2c3e50"
                 ).pack(side="left")
        ttk.Button(header, text="📋 Copiar", width=8,
                   command=lambda b=base_name: self._copy_base(b)
                   ).pack(side="right")
        txt = tk.Text(rf, font=("Courier New", 8), bg=bg,
                      relief="flat", bd=0, wrap="word", state="disabled", height=3)
        txt.pack(fill="x", padx=6, pady=(2, 6))
        self._result_widgets[base_name] = txt

    # =========================================================================
    # Carregamento de CSV
    # =========================================================================

    def _load_csv(self):
        filepath = filedialog.askopenfilename(
            title="Selecionar CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if not filepath:
            return
        try:
            self._records = self._csv_reader.read(filepath)
        except (FileNotFoundError, ValueError) as e:
            messagebox.showerror("Erro ao carregar CSV", str(e))
            return
        if not self._records:
            messagebox.showwarning("CSV vazio", "Nenhum registro encontrado.")
            return

        self._all_keywords = self._kw_processor.extract_unique_keywords(self._records)
        self._expression.clear()
        self._kw_to_block.clear()
        self._rebuild_kw_buttons()
        self._rebuild_blocks_ui()
        self._update_coverage()

        has_abstract = any(r.get("abstract") for r in self._records)
        abstract_info = "com abstract" if has_abstract else "sem abstract"
        self._set_status(
            f"'{os.path.basename(filepath)}' carregado — "
            f"{len(self._records)} artigos, {len(self._all_keywords)} keywords "
            f"({abstract_info}). Cobertura busca em título, keywords e abstract."
        )

    # =========================================================================
    # Gerenciamento de Keywords (painel esquerdo)
    # =========================================================================

    def _rebuild_kw_buttons(self):
        """Reconstrói os botões de keyword disponíveis."""
        for w in self._kw_inner.winfo_children():
            w.destroy()
        for kw in self._all_keywords:
            self._make_kw_button(kw)

    def _make_kw_button(self, kw: str):
        """
        Cria o botão de uma keyword no painel esquerdo.
        Se já está em um bloco, aparece acinzentado com indicação do bloco.
        """
        in_block = self._kw_to_block.get(kw)
        if in_block:
            idx = self._expression.blocks.index(in_block)
            color = self.BLOCK_COLORS[idx % len(self.BLOCK_COLORS)]
            fg = "#555"
            text = f"{kw}  [{in_block.name}]"
            state = "disabled"
        else:
            color = "#ffffff"
            fg = "#2c3e50"
            text = kw
            state = "normal"

        btn = tk.Button(
            self._kw_inner,
            text=text,
            font=("Segoe UI", 9),
            bg=color, fg=fg,
            relief="flat", bd=1,
            anchor="w",
            cursor="hand2",
            wraplength=180,
            justify="left",
            state=state,
            command=lambda k=kw: self._on_kw_click(k)
        )
        btn.pack(fill="x", padx=4, pady=2)

    def _refresh_kw_list(self):
        """Filtra keywords pelo campo de busca."""
        query = self._filter_var.get().strip().lower()
        for btn in self._kw_inner.winfo_children():
            kw_text = btn.cget("text").split("  [")[0]  # remove sufixo do bloco
            if query in kw_text:
                btn.pack(fill="x", padx=4, pady=2)
            else:
                btn.pack_forget()

    def _on_kw_click(self, kw: str):
        """
        Ao clicar numa keyword disponível, abre menu para escolher o bloco destino.
        Se não há blocos, oferece criar um novo.
        """
        if kw in self._kw_to_block:
            return  # já está em um bloco

        if not self._expression.blocks:
            if messagebox.askyesno(
                "Nenhum bloco",
                "Não há blocos criados.\nDeseja criar um novo bloco agora?"
            ):
                block = self._add_block()
                self._assign_kw_to_block(kw, block)
            return

        # Monta menu popup com os blocos disponíveis + opção de novo bloco
        menu = tk.Menu(self, tearoff=0)
        for block in self._expression.blocks:
            menu.add_command(
                label=f"Adicionar a '{block.name}'",
                command=lambda b=block: self._assign_kw_to_block(kw, b)
            )
        menu.add_separator()
        menu.add_command(
            label="➕ Criar novo bloco e adicionar",
            command=lambda: self._assign_kw_to_block(kw, self._add_block())
        )

        # Exibe o menu na posição do cursor
        try:
            menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            menu.grab_release()

    def _assign_kw_to_block(self, kw: str, block: Block):
        """Atribui uma keyword a um bloco e atualiza toda a interface."""
        block.add_keyword(kw)
        self._kw_to_block[kw] = block
        self._rebuild_kw_buttons()
        self._rebuild_block_content(block)
        self._update_coverage()
        self._update_preview()

    # =========================================================================
    # Gerenciamento de Blocos (painel central)
    # =========================================================================

    def _add_block(self) -> Block:
        """Cria um novo bloco e renderiza seu frame visual."""
        inter_op = "AND" if self._expression.blocks else "AND"
        block = self._expression.add_block(inter_op=inter_op)
        self._render_block_frame(block)
        self._update_preview()
        self._set_status(f"Bloco '{block.name}' criado.")
        return block

    def _render_block_frame(self, block: Block):
        """Renderiza o frame visual de um bloco no painel central."""
        idx = self._expression.blocks.index(block)
        bg = self.BLOCK_COLORS[idx % len(self.BLOCK_COLORS)]

        # Frame externo do bloco
        outer = tk.Frame(self._blocks_inner, bg="#f0f2f5")
        outer.pack(fill="x", padx=4, pady=4)

        # Operador entre blocos (exceto o primeiro)
        if idx > 0:
            op_frame = tk.Frame(outer, bg="#f0f2f5")
            op_frame.pack(fill="x", pady=(0, 2))
            tk.Label(op_frame, text="Operador com bloco anterior:",
                     font=("Segoe UI", 8), bg="#f0f2f5", fg="#7f8c8d"
                     ).pack(side="left", padx=(4, 6))
            op_var = tk.StringVar(value=block.inter_op)
            for op in self.INTER_OPS:
                rb = ttk.Radiobutton(
                    op_frame, text=op, variable=op_var, value=op,
                    command=lambda b=block, v=op_var: self._on_interop_change(b, v)
                )
                rb.pack(side="left", padx=4)
            # Guarda referência para poder atualizar o var depois
            block._op_var = op_var  # type: ignore[attr-defined]

        # Frame do bloco propriamente dito
        bf = tk.Frame(outer, bg=bg, relief="solid", bd=1)
        bf.pack(fill="x")
        self._block_frames[block] = bf

        # Cabeçalho do bloco
        header = tk.Frame(bf, bg=bg)
        header.pack(fill="x", padx=6, pady=(4, 2))
        tk.Label(header, text=block.name,
                 font=("Segoe UI", 10, "bold"), bg=bg, fg="#2c3e50"
                 ).pack(side="left")
        tk.Label(header, text="(keywords unidas por OR)",
                 font=("Segoe UI", 8), bg=bg, fg="#7f8c8d"
                 ).pack(side="left", padx=6)
        ttk.Button(
            header, text="🗑 Remover bloco",
            command=lambda b=block: self._remove_block(b)
        ).pack(side="right")

        # Área de keywords do bloco (começa vazia)
        kw_area = tk.Frame(bf, bg=bg)
        kw_area.pack(fill="x", padx=6, pady=(0, 6))
        block._kw_area = kw_area  # type: ignore[attr-defined]

        # Renderiza keywords já existentes no bloco
        self._rebuild_block_content(block)

    def _rebuild_block_content(self, block: Block):
        """Atualiza os chips de keyword dentro do frame do bloco."""
        if block not in self._block_frames:
            return
        kw_area = block._kw_area  # type: ignore[attr-defined]
        for w in kw_area.winfo_children():
            w.destroy()

        idx = self._expression.blocks.index(block)
        bg = self.BLOCK_COLORS[idx % len(self.BLOCK_COLORS)]

        if block.is_empty():
            tk.Label(kw_area, text="(vazio — clique em keywords para adicionar)",
                     font=("Segoe UI", 8), bg=bg, fg="#95a5a6"
                     ).pack(anchor="w")
        else:
            for kw in block.keywords:
                chip = tk.Frame(kw_area, bg="#2c3e50", bd=0)
                chip.pack(side="left", padx=(0, 4), pady=2)
                tk.Label(chip, text=f'"{kw}"',
                         font=("Segoe UI", 9), bg="#2c3e50", fg="white",
                         padx=6, pady=2
                         ).pack(side="left")
                tk.Button(
                    chip, text="✕", font=("Segoe UI", 8), bg="#e74c3c",
                    fg="white", relief="flat", cursor="hand2", padx=2,
                    command=lambda k=kw, b=block: self._remove_kw_from_block(k, b)
                ).pack(side="right")

    def _rebuild_blocks_ui(self):
        """Reconstrói todo o painel de blocos do zero."""
        for w in self._blocks_inner.winfo_children():
            w.destroy()
        self._block_frames.clear()
        for block in self._expression.blocks:
            self._render_block_frame(block)
        self._update_preview()

    def _remove_block(self, block: Block):
        """Remove um bloco e devolve suas keywords ao painel."""
        for kw in list(block.keywords):
            self._kw_to_block.pop(kw, None)
        self._expression.remove_block(block)
        self._block_frames.pop(block, None)
        self._rebuild_blocks_ui()
        self._rebuild_kw_buttons()
        self._update_coverage()
        self._update_preview()
        self._set_status(f"Bloco '{block.name}' removido.")

    def _remove_kw_from_block(self, kw: str, block: Block):
        """Remove uma keyword do bloco e a devolve ao painel esquerdo."""
        block.remove_keyword(kw)
        self._kw_to_block.pop(kw, None)
        self._rebuild_kw_buttons()
        self._rebuild_block_content(block)
        self._update_coverage()
        self._update_preview()

    def _on_interop_change(self, block: Block, op_var: tk.StringVar):
        """Atualiza o operador entre blocos quando o usuário muda o radio button."""
        block.inter_op = op_var.get()
        self._update_preview()
        # NÃO recalcula cobertura — operador não afeta cobertura

    # =========================================================================
    # Cobertura de Artigos
    # =========================================================================

    def _update_coverage(self):
        """
        Recalcula cobertura avaliando a expressão de blocos completa.
        Respeita AND / OR / AND NOT entre blocos.
        Verifica presença de keywords nos 3 campos: título, keywords e abstract.
        """
        result = self._coverage_engine.compute_coverage(
            self._records, self._expression.blocks
        )

        self._lbl_total.config(text=str(result["total"]))
        self._lbl_covered.config(text=str(len(result["covered"])))
        self._lbl_uncovered.config(text=str(len(result["uncovered"])))

        # Lista de cobertos: "Título do artigo  (via keyword, via abstract)"
        self._lst_covered.delete(0, tk.END)
        for item in result["covered"]:
            fields_str = ", ".join(item["match_fields"])
            display = f'{item["artigo"]}  ({fields_str})'
            self._lst_covered.insert(tk.END, display)

        # Lista de não cobertos: apenas o título
        self._lst_uncovered.delete(0, tk.END)
        for artigo in result["uncovered"]:
            self._lst_uncovered.insert(tk.END, artigo)

    # =========================================================================
    # Preview da Expressão
    # =========================================================================

    def _update_preview(self):
        """Atualiza o preview em tempo real da expressão booleana."""
        text = self._expression.to_preview()
        self._txt_preview.configure(state="normal")
        self._txt_preview.delete("1.0", tk.END)
        self._txt_preview.insert("1.0", text)
        self._txt_preview.configure(state="disabled")

    # =========================================================================
    # Geração de Strings
    # =========================================================================

    def _get_year_range(self) -> tuple[int | None, int | None]:
        if not self._use_year_var.get():
            return None, None
        try:
            return int(self._year_start_var.get()), int(self._year_end_var.get())
        except (ValueError, tk.TclError):
            return None, None

    def _generate_strings(self):
        """Gera as strings de busca para as 5 bases e preenche o painel."""
        if not self._expression.all_keywords_anywhere():
            messagebox.showinfo(
                "Expressão vazia",
                "Adicione ao menos uma keyword a um bloco antes de gerar."
            )
            return

        year_start, year_end = self._get_year_range()
        all_strings = self._search_builder.build_all(
            self._expression, year_start, year_end
        )

        for base, txt_widget in self._result_widgets.items():
            txt_widget.configure(state="normal")
            txt_widget.delete("1.0", tk.END)
            txt_widget.insert("1.0", all_strings.get(base, ""))
            txt_widget.configure(state="disabled")

        year_info = f"{year_start}–{year_end}" if year_start else "sem filtro de ano"
        summary = f"{self._expression.to_preview()}  [{year_info}]"
        self._append_history(summary)
        self._set_status(f"Strings geradas para 5 bases | {year_info}")

    def _copy_base(self, base_name: str):
        txt = self._result_widgets.get(base_name)
        if not txt:
            return
        content = txt.get("1.0", tk.END).strip()
        if content:
            self.clipboard_clear()
            self.clipboard_append(content)
            self._set_status(f"String {base_name} copiada!")
        else:
            messagebox.showinfo("Vazio", f"Gere as strings primeiro.")

    def _append_history(self, text: str):
        self._txt_history.configure(state="normal")
        self._txt_history.insert(tk.END, f"• {text}\n")
        self._txt_history.see(tk.END)
        self._txt_history.configure(state="disabled")

    # =========================================================================
    # Reset
    # =========================================================================

    def _reset(self):
        if not self._records:
            return
        self._expression.clear()
        self._kw_to_block.clear()
        self._rebuild_kw_buttons()
        self._rebuild_blocks_ui()
        self._update_coverage()
        self._update_preview()
        for txt in self._result_widgets.values():
            txt.configure(state="normal")
            txt.delete("1.0", tk.END)
            txt.configure(state="disabled")
        self._set_status("Interface resetada.")

    # =========================================================================
    # Helpers de Anos
    # =========================================================================

    def _on_year_toggle(self):
        state = "normal" if self._use_year_var.get() else "disabled"
        self._spin_start.configure(state=state)
        self._spin_end.configure(state=state)

    def _on_year_change(self):
        try:
            y1, y2 = int(self._year_start_var.get()), int(self._year_end_var.get())
            if y1 > y2:
                self._year_end_var.set(y1)
        except (ValueError, tk.TclError):
            pass

    def _set_year_range(self, start: int, end: int):
        self._year_start_var.set(start)
        self._year_end_var.set(end)
        self._use_year_var.set(True)
        self._on_year_toggle()

    # =========================================================================
    # Utilitários
    # =========================================================================

    def _set_status(self, msg: str):
        self._status_var.set(msg)

    def _on_mousewheel(self, event):
        self._kw_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


# =============================================================================
# Ponto de Entrada
# =============================================================================

def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()