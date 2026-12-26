import datetime
import html as _html
import io
import os
import re
import zipfile
from typing import Any

import pandas as pd

try:
    from latex2mathml.converter import convert as _latex_to_mathml
except ImportError:
    _latex_to_mathml = None
import base64
from PIL import Image, ImageDraw, ImageFont


def _render_math_html(latex_str: str, display: bool = False) -> str:
    """Конвертирует LaTeX в нативный MathML (без CDN и JS). При отсутствии библиотеки оставляет текст."""
    ltx = str(latex_str or "").strip()
    if not ltx:
        return ""
    # Чистим типичный баг MathType: степень ^ сразу после тонкого пробела \,
    ltx = re.sub(r"\\,\s*\^", r"\\,{}^", ltx)
    ltx = re.sub(r"(?<=\\)\s+\^", r"{}^", ltx)
    if _latex_to_mathml is not None:
        try:
            mode = "block" if display else "inline"
            return _latex_to_mathml(ltx, display=mode)
        except Exception:
            pass
    # Запасной вариант, если формулу не удалось распарсить
    delim = "$$" if display else "$"
    return f'<span class="math-fallback">{delim}{_html.escape(ltx)}{delim}</span>'


def _email_to_img_html(email: str, color: str = "#5b6472") -> str:
    """Рендерит email в прозрачный PNG (Base64), чтобы его нельзя было скопировать или спарсить из HTML."""
    em = str(email or "").strip()
    if not em:
        return ""
    try:
        try:
            font = ImageFont.truetype("arial.ttf", 24)
        except Exception:
            font = ImageFont.load_default()
        tmp = Image.new("RGBA", (10, 10), (255, 255, 255, 0))
        d_tmp = ImageDraw.Draw(tmp)
        bbox = d_tmp.textbbox((0, 0), em, font=font)
        w, h = max(1, bbox[2] - bbox[0] + 6), max(1, bbox[3] - bbox[1] + 6)

        img = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        draw = ImageDraw.Draw(img)
        draw.text((3 - bbox[0], 3 - bbox[1]), em, fill=color, font=font)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        # В alt специально не пишем сам адрес, чтобы он не попал в DOM/текст для парсеров
        return (
            f'<img class="email-img" src="data:image/png;base64,{b64}" '
            f'alt="email" draggable="false" '
            f'style="height:1.05em;vertical-align:-0.2em;user-select:none;-webkit-user-select:none;pointer-events:none;">'
        )
    except Exception:
        # Запасной вариант (перевёрнутый текст через CSS, если Pillow не смог отрендерить шрифт)
        rev = _html.escape(em[::-1])
        return f'<span style="unicode-bidi:bidi-override;direction:rtl;user-select:none;-webkit-user-select:none;">{rev}</span>'


CREDIT_ROLES_ORDER = [
    "Conceptualization",
    "Data curation",
    "Formal Analysis",
    "Funding acquisition",
    "Investigation",
    "Methodology",
    "Project administration",
    "Resources",
    "Software",
    "Supervision",
    "Validation",
    "Visualization",
    "Writing – original draft",
    "Writing – review & editing",
]

MONTHS_EN = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

EQ_NUM_TOKEN_PAT = r"\d+(?:[a-zа-яё]|\.\d+|'{1,3}|′{1,3}|″)?"


def _fmt_date(iso_str: str) -> str:
    if not str(iso_str or "").strip():
        return ""
    try:
        d = datetime.date.fromisoformat(str(iso_str).strip())
        return f"{MONTHS_EN[d.month]} {d.day}, {d.year}"
    except Exception:
        return str(iso_str)


def _author_display_name(a: dict) -> str:
    raw = (
        a.get("name")
        or a.get("full_name")
        or f"{a.get('first_name', '')} {a.get('middle_initial', '')} {a.get('last_name', '')}"
    )
    return re.sub(r"\s+", " ", str(raw)).strip()


def _author_short_name(a: dict) -> str:
    fn = str(a.get("first_name", "")).strip()
    mi = str(a.get("middle_initial", "")).strip()
    ln = str(a.get("last_name", "")).strip()
    if fn or ln:
        parts = []
        if fn:
            parts.append(f"{fn[0].upper()}.")
        if mi:
            parts.append(f"{mi[0].upper()}.")
        if ln:
            parts.append(ln)
        return " ".join(parts)
    return _author_display_name(a)


def _expand_num_list(spec: str) -> list[int]:
    nums = []
    for part in spec.split(","):
        part = part.strip()
        m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            nums.append(int(part))
    return nums


def _compress_nums(nums: list[int]) -> list[tuple[int, int]]:
    if not nums:
        return []
    uniq = sorted(set(nums))
    groups = []
    start = prev = uniq[0]
    for n in uniq[1:]:
        if n == prev + 1:
            prev = n
        else:
            groups.append((start, prev))
            start = prev = n
    groups.append((start, prev))
    return groups


def _norm_eq_id(raw_lbl: str) -> str:
    s = str(raw_lbl or "").strip().replace("″", "''").replace("′", "'")
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", s.replace("'", "p"))
    return f"eq-{safe}"

def _iter_aq_marks(text: str):
    """Находит все #aq_mark([body], "comment"); с учётом вложенных [...] внутри body."""
    if not text or "#aq_mark([" not in text:
        return
    needle = "#aq_mark(["
    pos = 0
    n = len(text)
    while True:
        start = text.find(needle, pos)
        if start == -1:
            break
        i = start + len(needle)
        depth = 1
        in_str = False
        esc = False
        while i < n and depth > 0:
            ch = text[i]
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = not in_str
            elif not in_str:
                if ch == "[":
                    depth += 1
                elif ch == "]":
                    depth -= 1
            i += 1
        if depth != 0:
            pos = start + len(needle)
            continue
        body_end = i - 1
        m_tail = re.match(r'\s*,\s*"((?:\\.|[^"\\])*)"\s*\);?', text[i:])
        if not m_tail:
            pos = i
            continue
        end = i + m_tail.end()
        yield start, end, text[start + len(needle) : body_end], m_tail.group(1)
        pos = end

