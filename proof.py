import datetime
import os
import re
from typing import Any

import pandas as pd
from PIL import Image

try:
    import fitz
    HAS_PYMUPDF = True
except ImportError:
    HAS_PYMUPDF = False


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MONTHS_EN = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

SDG_NAMES = {
    "1": "No Poverty",
    "2": "Zero Hunger",
    "3": "Good Health and Well-being",
    "4": "Quality Education",
    "5": "Gender Equality",
    "6": "Clean Water and Sanitation",
    "7": "Affordable and Clean Energy",
    "8": "Decent Work and Economic Growth",
    "9": "Industry, Innovation and Infrastructure",
    "10": "Reduced Inequalities",
    "11": "Sustainable Cities and Communities",
    "12": "Responsible Consumption and Production",
    "13": "Climate Action",
    "14": "Life Below Water",
    "15": "Life on Land",
    "16": "Peace, Justice and Strong Institutions",
    "17": "Partnerships for the Goals",
}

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


def _find_balanced_bracket_end(text: str, open_bracket_idx: int) -> int:
    """Возвращает индекс сразу ПОСЛЕ парной ']' для '[' на позиции open_bracket_idx (или -1)."""
    if open_bracket_idx < 0 or open_bracket_idx >= len(text) or text[open_bracket_idx] != "[":
        return -1
    i = open_bracket_idx + 1
    n = len(text)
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
    return i if depth == 0 else -1


# ============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================

def _escape_typst(text: str) -> str:
    if not isinstance(text, str):
        return ""
    for ch in ("\\", "#", "$", "*", "_", "`", "<", ">", "@", "[", "]", "~", "{", "}"):
        text = text.replace(ch, "\\" + ch)
    return text.replace("//", r"\/\/")


def _fmt_date(iso_str: str) -> str:
    s = str(iso_str or "").strip()
    if not s:
        return "—"
    try:
        d = datetime.date.fromisoformat(s)
        return f"{MONTHS_EN[d.month]} {d.day}, {d.year}"
    except Exception:
        return s


def _resolve_asset(*rel_paths: str) -> str:
    for rel in rel_paths:
        abs_p = os.path.join(BASE_DIR, rel)
        if os.path.exists(abs_p) and os.path.getsize(abs_p) > 0:
            if abs_p.lower().endswith(".svg"):
                return rel.replace("\\", "/")
            try:
                with Image.open(abs_p) as im:
                    im.verify()
                return rel.replace("\\", "/")
            except Exception:
                continue
    return ""


def _author_display_name(author: dict) -> str:
    raw = (
        author.get("name")
        or author.get("full_name")
        or f"{author.get('first_name', '')} {author.get('middle_initial', '')} {author.get('last_name', '')}"
    )
    return re.sub(r"\s+", " ", str(raw)).strip()


def _render_rich_field(container: dict, key: str) -> str:
    raw_val = str(container.get(key, "") or "")
    ref_val = container.get(f"_{key}_raw_ref")
    typ_val = str(container.get(f"{key}_typst", "") or "")
    if typ_val and ref_val == raw_val:
        res = typ_val
    else:
        res = " \\\n".join(_escape_typst(ln) for ln in raw_val.splitlines())
    inl = container.get(f"{key}_inline_maths", [])
    if inl:
        for im in inl:
            ph = f"@@INLINEMATH_{im['idx']}@@"
            ltx = str(im.get("latex", "")).strip()
            if ltx:
                ltx_esc = ltx.replace(r"\rightleftharpoons", "⇌").replace("\\", "\\\\").replace('"', '\\"')
                res = res.replace(ph, f'#mi("{ltx_esc}");')
            else:
                res = res.replace(ph, "[MATH]")
    return res.strip()


def _build_how_to_cite_typst(meta: dict, authors: list[dict]) -> str:
    a_parts = []
    for a in authors:
        ln = str(a.get("last_name", "")).strip()
        fn = str(a.get("first_name", "")).strip()
        mi = str(a.get("middle_initial", "")).strip()
        inits = (fn[0].upper() if fn else "") + (mi[0].upper() if mi else "")
        if ln:
            a_parts.append(f"{ln} {inits}".strip())
        else:
            full = _author_display_name(a)
            if full:
                a_parts.append(full)
    authors_str = _escape_typst(", ".join(a_parts)) if a_parts else "Authors"
    title_typ = _render_rich_field(meta, "title") or _escape_typst("Title")
    year = _escape_typst(str(meta.get("year", "2026")))
    vol = _escape_typst(str(meta.get("vol", "14(1)")))
    issue = _escape_typst(str(meta.get("issue", "10434")))
    clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
    doi_esc = _escape_typst(clean_doi)
    return (
        f'{authors_str}. {title_typ}. #emph[Chim Techno Acta]. '
        f'{year};{vol}:{issue}. #link("https://doi.org/{clean_doi}")[doi:{doi_esc}]'
    )


# ============================================================================
# СБОР И УПОРЯДОЧИВАНИЕ AUTHOR QUERIES (AQ)
# ============================================================================

