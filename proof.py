import datetime
import difflib
import html as _html
import os
import re
from typing import Any

import pandas as pd
from PIL import Image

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

_AQ_MARK_RE = re.compile(r'#aq_mark\(\[(.*?)\],\s*"((?:\\.|[^"\\])*)"\);?', re.DOTALL)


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
        if "#aq_mark(" not in txt:
            continue
        for match in _AQ_MARK_RE.finditer(txt):
            snip = re.sub(r"#(?:strong|emph|underline|strike)\[([^\[\]]*)\]", r"\1", match.group(1))
            snip = re.sub(r'#(?:sub|super)\("([^"]*)"\);?', r"\1", snip)
            snip = re.sub(r"\\([#\$*_`<>@\[\]~{}])", r"\1", snip).strip()
            comm = match.group(2).replace(r"\\", "\\").replace(r'\"', '"').strip()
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

    for m in _AQ_MARK_RE.finditer(article_typ):
        snip = re.sub(r"#(?:strong|emph|underline|strike)\[([^\[\]]*)\]", r"\1", m.group(1))
        snip = re.sub(r'#(?:sub|super)\("([^"]*)"\);?', r"\1", snip)
        snip = re.sub(r"\\([#\$*_`<>@\[\]~{}])", r"\1", snip).strip()
        comm = m.group(2).replace(r"\\", "\\").replace(r'\"', '"').strip()
        events.append({
            "pos": m.start(),
            "end": m.end(),
            "kind": "manual",
            "body_raw": m.group(1),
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
            m = re.search(rf"(#link\(<ref-{re.escape(t_val)}>\)\[[^\]]*\])", article_typ)
            if m:
                found_pos = m.start()
                insert_pos = m.end()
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

        rows_typ.append(f'{id_cell}, {loc_cell}, {details_cell}, [#box(width: 100%, height: 1.15cm)[]]')

    if not rows_typ:
        rows_typ.append(
            '[—], [—], [No specific queries were raised. Please review the entire proof carefully for accuracy.], [#box(width: 100%, height: 1.15cm)[]]'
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
    Editorial queries are marked directly on the proof like this #box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 3pt, y: 1pt), radius: 2pt)[#text(size: 7pt, fill: rgb("#DC2626"), weight: "bold")[AQ1]], #box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 3pt, y: 1pt), radius: 2pt)[#text(size: 7pt, fill: rgb("#DC2626"), weight: "bold")[AQ2]], etc. (clicking a badge jumps between the table and the text), and line numbers are shown in the margins (#text(fill: rgb("{hdr_col}"))[1, 2, 3, ...]) for easy reference. Please ensure that all queries below are answered when returning your proof corrections.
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


# ============================================================================
# ЦВЕТОВАЯ КОДИРОВКА ИЗМЕНЕНИЙ ДЛЯ СКВОЗНОЙ КОРРЕКТУРЫ (ВКЛАДКА 7)
# ============================================================================

_PLAIN_TOKEN_RE = re.compile(r"\s+|[A-Za-zА-Яа-яЁё]+|\d+|[^\w\s]+")


def get_proof_diff_css() -> str:
    """Возвращает CSS-стили для 4-цветной подсветки правок на вкладке 7."""
    return """
<style>
.pv-diff-del {
    background: #fee2e2;
    color: #b91c1c;
    text-decoration: line-through;
    padding: 0 2px;
    border-radius: 2px;
}
.pv-diff-add {
    background: #dcfce7;
    color: #15803d;
    text-decoration: underline;
    text-decoration-color: #22c55e;
    padding: 0 2px;
    border-radius: 2px;
}
.pv-diff-fmt {
    background: #e0f2fe;
    color: #0369a1;
    border-bottom: 1.5px dashed #0284c7;
    padding: 0 2px;
    border-radius: 2px;
}
.pv-diff-aq {
    background: #fef08a;
    color: #1f2937;
    border-bottom: 1.5px solid #ca8a04;
    padding: 0 2px;
    border-radius: 2px;
}
.pv-diff-aq-tag {
    display: inline-block;
    background: #fef08a;
    color: #dc2626;
    border: 1px solid #dc2626;
    border-radius: 3px;
    font-size: 0.72em;
    font-weight: 700;
    padding: 0 3px;
    margin-left: 2px;
    vertical-align: super;
    line-height: 1.1;
}
.pv-math-atom {
    display: inline-block;
    font-family: "Cambria Math", "Times New Roman", serif;
    background: #f3f4f6;
    border: 1px solid #d1d5db;
    border-radius: 3px;
    padding: 0 4px;
    font-size: 0.94em;
}
.pv-diff-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    padding: 6px 10px;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    font-size: 13px;
    margin-bottom: 8px;
}
.pv-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 600;
    font-size: 12px;
}
.pv-pill-add { background: #dcfce7; color: #15803d; }
.pv-pill-del { background: #fee2e2; color: #b91c1c; }
.pv-pill-fmt { background: #e0f2fe; color: #0369a1; }
.pv-pill-aq  { background: #fef08a; color: #854d0e; border: 1px solid #eab308; }
</style>
"""


def capture_proof_baseline(
    meta: dict,
    front_matter: dict,
    parsed_blocks: list[dict],
    figures: list[dict],
    schemes: list[dict],
    tables: list[dict],
    disclaimers: dict,
) -> dict[str, str]:
    """Снимает снимок текущих Typst-текстов статьи как эталон для сравнения правок."""
    snap: dict[str, str] = {}
    snap["meta:title"] = str(meta.get("title_typst", "") or "")
    for k in ("abstract", "keywords", "funding"):
        snap[f"fm:{k}"] = str(front_matter.get(f"{k}_typst", "") or "")
    for i, t in enumerate(front_matter.get("key_findings_typst", [])):
        snap[f"fm:kf:{i}"] = str(t or "")
    for b in parsed_blocks:
        snap[f"blk:{b.get('id', '')}"] = str(b.get("typst_text", "") or "")
    for i, f in enumerate(figures):
        snap[f"fig:{i}:caption"] = str(f.get("caption_typst", "") or "")
    for i, s in enumerate(schemes):
        snap[f"sch:{i}:caption"] = str(s.get("caption_typst", "") or "")
    for i, t in enumerate(tables):
        snap[f"tbl:{i}:caption"] = str(t.get("caption_typst", "") or "")
        snap[f"tbl:{i}:footnote"] = str(t.get("footnote_typst", "") or "")

    for k in ("supplementary", "data_availability", "acknowledgments", "conflict_of_interest", "additional_info"):
        snap[f"disc:{k}"] = str(disclaimers.get(f"{k}_typst", "") or "")
    return snap


def _read_balanced(src: str, start: int, open_ch: str, close_ch: str) -> tuple[str, int]:
    """Читает содержимое в парных скобках [...] или (...), учитывая экранирование и вложенность."""
    if start >= len(src) or src[start] != open_ch:
        return "", start
    depth = 0
    i = start
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return src[start + 1 : i], i + 1
        i += 1
    return src[start + 1 :], n


def _read_quoted(src: str, start: int) -> tuple[str, int]:
    """Читает строку в двойных кавычках \"...\" с учётом экранирования."""
    if start >= len(src) or src[start] != '"':
        return "", start
    out = []
    i = start + 1
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\\" and i + 1 < n:
            out.append(src[i + 1])
            i += 2
            continue
        if ch == '"':
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), n


def _apply_fmt_html(inner_html: str, fmt_stack: tuple[str, ...]) -> str:
    res = inner_html
    for tag in reversed(fmt_stack):
        if tag == "b":
            res = f"<strong>{res}</strong>"
        elif tag == "i":
            res = f"<em>{res}</em>"
        elif tag == "u":
            res = f"<u>{res}</u>"
        elif tag == "s":
            res = f"<s>{res}</s>"
        elif tag == "sub":
            res = f"<sub>{res}</sub>"
        elif tag == "sup":
            res = f"<sup>{res}</sup>"
        elif tag.startswith("link:"):
            target = _html.escape(tag[5:], quote=True)
            res = f'<span style="color:#1d4ed8;text-decoration:underline;" title="Link: {target}">{res}</span>'
    return res


def _emit_plain_tokens(
    plain: str,
    fmt_stack: tuple[str, ...],
    aq_comment: str,
    aq_id: int,
    out: list[dict],
) -> None:
    if not plain:
        return
    for m in _PLAIN_TOKEN_RE.finditer(plain):
        tok_txt = m.group(0)
        if tok_txt.isspace():
            kind = "space"
            tok_html = " "
        elif tok_txt[0].isalnum():
            kind = "word"
            tok_html = _apply_fmt_html(_html.escape(tok_txt), fmt_stack)
        else:
            kind = "punct"
            tok_html = _apply_fmt_html(_html.escape(tok_txt), fmt_stack)
        out.append({
            "kind": kind,
            "text": " " if kind == "space" else tok_txt,
            "html": tok_html,
            "fmt": fmt_stack,
            "aq": aq_comment,
            "aq_id": aq_id,
        })


def _tokenize_typst(
    src: str,
    fmt_stack: tuple[str, ...] = (),
    aq_comment: str = "",
    aq_id: int = 0,
    aq_counter: list[int] | None = None,
) -> list[dict]:
    """Разбирает Typst-строку в поток токенов с сохранением форматирования, #mi(...) и #aq_mark(...)."""
    if aq_counter is None:
        aq_counter = [0]
    tokens: list[dict] = []
    buf: list[str] = []
    i = 0
    n = len(src)

    def _flush():
        if buf:
            _emit_plain_tokens("".join(buf), fmt_stack, aq_comment, aq_id, tokens)
            buf.clear()

    while i < n:
        ch = src[i]

        # Перенос строки в Typst (\ + \n или просто \n)
        if ch == "\\" and i + 1 < n and src[i + 1] == "\n":
            _flush()
            tokens.append({"kind": "br", "text": "\n", "html": "<br>", "fmt": fmt_stack, "aq": aq_comment, "aq_id": aq_id})
            i += 2
            continue
        if ch == "\n":
            _flush()
            tokens.append({"kind": "br", "text": "\n", "html": "<br>", "fmt": fmt_stack, "aq": aq_comment, "aq_id": aq_id})
            i += 1
            continue

        # Экранированный символ
        if ch == "\\" and i + 1 < n:
            buf.append(src[i + 1])
            i += 2
            continue

        # Typst-команды (#strong, #emph, #sub, #super, #link, #mi, #aq_mark, #underline, #strike)
        if ch == "#":
            m_cmd = re.match(r"#([a-zA-Z_][a-zA-Z0-9_]*)", src[i:])
            if m_cmd:
                cmd = m_cmd.group(1)
                pos = i + len(m_cmd.group(0))

                # 1. Внутристрочная формула #mi("..."); — неделимый атом
                if cmd == "mi" and pos < n and src[pos] == "(":
                    args_str, next_pos = _read_balanced(src, pos, "(", ")")
                    if next_pos < n and src[next_pos] == ";":
                        next_pos += 1
                    ltx, _ = _read_quoted(args_str.strip(), 0)
                    if not ltx:
                        ltx = args_str.strip().strip('"')
                    _flush()
                    math_html = f'<span class="pv-math-atom" title="LaTeX: {_html.escape(ltx, quote=True)}">{_html.escape(ltx)}</span>'
                    tokens.append({
                        "kind": "math",
                        "text": ltx,
                        "html": _apply_fmt_html(math_html, fmt_stack),
                        "fmt": fmt_stack,
                        "aq": aq_comment,
                        "aq_id": aq_id,
                    })
                    i = next_pos
                    continue

                # 2. Комментарий корректора #aq_mark([...], "...");
                if cmd == "aq_mark" and pos < n and src[pos] == "(":
                    args_str, next_pos = _read_balanced(src, pos, "(", ")")
                    if next_pos < n and src[next_pos] == ";":
                        next_pos += 1
                    inner_s = args_str.lstrip()
                    body_typ, after_body = _read_balanced(inner_s, 0, "[", "]")
                    rest = inner_s[after_body:].lstrip()
                    if rest.startswith(","):
                        rest = rest[1:].lstrip()
                    comm, _ = _read_quoted(rest, 0)
                    _flush()
                    aq_counter[0] += 1
                    sub_toks = _tokenize_typst(body_typ, fmt_stack, comm or "Editorial query", aq_counter[0], aq_counter)
                    tokens.extend(sub_toks)
                    i = next_pos
                    continue

                # 3. Простые обёртки #strong[...], #emph[...], #underline[...], #strike[...]
                tag_map = {"strong": "b", "emph": "i", "underline": "u", "strike": "s"}
                if cmd in tag_map and pos < n and src[pos] == "[":
                    inner_typ, next_pos = _read_balanced(src, pos, "[", "]")
                    _flush()
                    tokens.extend(_tokenize_typst(inner_typ, fmt_stack + (tag_map[cmd],), aq_comment, aq_id, aq_counter))
                    i = next_pos
                    continue

                # 4. Индексы #sub("..."); / #sub[...] и #super("..."); / #super[...]
                if cmd in ("sub", "super"):
                    ftag = "sub" if cmd == "sub" else "sup"
                    if pos < n and src[pos] == "(":
                        args_str, next_pos = _read_balanced(src, pos, "(", ")")
                        if next_pos < n and src[next_pos] == ";":
                            next_pos += 1
                        s_arg = args_str.strip()
                        if s_arg.startswith('"'):
                            val, _ = _read_quoted(s_arg, 0)
                            inner_typ = _escape_typst(val)
                        elif s_arg.startswith("["):
                            inner_typ, _ = _read_balanced(s_arg, 0, "[", "]")
                        else:
                            inner_typ = s_arg
                        _flush()
                        tokens.extend(_tokenize_typst(inner_typ, fmt_stack + (ftag,), aq_comment, aq_id, aq_counter))
                        i = next_pos
                        continue
                    if pos < n and src[pos] == "[":
                        inner_typ, next_pos = _read_balanced(src, pos, "[", "]")
                        _flush()
                        tokens.extend(_tokenize_typst(inner_typ, fmt_stack + (ftag,), aq_comment, aq_id, aq_counter))
                        i = next_pos
                        continue

                # 5. Ссылки #link(<ref-1>)[1] или #link("https://...")[text]
                if cmd == "link" and pos < n and src[pos] == "(":
                    target_raw, after_arg = _read_balanced(src, pos, "(", ")")
                    if after_arg < n and src[after_arg] == "[":
                        inner_typ, next_pos = _read_balanced(src, after_arg, "[", "]")
                        _flush()
                        target_clean = target_raw.strip().strip('"<>')
                        tokens.extend(_tokenize_typst(inner_typ, fmt_stack + (f"link:{target_clean}",), aq_comment, aq_id, aq_counter))
                        i = next_pos
                        continue

        buf.append(ch)
        i += 1

    _flush()
    return tokens


def _wrap_aq_runs(items: list[tuple[str, str, int]]) -> str:
    """Группирует соседние HTML-фрагменты одного #aq_mark в единую жёлтую подсветку с бейджем AQ."""
    out: list[str] = []
    i = 0
    n = len(items)
    while i < n:
        frag, aq_txt, aq_id = items[i]
        if not aq_id:
            out.append(frag)
            i += 1
            continue
        grp = [frag]
        j = i + 1
        while j < n and items[j][2] == aq_id:
            grp.append(items[j][0])
            j += 1
        tip = _html.escape(aq_txt, quote=True)
        out.append(
            f'<mark class="pv-diff-aq" title="AQ: {tip}">{"".join(grp)}'
            f'<span class="pv-diff-aq-tag" title="AQ: {tip}">AQ</span></mark>'
        )
        i = j
    return "".join(out)


def render_proof_diff_html(
    baseline_typ: str | None,
    current_typ: str,
    show_diff: bool = True,
) -> tuple[str, dict[str, int]]:
    """
    Сравнивает эталонный и текущий Typst-текст и возвращает (HTML, статистика правок).
    Цвета: красный (удалено), зелёный (добавлено), голубой (форматирование/индекс/ссылка),
    жёлтый (комментарии #aq_mark). Формулы #mi(...) сравниваются как неделимый блок.
    """
    stats = {"added": 0, "deleted": 0, "formatted": 0, "comments": 0}
    curr_tokens = _tokenize_typst(str(current_typ or ""))

    seen_aq_ids = {t["aq_id"] for t in curr_tokens if t["aq_id"]}
    stats["comments"] = len(seen_aq_ids)

    if not show_diff or baseline_typ is None:
        items = [(t["html"], t["aq"], t["aq_id"]) for t in curr_tokens]
        return _wrap_aq_runs(items), stats

    base_tokens = _tokenize_typst(str(baseline_typ or ""))
    base_keys = [(t["kind"], t["text"]) for t in base_tokens]
    curr_keys = [(t["kind"], t["text"]) for t in curr_tokens]

    sm = difflib.SequenceMatcher(None, base_keys, curr_keys, autojunk=False)
    rendered: list[tuple[str, str, int]] = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            fmt_run: list[dict] = []

            def _flush_fmt_run():
                if not fmt_run:
                    return
                if any(x["kind"] != "space" for x in fmt_run):
                    stats["formatted"] += 1
                for x in fmt_run:
                    if x["kind"] == "space":
                        rendered.append((x["html"], x["aq"], x["aq_id"]))
                    else:
                        rendered.append(
                            (
                                f'<span class="pv-diff-fmt" title="Изменено форматирование / индекс / ссылка">{x["html"]}</span>',
                                x["aq"],
                                x["aq_id"],
                            )
                        )
                fmt_run.clear()

            for b_tok, c_tok in zip(base_tokens[i1:i2], curr_tokens[j1:j2]):
                if b_tok["fmt"] != c_tok["fmt"] and c_tok["kind"] != "space":
                    fmt_run.append(c_tok)
                else:
                    _flush_fmt_run()
                    rendered.append((c_tok["html"], c_tok["aq"], c_tok["aq_id"]))
            _flush_fmt_run()

        elif tag == "delete":
            del_slice = base_tokens[i1:i2]
            if any(t["kind"] != "space" for t in del_slice):
                stats["deleted"] += 1
            del_html = "".join(t["html"] for t in del_slice)
            rendered.append((f'<del class="pv-diff-del" title="Удалено">{del_html}</del>', "", 0))

        elif tag == "insert":
            add_slice = curr_tokens[j1:j2]
            if any(t["kind"] != "space" for t in add_slice):
                stats["added"] += 1
            for t in add_slice:
                if t["kind"] == "br":
                    rendered.append((t["html"], t["aq"], t["aq_id"]))
                else:
                    rendered.append((f'<ins class="pv-diff-add" title="Добавлено">{t["html"]}</ins>', t["aq"], t["aq_id"]))

        elif tag == "replace":
            del_slice = base_tokens[i1:i2]
            add_slice = curr_tokens[j1:j2]
            if any(t["kind"] != "space" for t in del_slice):
                stats["deleted"] += 1
            if any(t["kind"] != "space" for t in add_slice):
                stats["added"] += 1
            del_html = "".join(t["html"] for t in del_slice)
            rendered.append((f'<del class="pv-diff-del" title="Удалено">{del_html}</del>', "", 0))
            for t in add_slice:
                if t["kind"] == "br":
                    rendered.append((t["html"], t["aq"], t["aq_id"]))
                else:
                    rendered.append((f'<ins class="pv-diff-add" title="Добавлено">{t["html"]}</ins>', t["aq"], t["aq_id"]))

    return _wrap_aq_runs(rendered), stats


def compute_proof_change_stats(
    baseline: dict[str, str],
    meta: dict,
    front_matter: dict,
    parsed_blocks: list[dict],
    figures: list[dict],
    schemes: list[dict],
    tables: list[dict],
    disclaimers: dict,
    overrides: dict[str, str] | None = None,
) -> dict[str, int]:
    """Подсчитывает общую статистику правок по всей статье для сводной панели вкладки 7."""
    current = capture_proof_baseline(meta, front_matter, parsed_blocks, figures, schemes, tables, disclaimers)
    if overrides:
        current.update(overrides)
    totals = {"added": 0, "deleted": 0, "formatted": 0, "comments": 0}
    for key, curr_val in current.items():
        base_val = baseline.get(key)
        if base_val == curr_val and "#aq_mark(" not in curr_val:
            continue
        _, st_item = render_proof_diff_html(base_val, curr_val, show_diff=True)
        for k in totals:
            totals[k] += st_item[k]
    totals["total"] = totals["added"] + totals["deleted"] + totals["formatted"]
    return totals