def _typst_inline_to_html(
    typ_text: str,
    inline_maths: list[dict] | None = None,
    footnotes: list[dict] | None = None,
    fn_collector: list[str] | None = None,
) -> str:
    """Конвертирует внутренний Typst-текст в безопасный HTML с поддержкой KaTeX и сносок."""
    if not typ_text:
        return ""
    s = str(typ_text).replace("\u200b", "").replace("\ufeff", "")
    if "#aq_mark([" in s:
        aq_parts: list[str] = []
        last = 0
        for start, end, body, _ in _iter_aq_marks(s):
            aq_parts.append(s[last:start])
            aq_parts.append(body)
            last = end
        aq_parts.append(s[last:])
        s = "".join(aq_parts)
    stash: list[str] = []


    def _put(html_frag: str) -> str:
        idx = len(stash)
        stash.append(html_frag)
        return f"\x00H{idx}\x00"

    # 1. Плейсхолдеры строчных формул
    if inline_maths:
        for im in inline_maths:
            ph = f"@@INLINEMATH_{im['idx']}@@"
            ltx = str(im.get("latex", "")).strip()
            if ltx:
                s = s.replace(ph, _put(f'<span class="math-inline">{_render_math_html(ltx, display=False)}</span>'))
            else:
                s = s.replace(ph, _put('<span class="math-missing">[MATH]</span>'))

    # 2. Плейсхолдеры сносок
    if footnotes and fn_collector is not None:
        for fn in footnotes:
            ph = f"@@FOOTNOTE_{fn['idx']}@@"
            fn_num = len(fn_collector) + 1
            fn_html = _typst_inline_to_html(fn.get("typst_text", ""))
            fn_collector.append(fn_html)
            s = s.replace(ph, _put(f'<sup><a class="fn-ref" href="#fn-{fn_num}">[{fn_num}]</a></sup>'))

    # 3. Встроенные формулы #mi("...")
    def _repl_mi(m):
        raw_ltx = m.group(1).replace(r"\\", "\\").replace(r'\"', '"')
        return _put(f'<span class="math-inline">{_render_math_html(raw_ltx, display=False)}</span>')

    s = re.sub(r'#mi\("((?:\\.|[^"\\])*)"\);?', _repl_mi, s)

    # 4. Гиперссылки #link("url")[text]
    def _repl_link(m):
        url = _html.escape(m.group(1), quote=True)
        inner = _typst_inline_to_html(m.group(2))
        return _put(f'<a href="{url}" target="_blank" rel="noopener">{inner}</a>')

    s = re.sub(r'#link\("([^"]+)"\)\[([^\[\]]*)\]', _repl_link, s)

    # 5. Индексы #sub("...") и #super("...")
    s = re.sub(
        r'#sub\("([^"]*)"\);?',
        lambda m: _put(f"<sub>{_html.escape(m.group(1))}</sub>"),
        s,
    )
    s = re.sub(
        r'#super\("([^"]*)"\);?',
        lambda m: _put(f"<sup>{_html.escape(m.group(1))}</sup>"),
        s,
    )

    # 6. Форматирование #strong, #emph, #underline, #strike, #box
    for _ in range(3):
        s = re.sub(r"#strong\[([^\[\]]*)\]", lambda m: _put(f"<strong>{_typst_inline_to_html(m.group(1))}</strong>"), s)
        s = re.sub(r"#emph\[([^\[\]]*)\]", lambda m: _put(f"<em>{_typst_inline_to_html(m.group(1))}</em>"), s)
        s = re.sub(r"#underline\[([^\[\]]*)\]", lambda m: _put(f"<u>{_typst_inline_to_html(m.group(1))}</u>"), s)
        s = re.sub(r"#strike\[([^\[\]]*)\]", lambda m: _put(f"<s>{_typst_inline_to_html(m.group(1))}</s>"), s)
        s = re.sub(r"#box\[([^\[\]]*)\];?", lambda m: _put(f'<span class="nowrap">{_typst_inline_to_html(m.group(1))}</span>'), s)

    # 7. Переносы строк и экранированные символы Typst
    s = re.sub(r"\s*\\\s*\n", "\x00BR\x00", s)
    s = re.sub(r"\\([#\$*_`<>@\[\]~{}\\\-])", r"\1", s)
    s = s.replace("~", "\u00a0")
    s = _html.escape(s)
    s = s.replace("\x00BR\x00", "<br>")

    for idx, frag in enumerate(stash):
        s = s.replace(f"\x00H{idx}\x00", frag)
    return s