def parse_diagnostic_for_aq(msg: str) -> dict:
    """Переводит сообщение диагностики на английский и определяет точный Location и якорь в PDF."""
    s = str(msg or "").strip()

    m = re.match(r"^Не процитированы источники из списка References:\s*(.+)\.$", s)
    if m:
        nums = re.findall(r"\d+", m.group(1))
        first_n = nums[0] if nums else ""
        return {
            "text": f"Reference(s) {m.group(1)} are listed in the References section but are not cited in the text. Please indicate where they should be cited or confirm their removal.",
            "location": f"Ref. [{first_n}]" if first_n else "References",
            "target_type": "ref" if first_n else "general",
            "target_val": first_n,
        }

    m = re.match(r"^Нарушен последовательный порядок первого упоминания ссылок \(скачок на\):\s*(.+)\.$", s)
    if m:
        nums = re.findall(r"\d+", m.group(1))
        first_n = nums[0] if nums else ""
        return {
            "text": f"The sequential order of first citation is violated (jump at reference(s) {m.group(1)}). Please check the reference numbering.",
            "location": f"Ref. [{first_n}]" if first_n else "References",
            "target_type": "cit_jump" if first_n else "general",
            "target_val": first_n,
        }

    m = re.match(r"^Ссылки в тексте выходят за пределы списка References \((\d+)\):\s*(.+)\.$", s)
    if m:
        return {
            "text": f"In-text citation(s) {m.group(2)} exceed the total number of references ({m.group(1)}). Please provide the missing reference(s) or correct the citation.",
            "location": "References",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^(Figure|Scheme)\s+(\d+):\s+в тексте есть ссылка на панель \(([a-z])\), но в подписи она не найдена\.$", s)
    if m:
        kind = "fig" if m.group(1) == "Figure" else "sch"
        short_lbl = f"Fig. {m.group(2)}" if kind == "fig" else f"Scheme {m.group(2)}"
        return {
            "text": f"{m.group(1)} {m.group(2)}: panel ({m.group(3)}) is cited in the text, but its description is missing from the caption. Please update the caption.",
            "location": short_lbl,
            "target_type": kind,
            "target_val": m.group(2),
        }

    m = re.match(r"^(Figure|Scheme|Table)\s+(\d+)\s+(?:добавлена?|есть в документе), но (?:ни разу )?не упомянут[ао]? в тексте\.$", s)
    if m:
        kind_map = {"Figure": ("fig", "Fig."), "Scheme": ("sch", "Scheme"), "Table": ("tbl", "Table")}
        kind, pref = kind_map[m.group(1)]
        return {
            "text": f"{m.group(1)} {m.group(2)} is provided in the manuscript, but is not cited in the main text. Please indicate where it should be mentioned.",
            "location": f"{pref} {m.group(2)}",
            "target_type": kind,
            "target_val": m.group(2),
        }

    m = re.match(r"^В тексте есть ссылка на (Figure|Scheme|Table)\s+(\d+), но .+$", s)
    if m:
        pref = "Fig." if m.group(1) == "Figure" else m.group(1)
        return {
            "text": f"{m.group(1)} {m.group(2)} is cited in the text, but the corresponding file/table is missing. Please provide it.",
            "location": f"{pref} {m.group(2)}",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Упомянуто Equation \((.+)\), но уравнения с таким номером нет среди размеченных\.$", s)
    if m:
        return {
            "text": f"Equation ({m.group(1)}) is cited in the text, but no equation with this number was found. Please check equation numbering.",
            "location": f"Eq. ({m.group(1)})",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Пропущены сопроводительные (рисунки|схемы|таблицы):\s*(.+)\.$", s)
    if m:
        return {
            "text": f"The sequential numbering of Supplementary items is interrupted (missing: {m.group(2)}). Please check the Supplementary citations.",
            "location": "Suppl. Info",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Reference \[(\d+)\]:\s+неполные метаданные \((.+)\), оставлен исходный текст.+$", s)
    if m:
        return {
            "text": f"Reference [{m.group(1)}]: incomplete bibliographic metadata ({m.group(2)}). Please provide full bibliographic details (or DOI).",
            "location": f"Ref. [{m.group(1)}]",
            "target_type": "ref",
            "target_val": m.group(1),
        }

    m = re.match(r"^Reference \[(\d+)\]:\s+DOI не найден.+$", s)
    if m:
        return {
            "text": f"Reference [{m.group(1)}]: DOI could not be verified automatically. Please check the bibliographic details and provide a valid DOI if available.",
            "location": f"Ref. [{m.group(1)}]",
            "target_type": "ref",
            "target_val": m.group(1),
        }

    m = re.match(r"^Reference \[(\d+)\]:\s+дубликат ссылки \[(\d+)\]\.$", s)
    if m:
        return {
            "text": f"Reference [{m.group(1)}] appears to be a duplicate of Reference [{m.group(2)}]. Please check and confirm.",
            "location": f"Ref. [{m.group(1)}]",
            "target_type": "ref",
            "target_val": m.group(1),
        }

    m = re.match(r"^Reference \[(\d+)\]:\s+найдено библиографическим поиском Crossref.+$", s)
    if m:
        return {
            "text": f"Reference [{m.group(1)}]: bibliographic details were retrieved automatically via Crossref. Please verify that the reference is accurate.",
            "location": f"Ref. [{m.group(1)}]",
            "target_type": "ref",
            "target_val": m.group(1),
        }

    m = re.match(r"^Уравнение \((.+?)\)(?:\s+\[абзац #\d+\])?:?\s+(?:изображение|пустой текст|пустое или не распознано).+$", s)
    if m:
        return {
            "text": f"Equation ({m.group(1)}) could not be converted automatically or is missing. Please check and provide the correct equation.",
            "location": f"Eq. ({m.group(1)})",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Уравнение \((.+?)\):\s+указан (?:буквенный субиндекс|субиндекс|штрих).+отсутствует \((.+?)\)\.$", s)
    if m:
        return {
            "text": f"Equation ({m.group(1)}) uses a sub-index, but the paired Equation ({m.group(2)}) is missing. Please check equation numbering.",
            "location": f"Eq. ({m.group(1)})",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Пропущены базовые номера уравнений в последовательности:\s*(.+)\.$", s)
    if m:
        return {
            "text": f"Equation numbering sequence is interrupted (missing equation number(s): {m.group(1)}). Please check the numbering.",
            "location": "Equations",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Абзац #(\d+):\s+не распознаны строчные формулы \(№ (.+?)\).+$", s)
    if m:
        return {
            "text": f"Inline equation(s) {m.group(2)} in paragraph #{m.group(1)} could not be parsed automatically. Please verify the mathematical notation.",
            "location": "Inline math",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^(Figure|Scheme)\s+(\d+):\s+файл .+ не загружен.+$", s)
    if m:
        pref = "Fig." if m.group(1) == "Figure" else "Scheme"
        return {
            "text": f"{m.group(1)} {m.group(2)}: high-resolution image file is missing. Please provide the original figure file.",
            "location": f"{pref} {m.group(2)}",
            "target_type": "fig" if m.group(1) == "Figure" else "sch",
            "target_val": m.group(2),
        }

    m = re.match(r"^Пропущены упоминания схем в тексте:\s*(.+)\.$", s)
    if m:
        return {
            "text": f"Sequential citations of schemes are interrupted (missing: {m.group(1)}). Please check scheme numbering.",
            "location": "Schemes",
            "target_type": "general",
            "target_val": "",
        }

    m = re.match(r"^Упомянута Section ([\d.]+), но заголовок с таким номером не найден.+$", s)
    if m:
        return {
            "text": f"Section {m.group(1)} is cited in the text, but no matching section heading was found. Please check section numbering.",
            "location": f"Sec. {m.group(1)}",
            "target_type": "general",
            "target_val": "",
        }

    return {"text": s, "location": "General", "target_type": "general", "target_val": ""}


def collect_manual_aqs(
    meta: dict,
    front_matter: dict,
    parsed_blocks: list[dict],
    figures: list[dict],
    schemes: list[dict],
    tables: list[dict],
    disclaimers: dict,
) -> list[dict]:
    """Собирает все ручные комментарии #aq_mark из всех разделов рукописи."""
    sources: list[tuple[str, str]] = []
    sources.append(("Title", str(meta.get("title_typst", ""))))
    for k, lbl in (("abstract", "Abstract"), ("keywords", "Keywords"), ("funding", "Funding")):
        sources.append((lbl, str(front_matter.get(f"{k}_typst", ""))))
    for i, t in enumerate(front_matter.get("key_findings_typst", [])):
        sources.append((f"Key finding {i + 1}", str(t)))
    for b in parsed_blocks:
        sources.append((f"{b.get('role', 'Block')} #{b.get('id', '')}", str(b.get("typst_text", ""))))
    for i, f in enumerate(figures):
        sources.append((f"Fig. {i + 1}", str(f.get("caption_typst", ""))))
    for i, s in enumerate(schemes):
        sources.append((f"Scheme {i + 1}", str(s.get("caption_typst", ""))))
    for i, t in enumerate(tables):
        sources.append((f"Table {i + 1}", str(t.get("caption_typst", ""))))
        sources.append((f"Table {i + 1} fn", str(t.get("footnote_typst", ""))))
        for row in t.get("rows", []):
            for cell in row:
                sources.append((f"Table {i + 1}", str(cell)))
    for k in ("supplementary", "data_availability", "acknowledgments", "conflict_of_interest", "additional_info"):
        sources.append((k, str(disclaimers.get(f"{k}_typst", ""))))

    found = []
    for loc_hint, txt in sources:
        if "#aq_mark([" not in txt:
            continue
        for _, _, body_raw, comm_esc in _iter_aq_marks(txt):
            snip = re.sub(r"#(?:strong|emph|underline|strike)\[([^\[\]]*)\]", r"\1", body_raw)
            snip = re.sub(r'#(?:sub|super)\("([^"]*)"\);?', r"\1", snip)
            snip = re.sub(r"\\([#\$*_`<>@\[\]~{}])", r"\1", snip).strip()
            comm = comm_esc.replace(r"\\", "\\").replace(r'\"', '"').strip()
            found.append({"location": loc_hint, "snippet": snip, "comment": comm})
    return found


def build_unified_ordered_aqs(
    article_typ: str,
    auto_queries: list[dict],
    general_notes: str = "",
) -> tuple[str, list[dict]]:
    """
    Собирает все замечания в строгом порядке чтения статьи:
    - AQ1: обязательная проверка авторов/аффилиаций/ORCID (у строки авторов на стр. 1);
    - AQ2..AQN: ручные #aq_mark и автоматические проверки, отсортированные по позиции в статье;
    - в конце: нелокализованные авто-замечания и дополнительные общие заметки.
    """
    unified: list[dict] = [
        {
            "aq_num": 1,
            "kind": "mandatory_authors",
            "location": "Authors (p. 1)",
            "anchor": "aq-authors",
            "text": (
                "Have all author names, affiliations, and ORCID iDs been spelled and formatted correctly? "
                "Names will be indexed and cited as shown on the proof (see Researcher Information on page ii), "
                "so these must be accurate."
            ),
            "snippet": "",
        }
    ]

    events: list[dict] = []

    for start, end, body_raw, comm_esc in _iter_aq_marks(article_typ):
        snip = re.sub(r"#(?:strong|emph|underline|strike)\[([^\[\]]*)\]", r"\1", body_raw)
        snip = re.sub(r'#(?:sub|super)\("([^"]*)"\);?', r"\1", snip)
        snip = re.sub(r"\\([#\$*_`<>@\[\]~{}])", r"\1", snip).strip()
        comm = comm_esc.replace(r"\\", "\\").replace(r'\"', '"').strip()
        events.append({
            "pos": start,
            "end": end,
            "kind": "manual",
            "body_raw": body_raw,
            "snippet": snip,
            "text": comm,
        })

    unlocated_auto: list[dict] = []
    for q in auto_queries:
        q_txt = str(q.get("text", "")).strip()
        if not q_txt:
            continue
        t_type = q.get("target_type", "general")
        t_val = str(q.get("target_val", "")).strip()
        found_pos = None
        insert_pos = None
        anchor = ""

        if t_type == "cit_jump" and t_val:
            prefix = f"#link(<ref-{t_val}>)["
            idx = article_typ.find(prefix)
            if idx != -1:
                end_idx = _find_balanced_bracket_end(article_typ, idx + len(prefix) - 1)
                if end_idx != -1:
                    found_pos = idx
                    insert_pos = end_idx
        elif t_type == "fig" and t_val:
            marker = f"[Figure {t_val} •]"
            idx = article_typ.find(marker)
            if idx != -1:
                found_pos = idx
                insert_pos = idx + len(marker)
                anchor = f"fig-{t_val}"
        elif t_type == "sch" and t_val:
            marker = f"[Scheme {t_val} •]"
            idx = article_typ.find(marker)
            if idx != -1:
                found_pos = idx
                insert_pos = idx + len(marker)
                anchor = f"sch-{t_val}"
        elif t_type == "tbl" and t_val:
            marker = f"[Table {t_val} •]"
            idx = article_typ.find(marker)
            if idx != -1:
                found_pos = idx
                insert_pos = idx + len(marker)
                anchor = f"tbl-{t_val}"
        elif t_type == "ref" and t_val:
            inline_marker = f"]])] <ref-{t_val}>"
            idx = article_typ.find(inline_marker)
            if idx != -1:
                found_pos = idx
                insert_pos = idx
                anchor = f"ref-{t_val}"
            else:
                marker = f"] <ref-{t_val}>"
                idx = article_typ.find(marker)
                if idx != -1:
                    found_pos = idx
                    insert_pos = idx
                    anchor = f"ref-{t_val}"

        if found_pos is not None:
            events.append({
                "pos": found_pos,
                "insert_pos": insert_pos,
                "kind": "auto",
                "target_type": t_type,
                "location": q.get("location", "General"),
                "anchor": anchor,
                "text": q_txt,
            })
        else:
            unlocated_auto.append(q)

    events.sort(key=lambda e: e["pos"])

    for offset, ev in enumerate(events, start=2):
        ev["aq_num"] = offset
        if ev["kind"] == "manual":
            ev["anchor"] = f"aq-in-{offset}"
            unified.append({
                "aq_num": offset,
                "kind": "manual",
                "location": "dynamic_page",
                "anchor": f"aq-in-{offset}",
                "text": ev["text"],
                "snippet": ev["snippet"],
            })
        else:
            if ev["target_type"] == "cit_jump":
                ev["anchor"] = f"aq-auto-{offset}"
            unified.append({
                "aq_num": offset,
                "kind": "auto",
                "location": ev["location"],
                "anchor": ev["anchor"],
                "text": ev["text"],
                "snippet": "",
            })

    cur_typ = article_typ
    for ev in sorted(events, key=lambda e: e["pos"], reverse=True):
        n = ev["aq_num"]
        if ev["kind"] == "manual":
            repl = f'#aq_mark_num({n}, [{ev["body_raw"]}]);'
            cur_typ = cur_typ[: ev["pos"]] + repl + cur_typ[ev["end"] :]
        else:
            ins = ev["insert_pos"]
            if ev["target_type"] == "cit_jump":
                badge = f'#aq_auto_badge({n});[#metadata({n}) <aq-auto-{n}>]'
            elif ev["target_type"] == "ref":
                badge = f' #aq_auto_badge({n});'
            else:
                badge = f'#aq_auto_badge({n});'
            cur_typ = cur_typ[:ins] + badge + cur_typ[ins:]

    next_n = len(unified) + 1
    for q in unlocated_auto:
        unified.append({
            "aq_num": next_n,
            "kind": "auto",
            "location": q.get("location", "General"),
            "anchor": "",
            "text": str(q.get("text", "")).strip(),
            "snippet": "",
        })
        next_n += 1

    for line in str(general_notes or "").splitlines():
        if not line.strip():
            continue
        unified.append({
            "aq_num": next_n,
            "kind": "general",
            "location": "General",
            "anchor": "",
            "text": line.strip(),
            "snippet": "",
        })
        next_n += 1

    return cur_typ, unified


# ============================================================================
# ГЕНЕРАЦИЯ ВВОДНЫХ СТРАНИЦ AUTHOR PROOF (i, ii, iii)
# ============================================================================

def render_typst_proof_cover_pages(
    theme: dict,
    meta: dict,
    front_matter: dict,
    authors: list[dict],
    affiliations_df: Any,
    disclaimers: dict,
    unified_aqs: list[dict],
) -> str:
    """
    Генерирует вводные страницы Author Proof (римская нумерация i, ii, iii):
      - Стр. i:   Шапка, карточка статьи, правила проверки гранки и чек-лист (без GA и без дедлайна).
      - Стр. ii:  Researcher Information (таблица для индексации), аффилиации, Funding & Acknowledgments, метаданные.
      - Стр. iii: How to cite, легенда обозначений и таблица Queries for the attention of the authors.
    """
    primary = theme.get("primary_color", "#6B1D1D")
    hdr_col = theme.get("header_text_color", primary)
    bg_tint = theme.get("bg_tint_color", "#F7EFEF")

    logo_path = _resolve_asset("assets/logo_cta.png", "assets/logo.png")
    logo_el = (
        f'#image("{logo_path}", height: 1.0cm)'
        if logo_path
        else f'#text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Chimica Techno Acta]'
    )

    title_typ = _render_rich_field(meta, "title") or _escape_typst("Title of this manuscript")
    author_names = ", ".join(
        _escape_typst(_author_display_name(a))
        for a in authors
        if _author_display_name(a)
    )
    art_type = _escape_typst(str(meta.get("article_type", "ARTICLE")).upper())
    year = _escape_typst(str(meta.get("year", "2026")))
    vol = _escape_typst(str(meta.get("vol", "14(1)")))
    issue = _escape_typst(str(meta.get("issue", "10434")))
    clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
    doi_esc = _escape_typst(clean_doi)
    today_str = _escape_typst(_fmt_date(datetime.date.today().isoformat()))

    # --- Таблица Researcher Information (Стр. ii) ---
    affiliations = (
        affiliations_df.to_dict(orient="records")
        if isinstance(affiliations_df, pd.DataFrame)
        else list(affiliations_df or [])
    )

    researcher_rows = []
    for a in authors:
        fn = str(a.get("first_name", "")).strip()
        mi = str(a.get("middle_initial", "")).strip()
        ln = str(a.get("last_name", "")).strip()
        given_mid = _escape_typst(f"{fn} {mi}".strip()) if (fn or mi) else "—"
        family = _escape_typst(ln) if ln else _escape_typst(_author_display_name(a) or "—")

        aff_letters = "".join(str(x).strip() for x in (a.get("affil_letters") or []) if str(x).strip())
        is_corr = bool(a.get("is_corr", False))
        aff_str = _escape_typst(f"{aff_letters}*" if (aff_letters and is_corr) else ("*" if is_corr else aff_letters or "—"))

        orcid_raw = re.sub(r"^https?://orcid\.org/", "", str(a.get("orcid", "")).strip(), flags=re.IGNORECASE)
        orcid_cell = (
            f'#link("https://orcid.org/{orcid_raw}")[{_escape_typst(orcid_raw)}]'
            if orcid_raw
            else "—"
        )

        emails = [str(a.get(k, "")).strip() for k in ("email_1", "email_2") if str(a.get(k, "")).strip()]
        email_cell = ", ".join(f'#link("mailto:{e}")[{_escape_typst(e)}]' for e in emails) if emails else "—"

        researcher_rows.append(f"[{given_mid}], [{family}], [{aff_str}], [{orcid_cell}], [{email_cell}]")

    if not researcher_rows:
        researcher_rows.append("[—], [—], [—], [—], [—]")
    researcher_rows_str = ",\n    ".join(researcher_rows)

    aff_list_items = []
    for aff in affiliations:
        ltr = _escape_typst(str(aff.get("letter", "")).strip())
        txt = _escape_typst(str(aff.get("text", "")).strip())
        ror = str(aff.get("colab_url") or aff.get("ror") or "").strip()
        ror_str = ""
        if ror:
            ror_url = ror if ror.startswith("http") else f"https://ror.org/{ror}"
            ror_str = f' (#link("{ror_url}")[ROR])'
        if ltr and txt:
            aff_list_items.append(f"*{ltr}:* {txt}{ror_str}")
    aff_block_typ = " \\\n".join(aff_list_items) if aff_list_items else "No affiliations specified."

    # --- Funding, Acknowledgments и метаданные (Стр. ii) ---
    funding_typ = _render_rich_field(front_matter, "funding") or "None."
    ack_typ = _render_rich_field(disclaimers, "acknowledgments") or "None."
    kw_typ = _render_rich_field(front_matter, "keywords") or "—"

    rec_d = _escape_typst(_fmt_date(meta.get("received", "")))
    rev_d = _escape_typst(_fmt_date(meta.get("revised", "")))
    acc_d = _escape_typst(_fmt_date(meta.get("accepted", "")))
    ava_d = _escape_typst(_fmt_date(meta.get("available_online", "")))

    sdg_num = str(meta.get("sdg_number", "")).strip()
    sdg_label = f"SDG {sdg_num} — {SDG_NAMES[sdg_num]}" if sdg_num in SDG_NAMES else (f"SDG {sdg_num}" if sdg_num else "—")
    supp_flag = "Yes" if meta.get("has_supp") else "No"
    peer_flag = "Yes" if meta.get("has_peer_review") else "No"

    # --- How to cite и таблица Queries (Стр. iii) ---
    how_to_cite_typ = _build_how_to_cite_typst(meta, authors)

    rows_typ = []
    for item in unified_aqs:
        n = item["aq_num"]
        anc = item.get("anchor", "")
        txt_esc = _escape_typst(item.get("text", ""))
        snip = item.get("snippet", "")
        if snip:
            snip_esc = _escape_typst(snip[:110] + ("…" if len(snip) > 110 else ""))
            details_cell = f'[{txt_esc} \\ #text(size: 7.5pt, fill: rgb("#555555"))[#emph[Context: "{snip_esc}"]]]'
        else:
            details_cell = f"[{txt_esc}]"

        if item.get("location") == "dynamic_page" and anc:
            loc_cell = (
                f'[#link(<{anc}>)[#context {{ let q = query(<{anc}>); '
                f'if q.len() > 0 {{ "p. " + str(counter(page).at(q.first().location()).first()) }} else {{ "Text" }} }}]]'
            )
        elif anc:
            loc_cell = f'[#link(<{anc}>)[{_escape_typst(item.get("location", "General"))}]]'
        else:
            loc_cell = f'[{_escape_typst(item.get("location", "General"))}]'

        if anc:
            id_cell = f'[#link(<{anc}>)[#text(fill: rgb("{primary}"), weight: "bold")[AQ{n}]] <aq-row-{n}>]'
        else:
            id_cell = f'[#text(fill: rgb("{primary}"), weight: "bold")[AQ{n}] <aq-row-{n}>]'

        remarks_cell = (
            f'[#block(width: 100%, height: 1.35cm, stroke: 0.4pt + rgb("#cbd5e1"), radius: 2pt, fill: white)['
            f'#place(top + left)[#text(size: 1pt, fill: white)[AQFS_{n}_X]]'
            f'#place(bottom + right)[#text(size: 1pt, fill: white)[AQFE_{n}_X]]'
            f']]'
        )
        rows_typ.append(f'{id_cell}, {loc_cell}, {details_cell}, {remarks_cell}')

    if not rows_typ:
        fallback_cell = (
            '[#block(width: 100%, height: 1.35cm, stroke: 0.4pt + rgb("#cbd5e1"), radius: 2pt, fill: white)['
            '#place(top + left)[#text(size: 1pt, fill: white)[AQFS_0_X]]'
            '#place(bottom + right)[#text(size: 1pt, fill: white)[AQFE_0_X]]'
            ']]'
        )
        rows_typ.append(
            f'[—], [—], [No specific queries were raised. Please review the entire proof carefully for accuracy.], {fallback_cell}'
        )

    table_rows_str = ",\n    ".join(rows_typ)

    return f'''
#page(
  header: none,
  footer: context {{
    set text(size: 8pt, fill: rgb("{hdr_col}"), hyphenate: false)
    grid(
      columns: (1fr, auto),
      align: (left, right),
      [Chimica Techno Acta · Author Proof (No. {issue})],
      [Proof Sheet — Page #counter(page).display("i")]
    )
  }},
)[
  #set par.line(numbering: none)
  #set text(size: 9pt, fill: rgb("#1f2937"), hyphenate: false)
  #set par(justify: false, leading: 0.52em)

  // ===================== PAGE i: INSTRUCTIONS & GUIDELINES =====================
  #block(width: 100%, fill: rgb("{primary}"), inset: (x: 12pt, y: 9pt), radius: 4pt)[
    #grid(
      columns: (auto, 1fr),
      align: (left + horizon, right + horizon),
      [#box(fill: white, inset: 4pt, radius: 3pt)[{logo_el}]],
      [
        #text(size: 13pt, weight: "bold", fill: white)[AUTHOR PROOF · FOR REVIEW ONLY] \\
        #text(size: 8.2pt, fill: rgb("{bg_tint}"))[{art_type} · {year}, vol. {vol}, No. {issue} · Generated: {today_str}]
      ]
    )
  ]
  #v(0.35cm)

  #block(width: 100%, fill: rgb("{bg_tint}"), stroke: (left: 3pt + rgb("{primary}")), inset: 10pt, radius: (right: 4pt))[
    #set par(justify: false, leading: 0.48em)
    #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[{title_typ}] \\
    #v(0.14cm)
    #text(size: 8.8pt)[*Authors:* {author_names}] \\
    #text(size: 8.2pt, fill: rgb("#444444"))[*DOI:* #link("https://doi.org/{clean_doi}")[{doi_esc}]]
  ]
  #v(0.45cm)

  #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Instructions for Proof Correction]
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.1pt + rgb("{primary}"))
  #v(0.2cm)

  Please check this proof carefully.

  #v(0.2cm)
  Please send your corrections either as a copy of this proof PDF with electronic comments/annotations attached or as a clearly structured list of corrections specifying exact *page and line numbers*. *Do not edit the text directly within the PDF or send a revised Word manuscript (.docx)*, as we will not be able to apply your corrections. Corrections at this stage should be minor and must not involve extensive rewriting.

  #v(0.2cm)
  *Proof corrections must be returned as a single consolidated set of corrections, approved by all co-authors.* No further changes can be made once your proof corrections have been submitted, as we publish accepted articles online promptly upon receiving your approval.

  #v(0.3cm)
  #block(width: 100%, fill: rgb("#fafafa"), stroke: 0.5pt + rgb("#d1d5db"), radius: 4pt, inset: 10pt)[
    #text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"))[Please ensure that:]
    #v(0.12cm)
    - The spelling and formatting of all author names, affiliations, and ORCID iDs are checked carefully (see the *Researcher Information* table on page ii). *Names will be indexed and cited exactly as shown on the proof, so these must be correct.*
    - All funding bodies and grant numbers have been acknowledged accurately in both the *Funding* block and the *Acknowledgments* section (see page ii).
    - All editorial queries (*AQ1, AQ2, ...*) listed on page iii are answered completely.
    - Any necessary attachments (such as updated high-resolution figures or Supplementary Information files) are provided along with your response.
  ]

  #v(0.3cm)
  Conversion errors can occasionally occur during typesetting. Therefore, please read the entire proof carefully, paying particular attention to *tables, equations, chemical formulas, numerical data, figures/schemes, and references*.

  #v(0.25cm)
  Please return your final corrections by replying to the proof notification email.

  #pagebreak()

  // ===================== PAGE ii: RESEARCHER & FUNDING INFO =====================
  #text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[Researcher Information]
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.1pt + rgb("{primary}"))
  #v(0.18cm)

  Please check that the researcher details in the table below are accurate, including the spelling and separation of each author's first (given), middle, and last (family) names. *Names will be indexed and cited in Scopus, Crossref, and OpenAlex as shown below, so these must be correct.* If any author's ORCID iD is missing or incorrect, please provide the valid identifier with your corrections.

  #v(0.25cm)
  #set text(size: 8.2pt)
  #table(
    columns: (3.3cm, 2.9cm, 1.2cm, 3.6cm, 1fr),
    align: left + top,
    stroke: 0.5pt + rgb("#d1d5db"),
    fill: (x, y) => if y == 0 {{ rgb("{bg_tint}") }} else {{ none }},
    inset: (x: 5pt, y: 5pt),
    table.hline(stroke: 1.2pt + rgb("{primary}")),
    [*First & middle name(s)*], [*Last (family) name*], [*Affil.*], [*ORCID iD*], [*Corresponding email*],
    table.hline(stroke: 0.8pt + rgb("{primary}")),
    {researcher_rows_str},
    table.hline(stroke: 1.2pt + rgb("{primary}")),
  )
  #v(0.15cm)
  #text(size: 7.8pt, fill: rgb("#374151"))[
    *Affiliations:* \\
    {aff_block_typ}
  ]

  #v(0.5cm)
  #set text(size: 9pt)
  #text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[Funding & Acknowledgments Information]
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.1pt + rgb("{primary}"))
  #v(0.18cm)

  Providing accurate funding details ensures compliance with funder reporting mandates and enables proper indexing in the Crossref Funder Registry. Please verify the funding and acknowledgment statements below:

  #v(0.2cm)
  #block(width: 100%, fill: rgb("{bg_tint}"), stroke: (left: 2.5pt + rgb("{primary}")), inset: 9pt, radius: (right: 3pt))[
    #set text(size: 8.4pt)
    #set par(justify: true, leading: 0.48em)
    #text(weight: "bold", fill: rgb("{primary}"))[Funding:] {funding_typ}
    #v(0.18cm)
    #text(weight: "bold", fill: rgb("{primary}"))[Acknowledgments:] {ack_typ}
  ]

  #v(0.45cm)
  #set text(size: 9pt)
  #text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[Article Metadata Summary]
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.1pt + rgb("{primary}"))
  #v(0.18cm)

  #set text(size: 8.2pt)
  #table(
    columns: (3.8cm, 1fr),
    align: left + top,
    stroke: 0.45pt + rgb("#e5e7eb"),
    fill: (x, y) => if x == 0 {{ rgb("#fafafa") }} else {{ none }},
    inset: (x: 6pt, y: 4.5pt),
    table.hline(stroke: 1.0pt + rgb("{primary}")),
    [*Article history*], [Received: {rec_d}  •  Revised: {rev_d}  •  Accepted: {acc_d}  •  Available online: {ava_d}],
    [*Keywords*], [{kw_typ}],
    [*SDG classification*], [{_escape_typst(sdg_label)}],
    [*Supplementary / Peer review*], [Supplementary materials: {supp_flag}  •  Transparent peer-review: {peer_flag}],
    table.hline(stroke: 1.0pt + rgb("{primary}")),
  )

  #pagebreak()

  // ===================== PAGE iii: AUTHOR QUERIES (AQ) =====================
  #set text(size: 9pt)
  #text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[Queries for the Attention of the Authors] <aq-table>
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.1pt + rgb("{primary}"))
  #v(0.2cm)

  #block(width: 100%, fill: rgb("#fafafa"), stroke: 0.5pt + rgb("#d1d5db"), radius: 4pt, inset: 8pt)[
    #set text(size: 8.2pt)
    #set par(justify: false, leading: 0.46em)
    #text(weight: "bold", fill: rgb("{primary}"))[How to cite this article:] \\
    {how_to_cite_typ}
  ]

  #v(0.22cm)
  #text(size: 8.5pt)[
    Editorial queries are marked directly on the proof like this #box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 3pt, y: 1pt), radius: 2pt)[#text(size: 7pt, fill: rgb("#DC2626"), weight: "bold")[AQ1]], #box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 3pt, y: 1pt), radius: 2pt)[#text(size: 7pt, fill: rgb("#DC2626"), weight: "bold")[AQ2]], etc. (clicking a badge jumps between the table and the text), and line numbers are shown in the margins (#text(fill: rgb("{hdr_col}"))[1, 2, 3, ...]) for easy reference. You can type your responses directly into the interactive *Author Remarks* fields below and save the PDF.
  ]

  #v(0.28cm)
  #set text(size: 8.3pt, hyphenate: false)
  #set par(justify: false, leading: 0.45em)
  #table(
    columns: (1.25cm, 1.9cm, 1fr, 5.0cm),
    align: left + top,
    stroke: 0.5pt + rgb("#d1d5db"),
    fill: (x, y) => if y == 0 {{ rgb("{bg_tint}") }} else {{ none }},
    inset: (x: 5pt, y: 5pt),
    table.header(
      repeat: true,
      table.hline(stroke: 1.2pt + rgb("{primary}")),
      [*Query*], [*Location*], [*Details*], [*Author Remarks*],
      table.hline(stroke: 0.8pt + rgb("{primary}")),
    ),
    {table_rows_str},
    table.hline(stroke: 1.2pt + rgb("{primary}")),
  )
]
#counter(page).update(1)
#set par.line(numbering: n => text(size: 6.5pt, fill: rgb("{hdr_col}"))[#n], number-clearance: 6pt)
'''

def inject_proof_form_fields(pdf_bytes: bytes) -> bytes:
    """
    Находит маркеры AQFS_N_X / AQFE_N_X в скомпилированном Author Proof PDF
    и добавляет поверх них интерактивные многострочные поля AcroForm (Author Remarks).
    """
    if not HAS_PYMUPDF or not pdf_bytes:
        return pdf_bytes

    multiline_flag = getattr(fitz, "PDF_TX_FIELD_IS_MULTILINE", 4096)
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    added_any = False

    try:
        for page in doc:
            page_text = page.get_text("text")
            if "AQFS_" not in page_text:
                continue

            seen_nums = list(dict.fromkeys(re.findall(r"AQFS_(\d+)_X", page_text)))
            for num_str in seen_nums:
                starts = page.search_for(f"AQFS_{num_str}_X")
                ends = page.search_for(f"AQFE_{num_str}_X")
                if not starts or not ends:
                    continue

                rect = fitz.Rect(
                    starts[0].x0 + 0.5,
                    starts[0].y0 + 0.5,
                    ends[0].x1 - 0.5,
                    ends[0].y1 - 0.5,
                )
                if rect.width < 20 or rect.height < 10:
                    continue

                widget = fitz.Widget()
                widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
                widget.field_name = (
                    "General_Author_Remarks"
                    if num_str == "0"
                    else f"AQ{num_str}_Author_Remarks"
                )
                widget.field_label = (
                    "General author remarks"
                    if num_str == "0"
                    else f"Author response to AQ{num_str}"
                )
                widget.rect = rect
                widget.text_font = "Helv"
                widget.text_fontsize = 8.5
                widget.text_color = (0.12, 0.16, 0.22)
                widget.fill_color = (0.985, 0.992, 1.0)
                widget.border_color = (0.58, 0.64, 0.72)
                widget.border_width = 0.5
                widget.field_flags = multiline_flag
                page.add_widget(widget)
                added_any = True

        if not added_any:
            return pdf_bytes
        return doc.tobytes(garbage=4, deflate=True)
    finally:
        doc.close()