def _linkify_crossrefs_html(
    html_str: str,
    valid_figs: set[int],
    valid_schs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    ref_tooltips: dict[int, str],
) -> str:
    """Превращает Figure/Table/Scheme/Equation/[1–3] в кликабельные якоря с всплывающими подсказками."""
    # Защищаем уже существующие HTML-теги
    tag_stash: list[str] = []

    def _hide_tag(m):
        idx = len(tag_stash)
        tag_stash.append(m.group(0))
        return f"\x00TAG{idx}\x00"

    s = re.sub(r"<[^>]+>", _hide_tag, html_str)

    # Figure N
    def _r_fig(m):
        n = int(m.group(2))
        panel = m.group(3) or ""
        label = f"Figure&nbsp;{n}{panel}"
        return f'<a class="xref" href="#fig-{n}">{label}</a>' if n in valid_figs else f'<span class="xref">{label}</span>'

    s = re.sub(r"\b(Figures?|Figs?\.)\s+(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?\b", _r_fig, s, flags=re.IGNORECASE)

    # Scheme N
    def _r_sch(m):
        n = int(m.group(2))
        panel = m.group(3) or ""
        label = f"Scheme&nbsp;{n}{panel}"
        return f'<a class="xref" href="#sch-{n}">{label}</a>' if n in valid_schs else f'<span class="xref">{label}</span>'

    s = re.sub(r"\b(Schemes?|Схем[аы]?)\s+(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?\b", _r_sch, s, flags=re.IGNORECASE)

    # Table N
    def _r_tbl(m):
        n = int(m.group(2))
        label = f"Table&nbsp;{n}"
        return f'<a class="xref" href="#tbl-{n}">{label}</a>' if n in valid_tbls else f'<span class="xref">{label}</span>'

    s = re.sub(r"\b(Tables?)\s+(\d+)\b", _r_tbl, s, flags=re.IGNORECASE)

    # Equation (N)
    def _r_eq(m):
        lbl = m.group(2).strip()
        eq_id = _norm_eq_id(lbl)
        txt = f"Equation&nbsp;({lbl})"
        return f'<a class="xref" href="#{eq_id}">{txt}</a>' if eq_id in valid_eqs else f'<span class="xref">{txt}</span>'

    s = re.sub(rf"\b(Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)", _r_eq, s, flags=re.IGNORECASE)

    # Citations [1–3, 5]
    def _r_cit(m):
        nums = _expand_num_list(m.group(1))
        if not nums:
            return m.group(0)
        groups = _compress_nums(nums)
        parts = []

        def _mk(n: int) -> str:
            tip = _html.escape(ref_tooltips.get(n, ""), quote=True)
            if n in ref_tooltips:
                return f'<a class="cit-link" href="#ref-{n}" data-tip="{tip}">{n}</a>'
            return f'<span class="cit-link">{n}</span>'

        for a, b in groups:
            if b - a >= 2:
                parts.append(f"{_mk(a)}–{_mk(b)}")
            elif b == a + 1:
                parts.append(f"{_mk(a)},{_mk(b)}")
            else:
                parts.append(_mk(a))
        return f'<span class="cit-wrap">[{",".join(parts)}]</span>'

    s = re.sub(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", _r_cit, s)

    for idx, tag in enumerate(tag_stash):
        s = s.replace(f"\x00TAG{idx}\x00", tag)
    return s


def _rich_field_html(container: dict, key: str) -> str:
    raw = str(container.get(key, ""))
    ref = container.get(f"_{key}_raw_ref")
    typ = container.get(f"{key}_typst", "")
    inl = container.get(f"{key}_inline_maths", [])
    if typ and ref == raw:
        return _typst_inline_to_html(typ, inline_maths=inl)
    return _html.escape(raw).replace("\n", "<br>")


def _render_html_table(
    tbl: dict,
    tbl_num: int,
    valid_figs: set[int],
    valid_schs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    ref_tooltips: dict[int, str],
) -> str:
    rows = tbl.get("rows", [])
    if not rows:
        return ""
    spans = tbl.get("spans", {})
    ncols = max(len(r) for r in rows)
    padded = [list(r) + [""] * (ncols - len(r)) for r in rows]

    hdr_rows = 1
    for c_idx in range(ncols):
        sp = spans.get(f"0_{c_idx}", {})
        if not sp.get("skip"):
            hdr_rows = max(hdr_rows, int(sp.get("rowspan", 1)))
    hdr_rows = min(hdr_rows, len(padded))

    cap_raw = tbl.get("caption", "")
    cap_typ = tbl.get("caption_typst", "")
    cap_html = (
        _typst_inline_to_html(cap_typ, inline_maths=tbl.get("inline_maths"))
        if (cap_typ and tbl.get("_caption_raw_ref") == cap_raw)
        else _html.escape(cap_raw)
    )
    cap_html = _linkify_crossrefs_html(cap_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
    cap_html = cap_html.rstrip()
    if cap_html and re.sub(r"<[^>]+>$", "", cap_html)[-1:] not in ".!?…:":
        cap_html += "."

    fn_html = _rich_field_html(tbl, "footnote")
    if fn_html:
        fn_html = _linkify_crossrefs_html(fn_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)

    thead_html, tbody_html = [], []
    for r_i, row in enumerate(padded):
        is_hdr = r_i < hdr_rows
        tag = "th" if is_hdr else "td"
        cells = []
        for c_i, cell_val in enumerate(row):
            sp = spans.get(f"{r_i}_{c_i}", {})
            if sp.get("skip"):
                continue
            attrs = []
            cs = int(sp.get("colspan", 1))
            rs = int(sp.get("rowspan", 1))
            if cs > 1:
                attrs.append(f'colspan="{cs}"')
            if rs > 1:
                attrs.append(f'rowspan="{rs}"')
            attr_s = (" " + " ".join(attrs)) if attrs else ""
            c_html = _typst_inline_to_html(str(cell_val))
            c_html = _linkify_crossrefs_html(c_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
            cells.append(f"<{tag}{attr_s}>{c_html}</{tag}>")
        tr = f"<tr>{''.join(cells)}</tr>"
        (thead_html if is_hdr else tbody_html).append(tr)

    zebra_cls = " zebra" if tbl.get("zebra", False) else ""
    fn_block = f'<div class="tbl-footnote">{fn_html}</div>' if fn_html else ""
    return (
        f'<figure class="article-table-wrap" id="tbl-{tbl_num}">'
        f'<figcaption><span class="cap-prefix">Table {tbl_num} •</span> {cap_html}</figcaption>'
        f'<div class="table-scroll"><table class="article-table{zebra_cls}">'
        f'<thead>{"".join(thead_html)}</thead>'
        f'<tbody>{"".join(tbody_html)}</tbody>'
        f'</table></div>{fn_block}</figure>'
    )


def build_ojs_html_zip(
    theme: dict,
    meta: dict,
    front_matter: dict,
    authors: list[dict],
    affiliations_df: Any,
    blocks: list[dict],
    figures: list[dict],
    tables: list[dict],
    disclaimers: dict,
    schemes: list[dict] | None = None,
) -> bytes:
    """Генерирует ZIP-архив для OJS: index.html + папка images/ со всей графикой (одноколончатый макет, оглавление сверху и снизу, без шапки журнала над заголовком)."""
    schemes = schemes or []
    primary = theme.get("primary_color", "#6B1D1D")
    accent = theme.get("header_text_color", "#8C4A4A")
    bg_tint = theme.get("bg_tint_color", "#F7EFEF")

    affiliations = (
        affiliations_df.to_dict(orient="records")
        if isinstance(affiliations_df, pd.DataFrame)
        else list(affiliations_df or [])
    )

    zip_buf = io.BytesIO()
    media_rel_map: dict[str, str] = {}

    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def _pack_image(src_path: str, prefix: str) -> str:
            if not src_path or not os.path.exists(src_path):
                return ""
            if src_path in media_rel_map:
                return media_rel_map[src_path]
            ext = os.path.splitext(src_path)[1].lower() or ".png"
            arc = f"images/{prefix}{ext}"
            zf.write(src_path, arcname=arc)
            media_rel_map[src_path] = arc
            return arc

        # 1. Список References и подсказки для hover
        ref_blocks = [b for b in blocks if b.get("role") == "References"]
        ref_tooltips: dict[int, str] = {}
        ref_items_html: list[str] = []
        doi_tail_re = re.compile(
            r"""(?:\s*[.,;]\s*|\s+)(?:doi\s*:\s*)?(?:https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/[^\s\]]+)\s*\.?\s*$""",
            re.IGNORECASE,
        )
        for idx, rb in enumerate(ref_blocks, start=1):
            raw_clean = re.sub(r"^\[\d+\]\s*", "", rb.get("raw_text", "").strip())
            ref_tooltips[idx] = f"[{idx}] {raw_clean[:240]}" + ("…" if len(raw_clean) > 240 else "")

            typ_clean = re.sub(r"^\\\[\d+\\\]\s*", "", rb.get("typst_text", "").strip())
            ref_html = _typst_inline_to_html(typ_clean) if typ_clean else _html.escape(raw_clean)
            if "doi.org/" not in ref_html:
                m_d = doi_tail_re.search(ref_html)
                if m_d:
                    d_val = m_d.group(1).rstrip(".")
                    ref_html = (
                        ref_html[: m_d.start()].rstrip(" .,;")
                        + f'. <a href="https://doi.org/{_html.escape(d_val)}" target="_blank" rel="noopener">doi:{_html.escape(d_val)}</a>'
                    )
            uncited_cls = " ref-uncited" if rb.get("ref_uncited") else ""
            ref_items_html.append(f'<li id="ref-{idx}" class="{uncited_cls}">{ref_html}</li>')

        valid_figs = set(range(1, len(figures) + 1))
        valid_schs = set(range(1, len(schemes) + 1))
        valid_tbls = set(range(1, len(tables) + 1))
        valid_eqs = {
            _norm_eq_id(b.get("eq_label", i + 1))
            for i, b in enumerate(blocks)
            if b.get("role") == "Equation"
        }

        # 2. Мета-теги Google Scholar
        clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
        title_plain = str(meta.get("title", "Title of this manuscript")).strip()
        scholar_metas = [
            f'<meta name="citation_title" content="{_html.escape(title_plain, quote=True)}">',
            '<meta name="citation_journal_title" content="Chimica Techno Acta">',
            '<meta name="citation_issn" content="2411-1414">',
            f'<meta name="citation_publication_date" content="{_html.escape(str(meta.get("available_online") or meta.get("year", "")), quote=True)}">',
            f'<meta name="citation_volume" content="{_html.escape(str(meta.get("vol", "")), quote=True)}">',
            f'<meta name="citation_issue" content="{_html.escape(str(meta.get("issue", "")), quote=True)}">',
            f'<meta name="citation_doi" content="{_html.escape(clean_doi, quote=True)}">',
        ]
        for a in authors:
            nm = _author_display_name(a)
            if nm:
                scholar_metas.append(f'<meta name="citation_author" content="{_html.escape(nm, quote=True)}">')
        if front_matter.get("keywords"):
            scholar_metas.append(
                f'<meta name="citation_keywords" content="{_html.escape(str(front_matter["keywords"]), quote=True)}">'
            )

        # 3. Авторы и аффилиации
        author_spans = []
        corr_emails = []
        for idx, a in enumerate(authors):
            nm = _author_display_name(a)
            if not nm:
                continue
            affs = "".join(str(x).strip() for x in a.get("affil_letters", []) if str(x).strip())
            is_corr = bool(a.get("is_corr", False))
            sup_txt = f"{affs}*" if (affs and is_corr) else ("*" if is_corr else affs)
            sup_html = f"<sup>{_html.escape(sup_txt)}</sup>" if sup_txt else ""
            orcid = re.sub(r"^https?://orcid\.org/", "", str(a.get("orcid", "")).strip(), flags=re.IGNORECASE)
            orcid_html = (
                f' <a class="orcid-badge" href="https://orcid.org/{_html.escape(orcid)}" target="_blank" rel="noopener" title="ORCID">iD</a>'
                if orcid
                else ""
            )
            if is_corr:
                short_n = _author_short_name(a)
                for ek in ("email_1", "email_2"):
                    em = str(a.get(ek, "")).strip()
                    if em:
                        em_img = _email_to_img_html(em)
                        corr_emails.append(f"{em_img} ({_html.escape(short_n)})")

            author_spans.append(f'<span class="author-item">{_html.escape(nm)}{sup_html}{orcid_html}</span>')

        aff_lines = []
        for aff in affiliations:
            ltr = str(aff.get("letter", "")).strip()
            txt = str(aff.get("text", "")).strip()
            ror = str(aff.get("colab_url") or "").strip()
            ror_html = (
                f' <a class="ror-badge" href="{_html.escape(ror if ror.startswith("http") else "https://ror.org/" + ror)}" target="_blank" rel="noopener">ROR</a>'
                if ror
                else ""
            )
            if ltr and txt:
                aff_lines.append(f"<li><strong>{_html.escape(ltr)}:</strong> {_html.escape(txt)}{ror_html}</li>")
        if corr_emails:
            aff_lines.append(f'<li><strong>* Corresponding author:</strong> {", ".join(corr_emails)}</li>')

        # 4. Основной текст, рисунки, схемы, таблицы, уравнения
        toc_links = ['<a href="#sec-abstract" class="toc-l1">Abstract</a>']
        body_parts: list[str] = []
        fn_collector: list[str] = []
        placed_figs, placed_schs, placed_tbls = set(), set(), set()
        h1 = h2 = h3 = 0
        eq_counter = 1

        def _render_media_card(idx_m: int, is_scheme: bool = False) -> str:
            lst = schemes if is_scheme else figures
            prefix = "Scheme" if is_scheme else "Figure"
            anchor = f"{'sch' if is_scheme else 'fig'}-{idx_m + 1}"
            item = lst[idx_m]
            rel_img = _pack_image(item.get("path", ""), f"{'scheme' if is_scheme else 'figure'}_{idx_m + 1}")
            img_tag = (
                f'<img src="{rel_img}" alt="{prefix} {idx_m + 1}" loading="lazy">'
                if rel_img
                else f'<div class="img-missing">[{prefix} {idx_m + 1}: image missing]</div>'
            )
            cap_raw = item.get("caption", "")
            cap_typ = item.get("caption_typst", "")
            cap_h = (
                _typst_inline_to_html(cap_typ, inline_maths=item.get("inline_maths"))
                if (cap_typ and item.get("_caption_raw_ref") == cap_raw)
                else _html.escape(cap_raw)
            )
            cap_h = _linkify_crossrefs_html(cap_h, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
            cap_h = cap_h.rstrip()
            if cap_h and re.sub(r"<[^>]+>$", "", cap_h)[-1:] not in ".!?…:":
                cap_h += "."
            return (
                f'<figure class="article-figure" id="{anchor}">'
                f"{img_tag}"
                f'<figcaption><span class="cap-prefix">{prefix} {idx_m + 1} •</span> {cap_h}</figcaption>'
                f"</figure>"
            )

        for b in blocks:
            role = b.get("role")
            if role not in ("H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)", "Body text", "Equation"):
                continue

            if role in ("H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
                h_html = _typst_inline_to_html(b.get("typst_text") or "", inline_maths=b.get("inline_maths"))
                h_html = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", h_html).strip()
                if role == "H1 (Section)":
                    h1 += 1
                    h2 = h3 = 0
                    sec_id = f"sec-{h1}"
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l1">{h1}. {h_html}</a>')
                    body_parts.append(f'<h2 id="{sec_id}" class="sec-h1">{h1}. {h_html}</h2>')
                elif role == "H2 (Subsection)":
                    h1 = max(1, h1)
                    h2 += 1
                    h3 = 0
                    sec_id = f"sec-{h1}-{h2}"
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l2">{h1}.{h2}. {h_html}</a>')
                    body_parts.append(f'<h3 id="{sec_id}" class="sec-h2">{h1}.{h2}. {h_html}</h3>')
                else:
                    h1 = max(1, h1)
                    h2 = max(1, h2)
                    h3 += 1
                    sec_id = f"sec-{h1}-{h2}-{h3}"
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l3">{h1}.{h2}.{h3}. {h_html}</a>')
                    body_parts.append(f'<h4 id="{sec_id}" class="sec-h3">{h1}.{h2}.{h3}. {h_html}</h4>')

            elif role == "Body text":
                p_html = _typst_inline_to_html(
                    b.get("typst_text") or "",
                    inline_maths=b.get("inline_maths"),
                    footnotes=b.get("footnotes"),
                    fn_collector=fn_collector,
                )
                p_html = _linkify_crossrefs_html(p_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
                body_parts.append(f"<p>{p_html}</p>")

                raw = b.get("raw_text", "")
                for m in re.finditer(r"\b(?:Figures?|Figs?\.)\s+(\d+)", raw, re.IGNORECASE):
                    fn = int(m.group(1)) - 1
                    if 0 <= fn < len(figures) and fn not in placed_figs:
                        placed_figs.add(fn)
                        body_parts.append(_render_media_card(fn, is_scheme=False))
                for m in re.finditer(r"\b(?:Schemes?|Схем[аы]?)\s+(\d+)", raw, re.IGNORECASE):
                    sn = int(m.group(1)) - 1
                    if 0 <= sn < len(schemes) and sn not in placed_schs:
                        placed_schs.add(sn)
                        body_parts.append(_render_media_card(sn, is_scheme=True))
                for m in re.finditer(r"\bTables?\s+(\d+)\b", raw, re.IGNORECASE):
                    tn = int(m.group(1)) - 1
                    if 0 <= tn < len(tables) and tn not in placed_tbls:
                        placed_tbls.add(tn)
                        body_parts.append(
                            _render_html_table(tables[tn], tn + 1, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
                        )

            elif role == "Equation":
                eq_lbl = str(b.get("eq_label", eq_counter)).strip()
                eq_id = _norm_eq_id(eq_lbl)
                mode = b.get("eq_mode", "latex")
                if mode == "image":
                    rel_eq = _pack_image(b.get("eq_img_path", ""), f"eq_{eq_counter}")
                    eq_content = (
                        f'<img src="{rel_eq}" alt="Equation ({_html.escape(eq_lbl)})">'
                        if rel_eq
                        else "[Equation image missing]"
                    )
                elif mode == "text":
                    eq_content = _typst_inline_to_html(b.get("typst_text", ""))
                else:
                    ltx = str(b.get("latex", "")).strip()
                    # Исправляем синтаксис для KaTeX: степень ^ после пробела \, требует пустую базу {}
                    ltx = re.sub(r"\\,\s*\^", r"\\,{}^", ltx)
                    ltx = re.sub(r"(?<=\\)\s+\^", r"{}^", ltx)
                    eq_content = _render_math_html(ltx, display=True) if ltx else "[Equation missing]"

                num_col = (
                    ""
                    if ((mode == "image" and b.get("eq_num_in_img")) or not eq_lbl)
                    else f'<span class="eq-num">({_html.escape(eq_lbl)})</span>'
                )
                body_parts.append(
                    f'<div class="equation-row" id="{eq_id}">'
                    f'<div class="eq-body">{eq_content}</div>{num_col}</div>'
                )
                eq_counter += 1

        # Добираем неразмещённые объекты
        for fn in range(len(figures)):
            if fn not in placed_figs:
                body_parts.append(_render_media_card(fn, is_scheme=False))
        for sn in range(len(schemes)):
            if sn not in placed_schs:
                body_parts.append(_render_media_card(sn, is_scheme=True))
        for tn in range(len(tables)):
            if tn not in placed_tbls:
                body_parts.append(
                    _render_html_table(tables[tn], tn + 1, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips)
                )

        # 5. Сноски (если есть)
        if fn_collector:
            fn_lis = "".join(f'<li id="fn-{i}">{t}</li>' for i, t in enumerate(fn_collector, start=1))
            body_parts.append(f'<section class="footnotes-block"><h3>Footnotes</h3><ol>{fn_lis}</ol></section>')

        # 6. Дисклеймеры и CRediT
        credit_parts = []
        for a in authors:
            nm = _author_display_name(a)
            roles = [r for r in CREDIT_ROLES_ORDER if r in set(a.get("credit_roles", []))]
            if nm and roles:
                credit_parts.append(f"<strong>{_html.escape(nm)}</strong>: {_html.escape(', '.join(roles))}")
        credit_html = ("; ".join(credit_parts) + ".") if credit_parts else "All authors contributed equally."

        add_info_html = _rich_field_html(disclaimers, "additional_info")
        add_photos_html_parts = []
        for ph_i, ph in enumerate(disclaimers.get("additional_photos", []), start=1):
            rel_ph = _pack_image(ph.get("path", ""), f"add_photo_{ph_i}")
            if not rel_ph:
                continue
            ph_txt = _html.escape(str(ph.get("text", "")).strip()).replace("\n", "<br>")
            if ph_txt:
                add_photos_html_parts.append(
                    f'<div class="add-photo-row"><img src="{rel_ph}" alt="Author photo" loading="lazy"><p>{ph_txt}</p></div>'
                )
            else:
                add_photos_html_parts.append(
                    f'<img class="add-photo-inline" src="{rel_ph}" alt="Author photo" loading="lazy">'
                )
        add_photos_block = f'<div class="add-photos-wrap">{"".join(add_photos_html_parts)}</div>' if add_photos_html_parts else ""

        disc_cards = []
        for d_title, d_html in [
            ("Supplementary materials", _rich_field_html(disclaimers, "supplementary")),
            ("Data availability statement", _rich_field_html(disclaimers, "data_availability")),
            ("Acknowledgments", _rich_field_html(disclaimers, "acknowledgments")),
            ("Author contributions", credit_html),
            ("Conflict of interest", _rich_field_html(disclaimers, "conflict_of_interest")),
        ]:
            if d_html.strip():
                disc_cards.append(f'<div class="disc-card"><h4>{d_title}</h4><p>{d_html}</p></div>')

        if add_info_html.strip() or add_photos_block:
            add_p = f"<p>{add_info_html}</p>" if add_info_html.strip() else ""
            disc_cards.append(f'<div class="disc-card"><h4>Additional information</h4>{add_p}{add_photos_block}</div>')

        if disc_cards:
            toc_links.append('<a href="#sec-disclaimers" class="toc-l1">Declarations</a>')

        if ref_items_html:
            toc_links.append('<a href="#sec-references" class="toc-l1">References</a>')

        # 7. Front matter
        title_html = _rich_field_html(meta, "title") or _html.escape(title_plain)
        abs_html = _rich_field_html(front_matter, "abstract")
        kw_html = _rich_field_html(front_matter, "keywords")
        fund_html = _rich_field_html(front_matter, "funding") or "None."

        ava_raw = str(meta.get("available_online") or meta.get("available_date") or "").strip()
        if ava_raw:
            try:
                copyright_year = datetime.date.fromisoformat(ava_raw).year
            except Exception:
                copyright_year = datetime.date.today().year
        else:
            copyright_year = meta.get("year", "2026")

        kf_lis = []
        raw_kfs = front_matter.get("key_findings", [])
        typ_kfs = front_matter.get("key_findings_typst", [])
        ref_kfs = front_matter.get("_key_findings_raw_ref", [])
        for i, kf in enumerate(raw_kfs):
            if not str(kf).strip():
                continue
            if i < len(typ_kfs) and i < len(ref_kfs) and ref_kfs[i] == kf and typ_kfs[i]:
                kf_h = _typst_inline_to_html(typ_kfs[i], inline_maths=front_matter.get('key_findings_inline_maths')).rstrip()
            else:
                kf_h = _html.escape(str(kf).strip())
            if kf_h and re.sub(r"<[^>]+>$", "", kf_h)[-1:] not in ".!?…:":
                kf_h += "."
            kf_lis.append(f"<li>{kf_h}</li>")

        kf_block = f'<div class="kf-box"><h3>Key findings</h3><ul>{"".join(kf_lis)}</ul></div>' if kf_lis else ""
        toc_html = "".join(toc_links)

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_html.escape(title_plain)} — Chimica Techno Acta</title>
{"".join(scholar_metas)}
<style>
#cta-article-layout {{
  --primary: {primary};
  --accent: {accent};
  --bg-tint: {bg_tint};
  --text: #1f2937;
  --muted: #5b6472;
  font-family: Georgia, "Liberation Serif", serif;
  font-size: 16px;
  color: var(--text);
  background: #f8f9fb;
  line-height: 1.65;
  width: 100%;
  max-width: 980px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 24px 20px;
}}
#cta-article-layout, #cta-article-layout * {{ box-sizing: border-box; }}
#cta-article-layout .toc-box {{ background: #fff; border: 1px solid #e5e7eb; border-top: 4px solid var(--primary); border-radius: 10px; padding: 16px 20px; font-family: "Segoe UI", sans-serif; }}
#cta-article-layout .toc-box h3 {{ margin: 0 0 10px; font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: var(--primary); }}
#cta-article-layout .toc-list {{ display: flex; flex-wrap: wrap; gap: 6px 18px; }}
#cta-article-layout .toc-box a {{ text-decoration: none; color: var(--text); font-size: 13px; padding: 3px 0; border-radius: 4px; }}
#cta-article-layout .toc-box a:hover {{ color: var(--primary); text-decoration: underline; }}
#cta-article-layout .toc-box a.toc-l1 {{ font-weight: 600; }}
#cta-article-layout .toc-box a.toc-l2 {{ color: var(--muted); }}
#cta-article-layout .toc-box a.toc-l3 {{ font-size: 12px; color: var(--muted); }}
#cta-article-layout .article-main {{ width: 100%; background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 32px 36px; box-shadow: 0 4px 20px rgba(0,0,0,.04); }}
#cta-article-layout math {{ font-size: 1.05em; }}
#cta-article-layout .math-inline math {{ vertical-align: middle; }}
#cta-article-layout .math-fallback {{ font-family: monospace; color: #b91c1c; }}
#cta-article-layout sub, #cta-article-layout sup {{ font-size: 0.75em; line-height: 0; position: relative; vertical-align: baseline; }}
#cta-article-layout sup {{ top: -0.45em; }}
#cta-article-layout sub {{ bottom: -0.25em; }}
#cta-article-layout h1.article-title {{ font-family: Georgia, "Liberation Serif", serif; font-size: 28px; font-weight: 700; line-height: 1.25; text-transform: none; color: var(--primary); margin: 0 0 14px; }}
#cta-article-layout .authors-list {{ font-size: 15.5px; margin-bottom: 12px; }}
#cta-article-layout .author-item {{ display: inline-block; margin-right: 10px; font-weight: 600; }}
#cta-article-layout .orcid-badge, #cta-article-layout .ror-badge {{ display: inline-block; font-family: "Segoe UI", sans-serif; font-size: 10px; font-weight: 700; padding: 0 4px; border-radius: 3px; text-decoration: none; vertical-align: middle; }}
#cta-article-layout .orcid-badge {{ background: #a6ce39; color: #fff; }}
#cta-article-layout .ror-badge {{ background: #53baa1; color: #fff; }}
#cta-article-layout .affiliations {{ list-style: none; padding: 0; margin: 0 0 20px; font-size: 13px; color: var(--muted); font-family: "Segoe UI", sans-serif; }}
#cta-article-layout .affiliations li {{ margin-bottom: 4px; }}
#cta-article-layout .front-grid {{ display: grid; grid-template-columns: 1fr; gap: 18px; margin-bottom: 26px; }}
#cta-article-layout .abstract-box {{ background: var(--bg-tint); border-left: 4px solid var(--primary); border-radius: 8px; padding: 18px 20px; }}
#cta-article-layout .abstract-box h2, #cta-article-layout .kf-box h3 {{ font-family: Georgia, "Liberation Serif", serif; margin: 0 0 8px; font-size: 17px; font-weight: 700; line-height: 1.3; text-transform: none; color: var(--primary); }}
#cta-article-layout .kf-box {{ margin-top: 14px; font-size: 14px; }}
#cta-article-layout .kf-box ul {{ margin: 6px 0 0; padding-left: 20px; }}
#cta-article-layout .meta-box {{ background: #fafafa; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px; font-family: "Segoe UI", sans-serif; font-size: 12.5px; }}
#cta-article-layout .meta-box h4 {{ margin: 10px 0 4px; font-size: 13px; font-weight: 700; text-transform: none; color: var(--primary); }}
#cta-article-layout .meta-box h4:first-child {{ margin-top: 0; }}
#cta-article-layout h2.sec-h1 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 20px; font-weight: 700; line-height: 1.3; text-transform: none; color: var(--primary); border-bottom: 2px solid var(--primary); padding-bottom: 4px; margin: 28px 0 12px; }}
#cta-article-layout h3.sec-h2 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 17px; font-weight: 700; line-height: 1.35; text-transform: none; color: var(--primary); border-bottom: 1px solid var(--accent); padding-bottom: 2px; margin: 22px 0 10px; }}
#cta-article-layout h4.sec-h3 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 15px; font-weight: 700; line-height: 1.35; text-transform: none; color: var(--primary); margin: 16px 0 8px; }}
#cta-article-layout p {{ text-align: justify; -webkit-hyphens: auto; hyphens: auto; margin: 0 0 12px; }}
#cta-article-layout .math-inline, #cta-article-layout .cit-wrap, #cta-article-layout .xref, #cta-article-layout sub, #cta-article-layout sup {{ -webkit-hyphens: none; hyphens: none; }}
#cta-article-layout a {{ color: var(--accent); }}
#cta-article-layout .xref, #cta-article-layout .cit-link {{ color: var(--primary); font-weight: 700; text-decoration: none; }}
#cta-article-layout .xref:hover, #cta-article-layout .cit-link:hover {{ text-decoration: underline; }}
#cta-article-layout .cit-link {{ position: relative; }}
#cta-article-layout .cit-link[data-tip]:hover::after {{ content: attr(data-tip); position: absolute; left: 50%; bottom: 130%; transform: translateX(-50%); width: 320px; max-width: 80vw; background: #1f2937; color: #fff; font-family: "Segoe UI", sans-serif; font-weight: 400; font-size: 12px; line-height: 1.4; padding: 8px 10px; border-radius: 6px; box-shadow: 0 6px 18px rgba(0,0,0,.22); z-index: 50; pointer-events: none; }}
#cta-article-layout .article-figure {{ margin: 22px 0; text-align: center; background: #fcfcfc; border: 1px solid #eceef2; border-radius: 8px; padding: 14px; }}
#cta-article-layout .article-figure img {{ max-width: 100%; height: auto; max-height: 620px; }}
#cta-article-layout .article-figure figcaption, #cta-article-layout .article-table-wrap figcaption {{ text-align: left; font-size: 13.5px; margin-top: 10px; color: #374151; }}
#cta-article-layout .cap-prefix {{ color: var(--primary); font-weight: 700; }}
#cta-article-layout .article-table-wrap {{ margin: 24px 0; }}
#cta-article-layout .table-scroll {{ overflow-x: auto; margin-top: 8px; }}
#cta-article-layout .article-table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }}
#cta-article-layout .article-table th, #cta-article-layout .article-table td {{ padding: 7px 10px; text-align: left; border-bottom: 1px solid #e5e7eb; vertical-align: top; }}
#cta-article-layout .article-table thead th {{ background: var(--bg-tint); color: var(--primary); border-top: 2px solid var(--primary); border-bottom: 1.5px solid var(--primary); }}
#cta-article-layout .article-table tbody {{ border-bottom: 2px solid var(--primary); }}
#cta-article-layout .article-table.zebra tbody tr:nth-child(even) {{ background: var(--bg-tint); }}
#cta-article-layout .tbl-footnote {{ font-size: 12.5px; color: var(--muted); margin-top: 6px; }}
#cta-article-layout .equation-row {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; margin: 16px 0; overflow-x: auto; }}
#cta-article-layout .eq-body {{ flex: 1; text-align: center; }}
#cta-article-layout .eq-body img {{ max-width: 100%; height: auto; }}
#cta-article-layout .eq-num {{ font-size: 14px; color: var(--muted); white-space: nowrap; }}
#cta-article-layout .disc-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; margin-top: 12px; }}
#cta-article-layout .disc-card {{ background: #fafafa; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 14px; font-size: 13px; }}
#cta-article-layout .disc-card h4 {{ margin: 0 0 6px; color: var(--primary); font-size: 14px; font-weight: 700; text-transform: none; }}
#cta-article-layout .footnotes-block {{ margin-top: 24px; padding-top: 14px; border-top: 1px solid #e5e7eb; font-size: 13px; color: var(--muted); }}
#cta-article-layout .refs-list {{ padding-left: 24px; font-size: 13.5px; }}
#cta-article-layout .refs-list li {{ margin-bottom: 7px; text-align: justify; -webkit-hyphens: auto; hyphens: auto; }}
#cta-article-layout .refs-list a {{ overflow-wrap: anywhere; }}
#cta-article-layout .ref-uncited {{ background: #fef08a; padding: 2px 6px; border-radius: 4px; }}
#cta-article-layout .license-note {{ font-size: 12px; color: var(--muted); margin-top: 12px; }}
#cta-article-layout .nowrap {{ white-space: nowrap; }}
#cta-article-layout .add-photos-wrap {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 8px; align-items: flex-start; }}
#cta-article-layout .add-photo-inline {{ width: 96px; height: auto; border-radius: 4px; }}
#cta-article-layout .add-photo-row {{ display: flex; gap: 10px; align-items: flex-start; width: 100%; }}
#cta-article-layout .add-photo-row img {{ width: 96px; height: auto; border-radius: 4px; flex-shrink: 0; }}
#cta-article-layout .add-photo-row p {{ margin: 0; flex: 1; }}
#cta-article-layout .publisher-disclaimer {{ margin-top: 24px; padding-top: 12px; border-top: 1px solid #d1d5db; font-size: 12.5px; line-height: 1.55; color: var(--muted); text-align: justify; -webkit-hyphens: auto; hyphens: auto; }}
#cta-article-layout .publisher-disclaimer strong {{ color: var(--primary); }}
@media (max-width: 900px) {{
  #cta-article-layout {{ padding: 16px 12px; }}
  #cta-article-layout .article-main {{ padding: 22px 18px; }}
}}
</style>
</head>
<body>
<div id="cta-article-layout" lang="en">
  <nav class="toc-box toc-top" aria-label="Contents top">
    <h3>Contents</h3>
    <div class="toc-list">{toc_html}</div>
  </nav>

  <main class="article-main">
    <h1 class="article-title">{title_html}</h1>
    <div class="authors-list">{", ".join(author_spans)}</div>
    <ul class="affiliations">{"".join(aff_lines)}</ul>

    <section class="front-grid" id="sec-abstract">
      <div>
        <div class="abstract-box">
          <h2>Abstract</h2>
          <p>{abs_html}</p>
          {kf_block}
        </div>
        <div class="license-note">
          © {_html.escape(str(copyright_year))}, the Authors. This article is published in open access under the terms and conditions of the Creative Commons Attribution (CC BY) license (<a href="http://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">http://creativecommons.org/licenses/by/4.0/</a>), which permits unrestricted reuse of the work in any medium provided the original work is properly cited.
        </div>
      </div>
      <div class="meta-box">
        <h4>Article history</h4>
        <div>Received: {_html.escape(_fmt_date(meta.get("received", "")))}</div>
        <div>Revised: {_html.escape(_fmt_date(meta.get("revised", "")))}</div>
        <div>Accepted: {_html.escape(_fmt_date(meta.get("accepted", "")))}</div>
        <div>Available online: {_html.escape(_fmt_date(meta.get("available_online", "")))}</div>
        <h4>Keywords</h4>
        <div>{kw_html}</div>
        <h4>Funding</h4>
        <div>{fund_html}</div>
      </div>
    </section>

    <article class="article-body">
      {"".join(body_parts)}
    </article>

    {f'<section id="sec-disclaimers"><h2 class="sec-h1">Declarations</h2><div class="disc-grid">{"".join(disc_cards)}</div></section>' if disc_cards else ""}
    {f'<section id="sec-references"><h2 class="sec-h1">References</h2><ol class="refs-list">{"".join(ref_items_html)}</ol></section>' if ref_items_html else ""}
    <div class="publisher-disclaimer">
      <strong>Disclaimer/Publisher’s Note:</strong> All statements, opinions, and data contained in this publication are solely those of the individual author(s) and contributor(s) and do not necessarily reflect those of <em>Chimica Techno Acta</em>, Ural Federal University, and/or the editor(s). Ural Federal University and/or the editor(s) disclaim any responsibility for any injury to people or property resulting from any ideas, methods, instructions, or products referred to in the content.
    </div>
  </main>

  <nav class="toc-box toc-bottom" aria-label="Contents bottom">
    <h3>Contents</h3>
    <div class="toc-list">{toc_html}</div>
  </nav>
</div>
</body>
</html>
"""
        html_doc = html_doc.replace("\x00", "").lstrip("\ufeff").lstrip()
        zf.writestr("index.html", html_doc.encode("utf-8"))

    return zip_buf.getvalue()
