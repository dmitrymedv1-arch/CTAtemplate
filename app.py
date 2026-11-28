import streamlit as st
import pandas as pd
import json
import glob
import os
import io
import re
import copy
import datetime
import qrcode
import docx
import typst
from PIL import Image

st.set_page_config(page_title="CTA Typesetter", layout="wide")

TEMP_ASSETS_DIR = "_temp_assets"
os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)

ARTICLE_TYPES = ["ARTICLE", "FOCUS REVIEW", "REVIEW"]
LAYOUT_MODES = ["1 колонка (14 см)", "2 колонки"]

BLOCK_ROLES = [
    "Ignore",
    "Title",
    "Abstract",
    "Keywords",
    "Funding",
    "Key finding 1",
    "Key finding 2",
    "Key finding 3",
    "Key finding 4",
    "Key finding 5",
    "H1 (Section)",
    "H2 (Subsection)",
    "H3 (Sub-subsection)",
    "Body text",
    "Equation",
    "Figure caption",
    "Table caption",
    "Supplementary materials",
    "Data availability statement",
    "Acknowledgments",
    "Conflict of interest",
    "Additional information",
    "References",
]

CREDIT_ROLES = [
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


def init_session_state():
    if "theme" not in st.session_state:
        themes = discover_theme_files()
        if themes:
            st.session_state.theme = load_theme_json(themes[0])
        else:
            st.session_state.theme = {
                "year": 2026,
                "primary_color": "#6B1D1D",
                "bg_tint_color": "#F7EFEF",
                "header_text_color": "#6B1D1D",
                "layout_mode": "2 колонки",
                "logo_path": "assets/logo_cta.png",
                "publisher": "published by Ural Federal University",
                "eissn": "eISSN 2411-1414",
                "journal_url": "chimicatechnoacta.ru",
            }

    if "meta" not in st.session_state:
        today = datetime.date.today()
        st.session_state.meta = {
            "article_type": "FOCUS REVIEW",
            "year": today.year,
            "vol": "13(4)",
            "issue": "10434",
            "doi": "10.15826/chimtech.10434",
            "title": "Title of this manuscript",
            "received": today.isoformat(),
            "revised": today.isoformat(),
            "accepted": today.isoformat(),
            "available_online": today.isoformat(),
            "supp_url": "",
            "peer_review_url": "",
            "sdg_number": 7,
        }

    if "affiliations_df" not in st.session_state:
        st.session_state.affiliations_df = pd.DataFrame([
            {"letter": "a", "text": "Institute of Chemical Engineering, Ural Federal University, Ekaterinburg 620009, Russia", "colab_url": ""},
            {"letter": "b", "text": "School of Chemical Sciences, The University of Auckland, Auckland 1142, New Zealand", "colab_url": ""},
        ])

    if "authors" not in st.session_state:
        st.session_state.authors = [
            {
                "first_name": "Firstname1",
                "middle_initial": "",
                "last_name": "Lastname1",
                "affil_letters": ["a"],
                "orcid": "0000-0000-0000-0001",
                "is_corr": True,
                "email_1": "author1@urfu.ru",
                "email_2": "",
                "credit_roles": ["Conceptualization", "Writing – original draft"],
            }
        ]

    if "parsed_blocks" not in st.session_state:
        st.session_state.parsed_blocks = []

    if "undo_stack" not in st.session_state:
        st.session_state.undo_stack = []

    if "figures" not in st.session_state:
        st.session_state.figures = []

    if "tables" not in st.session_state:
        st.session_state.tables = []

    if "disclaimers" not in st.session_state:
        st.session_state.disclaimers = {
            "supplementary": "No supplementary materials are available.",
            "data_availability": "Data will be made available on request.",
            "acknowledgments": "None.",
            "conflict_of_interest": "The authors declare no conflict of interest.",
            "additional_info": "",
        }

    if "pdf_bytes" not in st.session_state:
        st.session_state.pdf_bytes = None
    if "typst_source" not in st.session_state:
        st.session_state.typst_source = ""


def discover_theme_files() -> list[str]:
    return sorted(glob.glob("theme*.json"), reverse=True)


def load_theme_json(filepath: str) -> dict:
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def export_theme_json(theme: dict) -> str:
    return json.dumps(theme, indent=2, ensure_ascii=False)


def export_article_project() -> str:
    payload = {
        "theme": st.session_state.theme,
        "meta": st.session_state.meta,
        "affiliations": st.session_state.affiliations_df.to_dict(orient="records"),
        "authors": st.session_state.authors,
        "parsed_blocks": st.session_state.parsed_blocks,
        "figures": st.session_state.figures,
        "tables": st.session_state.tables,
        "disclaimers": st.session_state.disclaimers,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def load_article_project(uploaded_file) -> None:
    data = json.load(uploaded_file)
    st.session_state.theme = data.get("theme", st.session_state.theme)
    st.session_state.meta = data.get("meta", st.session_state.meta)
    st.session_state.affiliations_df = pd.DataFrame(data.get("affiliations", []))
    st.session_state.authors = data.get("authors", [])
    st.session_state.parsed_blocks = data.get("parsed_blocks", [])
    st.session_state.figures = data.get("figures", [])
    st.session_state.tables = data.get("tables", [])
    st.session_state.disclaimers = data.get("disclaimers", st.session_state.disclaimers)
    st.session_state.undo_stack = []


def parse_iso_date(val: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(val))
    except Exception:
        return datetime.date.today()


def format_display_date(iso_str: str) -> str:
    d = parse_iso_date(iso_str)
    return d.strftime("%d.%m.%Y")


def build_crossmark_url(doi: str, date_stamp_iso: str) -> str:
    clean_doi = doi.replace("https://doi.org/", "").strip()
    return f"https://crossmark.crossref.org/dialog/?doi=https://doi.org/{clean_doi}&domain=pdf&date_stamp={date_stamp_iso}"


@st.cache_data
def generate_qr_code(doi: str) -> bytes:
    clean_doi = doi.replace("https://doi.org/", "").strip()
    qr = qrcode.QRCode(box_size=10, border=1)
    qr.add_data(f"https://doi.org/{clean_doi}")
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_sdg_icon_path(sdg_number: int) -> str:
    for ext in ("png", "svg", "jpg"):
        path = f"assets/sdg/sdg_{sdg_number:02d}.{ext}"
        if os.path.exists(path):
            return path
    return ""


def save_uploaded_asset(uploaded_file, target_dir: str = TEMP_ASSETS_DIR) -> str:
    os.makedirs(target_dir, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", uploaded_file.name)
    path = os.path.join(target_dir, safe_name)
    with open(path, "wb") as f:
        f.write(uploaded_file.getvalue())
    return path.replace("\\", "/")


def validate_image_dpi(image_bytes: bytes, min_dpi: int = 300) -> tuple[bool, int]:
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            dpi = img.info.get("dpi", (72, 72))
            val = int(dpi[0]) if isinstance(dpi, tuple) else int(dpi)
            return val >= min_dpi, val
    except Exception:
        return True, 0


def escape_typst(text: str) -> str:
    if not isinstance(text, str):
        return ""
    for ch in ("\\", "#", "$", "*", "_", "`", "<", ">", "@", "[", "]"):
        text = text.replace(ch, "\\" + ch)
    return text


def convert_runs_to_typst(paragraph) -> str:
    parts = []
    for run in paragraph.runs:
        txt = escape_typst(run.text)
        if not txt:
            continue
        if run.font.subscript:
            txt = f"#sub[{txt}]"
        elif run.font.superscript:
            txt = f"#super[{txt}]"
        if run.bold:
            txt = f"*{txt}*"
        if run.italic:
            txt = f"_{txt}_"
        parts.append(txt)
    result = "".join(parts).strip()
    return result if result else escape_typst(paragraph.text.strip())


def parse_table_with_merges(table) -> dict:
    rows_data = [[cell.text.strip() for cell in row.cells] for row in table.rows]
    return {
        "caption": "Table caption",
        "rows": rows_data,
        "span": "1 колонка",
        "position": "auto",
        "footnote": "",
    }


def auto_detect_role(text: str, style_name: str) -> str:
    stripped = text.strip()
    low = stripped.lower()
    st_low = style_name.lower()
    if re.match(r"^(?:Figure|Fig\.)\s+\d+\.", stripped, re.IGNORECASE):
        return "Figure caption"
    if re.match(r"^Table\s+\d+\.", stripped, re.IGNORECASE):
        return "Table caption"
    if "heading 1" in st_low or re.match(r"^\d+\.\s+[A-Z]", stripped):
        return "H1 (Section)"
    if "heading 2" in st_low or re.match(r"^\d+\.\d+\.\s+", stripped):
        return "H2 (Subsection)"
    if "heading 3" in st_low or re.match(r"^\d+\.\d+\.\d+\.\s+", stripped):
        return "H3 (Sub-subsection)"
    if low.startswith("abstract"):
        return "Abstract"
    if low.startswith("keywords"):
        return "Keywords"
    if low.startswith("funding"):
        return "Funding"
    if re.match(r"^\[\d+\]", stripped):
        return "References"
    return "Body text"


@st.cache_data
def parse_docx(file_bytes: bytes) -> tuple[list[dict], list[dict]]:
    document = docx.Document(io.BytesIO(file_bytes))
    blocks = []
    idx = 1
    for p in document.paragraphs:
        raw = p.text.strip()
        if not raw:
            continue
        blocks.append({
            "id": idx,
            "role": auto_detect_role(raw, p.style.name if p.style else ""),
            "raw_text": raw,
            "typst_text": convert_runs_to_typst(p),
        })
        idx += 1
    tables = [parse_table_with_merges(t) for t in document.tables]
    return blocks, tables


def get_blocks_by_role(blocks: list[dict], role: str) -> list[str]:
    return [b["typst_text"] for b in blocks if b["role"] == role]


def format_author_initials(author: dict) -> str:
    parts = []
    for k in ("first_name", "middle_initial", "last_name"):
        val = str(author.get(k, "")).strip()
        if val:
            parts.append(f"{val[0].upper()}.")
    return "".join(parts)


def aggregate_credit_from_authors(authors: list[dict]) -> list[tuple[str, str]]:
    role_map = {r: [] for r in CREDIT_ROLES}
    for a in authors:
        inits = format_author_initials(a)
        if not inits:
            continue
        for r in a.get("credit_roles", []):
            if r in role_map and inits not in role_map[r]:
                role_map[r].append(inits)
    return [(r, ", ".join(auths)) for r, auths in role_map.items() if auths]


def render_typst_page_setup(theme: dict, meta: dict) -> str:
    primary = theme["primary_color"]
    hdr_col = theme.get("header_text_color", primary)
    journal_line = escape_typst(f"Chimica Techno Acta {meta['year']}, vol. {meta['vol']}, No. {meta['issue']}")
    art_type = escape_typst(meta["article_type"])
    clean_doi = meta["doi"].replace("https://doi.org/", "").strip()
    doi_esc = escape_typst(clean_doi)

    return f'''
#set page(
  paper: "a4",
  margin: (top: 2.0cm, bottom: 1.9cm, left: 1.5cm, right: 1.5cm),
  header: context {{
    if counter(page).get().first() > 1 {{
      set text(size: 8.5pt, fill: rgb("{hdr_col}"))
      grid(
        columns: (1fr, auto),
        align: (left, right),
        [{journal_line}],
        [{art_type}]
      )
    }}
  }},
  footer: context {{
    let curr = counter(page).get().first()
    let total = counter(page).final().first()
    set text(size: 8.5pt, fill: rgb("{hdr_col}"))
    if curr == 1 {{
      align(center)[#curr of #total]
    }} else {{
      grid(
        columns: (1fr, 1fr, 1fr),
        align: (left, center, right),
        [],
        [#curr of #total],
        [#link("https://doi.org/{clean_doi}")[DOI: {doi_esc}]]
      )
    }}
  }}
)
#set text(font: ("Sitka Text", "Georgia", "Liberation Serif"), size: 9.5pt, lang: "en")
#set par(justify: true, leading: 0.6em)
'''


def render_typst_page1_header(theme: dict, meta: dict) -> str:
    hdr_col = theme.get("header_text_color", theme["primary_color"])
    logo_path = theme.get("logo_path", "")
    logo_block = (
        f'#image("{logo_path}", height: 1.4cm)'
        if (logo_path and os.path.exists(logo_path))
        else f'#box(stroke: 0.5pt + rgb("{hdr_col}"), inset: 6pt)[*Chimica Techno Acta*]'
    )
    pub = escape_typst(theme.get("publisher", "published by Ural Federal University"))
    eissn = escape_typst(theme.get("eissn", "eISSN 2411-1414"))
    j_url = theme.get("journal_url", "chimicatechnoacta.ru")
    art_type = escape_typst(meta["article_type"])
    vol_line = escape_typst(f"{meta['year']}, vol. {meta['vol']}, No. {meta['issue']}")
    clean_doi = meta["doi"].replace("https://doi.org/", "").strip()

    return f'''
#set text(size: 8.5pt, fill: rgb("{hdr_col}"))
#grid(
  columns: (auto, 1fr, auto),
  gutter: 10pt,
  align: (left + top, left + top, right + top),
  [{logo_block}],
  [{pub} \\ {eissn} \\ #link("https://{j_url}")[{escape_typst(j_url)}]],
  [{art_type} \\ {vol_line} \\ DOI: #link("https://doi.org/{clean_doi}")[{escape_typst(clean_doi)}]]
)
#set text(size: 9.5pt, fill: black)
#v(0.25cm)
'''


def render_typst_badges_and_qr(meta: dict, qr_path: str) -> str:
    cm_url = build_crossmark_url(meta["doi"], meta["available_online"])
    oa_path = "assets/icons/oa.svg"
    cm_path = "assets/icons/crossmark.svg"

    oa_el = f'#image("{oa_path}", height: 1.2cm)' if os.path.exists(oa_path) else '#box(stroke: 0.5pt, inset: 4pt)[OA]'
    qr_el = f'#image("{qr_path}", height: 1.3cm)' if os.path.exists(qr_path) else '#box(stroke: 0.5pt, inset: 4pt)[QR]'
    cm_el = (
        f'#link("{cm_url}")[#image("{cm_path}", height: 1.2cm)]'
        if os.path.exists(cm_path)
        else f'#link("{cm_url}")[#box(stroke: 0.5pt, inset: 4pt)[Check for updates]]'
    )

    return f'''
#align(right)[
  #grid(columns: (auto, auto, auto), gutter: 8pt, align: horizon, [{oa_el}], [{qr_el}], [{cm_el}])
]
#v(0.2cm)
'''


def render_typst_title_and_authors(theme: dict, meta: dict, authors: list[dict], blocks: list[dict]) -> str:
    primary = theme["primary_color"]
    titles = get_blocks_by_role(blocks, "Title")
    title_str = titles[0] if titles else escape_typst(meta["title"])

    orcid_icon = "assets/icons/orcid.svg"
    has_orcid = os.path.exists(orcid_icon)

    chunks = []
    for a in authors:
        name_parts = [str(a.get("first_name", "")).strip(), str(a.get("middle_initial", "")).strip(), str(a.get("last_name", "")).strip()]
        full_name = escape_typst(" ".join([p for p in name_parts if p]))
        if not full_name:
            continue
        affils = ", ".join(a.get("affil_letters", []))
        is_corr = bool(a.get("is_corr", False))
        sup_str = affils + (", *" if (affils and is_corr) else ("*" if is_corr else ""))
        sup_typ = f"#super[{escape_typst(sup_str)}]" if sup_str else ""

        orcid = str(a.get("orcid", "")).strip()
        orcid_typ = ""
        if orcid:
            url = f"https://orcid.org/{orcid}"
            orcid_typ = (
                f' #link("{url}")[#box(baseline: 20%, image("{orcid_icon}", height: 9pt))]'
                if has_orcid
                else f' #link("{url}")[#text(size: 7pt, fill: rgb("#A6CE39"))[*iD*]]'
            )
        chunks.append(f"*{full_name}*{sup_typ}{orcid_typ}")

    return f'''
#text(size: 15pt, weight: "bold", fill: rgb("{primary}"))[{title_str}]
#v(0.2cm)
#text(size: 10pt)[{", ".join(chunks)}]
#v(0.15cm)
'''


def render_typst_affiliations(affiliations_df: pd.DataFrame, authors: list[dict]) -> str:
    colab_icon = "assets/icons/colab.svg"
    has_colab = os.path.exists(colab_icon)
    lines = []

    for _, row in affiliations_df.iterrows():
        letter = escape_typst(str(row.get("letter", "")).strip())
        text = escape_typst(str(row.get("text", "")).strip())
        colab_url = str(row.get("colab_url", "")).strip()
        if not text:
            continue
        colab_typ = ""
        if colab_url:
            colab_typ = (
                f' #link("{colab_url}")[#box(baseline: 20%, image("{colab_icon}", height: 9pt))]'
                if has_colab
                else f' #link("{colab_url}")[#text(size: 7pt, fill: blue)[\\[Colab.ws\\]]]'
            )
        lines.append(f"*{letter}:* {text}{colab_typ}")

    corr_emails = []
    for a in authors:
        if bool(a.get("is_corr", False)):
            for key in ("email_1", "email_2"):
                em = str(a.get(key, "")).strip()
                if em:
                    corr_emails.append(f'#link("mailto:{em}")[{escape_typst(em)}]')

    if corr_emails:
        lines.append("*\\* Corresponding author:* " + ", ".join(corr_emails))

    return f'''
#text(size: 8pt)[
{" \\\n".join(lines)}
]
#v(0.3cm)
'''


def render_typst_page1_asymmetric_grid(theme: dict, meta: dict, blocks: list[dict]) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]

    abstracts = get_blocks_by_role(blocks, "Abstract")
    abstract_text = " \\\n".join(abstracts) if abstracts else "Abstract text goes here."

    kf_items = []
    for i in range(1, 6):
        kf_items.extend(get_blocks_by_role(blocks, f"Key finding {i}"))
    kf_bullets = "\n".join([f"- {item}" for item in kf_items]) if kf_items else "- Key finding 1."

    kw_list = get_blocks_by_role(blocks, "Keywords")
    keywords_text = ", ".join(kw_list) if kw_list else "keyword 1; keyword 2"

    fund_list = get_blocks_by_role(blocks, "Funding")
    funding_text = " ".join(fund_list) if fund_list else "None."

    sdg_num = int(meta.get("sdg_number", 7))
    sdg_path = get_sdg_icon_path(sdg_num)
    sdg_block = (
        f'#image("{sdg_path}", width: 2cm, height: 2cm)'
        if sdg_path
        else f'#box(width: 2cm, height: 2cm, stroke: 0.7pt + rgb("{primary}"), fill: rgb("{bg_tint}"), align(center + horizon)[*SDG {sdg_num}*])'
    )

    supp_btn = f'#link("{meta["supp_url"]}")[*\\[READ\\]*]' if meta.get("supp_url") else "None"
    peer_btn = f'#link("{meta["peer_review_url"]}")[*\\[READ\\]*]' if meta.get("peer_review_url") else "None"

    return f'''
#grid(
  columns: (68%, 30%),
  gutter: 2%,
  [
    #block(fill: rgb("{bg_tint}"), inset: 10pt, width: 100%)[
      #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Abstract]
      #v(0.15cm)
      #text(size: 9pt)[{abstract_text}]
      #v(0.3cm)
      #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Key findings]
      #v(0.1cm)
      #text(size: 9pt)[
{kf_bullets}
      ]
    ]
    #v(0.15cm)
    #text(size: 7.5pt, fill: rgb("{primary}"))[
      © {meta['year']}, the Authors. This article is published in open access under the terms and conditions of the Creative Commons Attribution (CC BY) license (#link("http://creativecommons.org/licenses/by/4.0/")[http://creativecommons.org/licenses/by/4.0/]).
    ]
  ],
  [
    #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Accompanying information]
    #v(0.2cm)
    #text(size: 8pt)[
      #text(weight: "bold", fill: rgb("{primary}"))[Article history] \\
      Received: {format_display_date(meta['received'])} \\
      Revised: {format_display_date(meta['revised'])} \\
      Accepted: {format_display_date(meta['accepted'])} \\
      Available online: {format_display_date(meta['available_online'])}
      #v(0.2cm)
      #text(weight: "bold", fill: rgb("{primary}"))[Keywords] \\
      {keywords_text}
      #v(0.2cm)
      #text(weight: "bold", fill: rgb("{primary}"))[Funding] \\
      {funding_text}
      #v(0.2cm)
      #text(weight: "bold", fill: rgb("{primary}"))[Supplementary information] \\
      Supplementary materials: {supp_btn} \\
      Transparent peer-review: {peer_btn}
      #v(0.2cm)
      #text(weight: "bold", fill: rgb("{primary}"))[Sustainable Development Goals] \\
      No. {sdg_num} \\
      #v(0.1cm)
      {sdg_block}
    ]
  ]
)
#v(0.4cm)
'''


def render_typst_figure(fig: dict, fig_num: int, is_two_col: bool) -> str:
    span = fig.get("span", "1 колонка")
    pos = fig.get("position", "auto")
    img_path = fig.get("path", "")
    caption = escape_typst(fig.get("caption", ""))
    img_el = f'image("{img_path}", width: 100%)' if (img_path and os.path.exists(img_path)) else 'box(width: 100%, height: 3cm, stroke: 0.5pt)[Missing image]'

    if is_two_col:
        scope_arg = ', scope: "parent"' if span == "2 колонки (вся ширина)" else ""
        place_val = pos if pos in ("top", "bottom") else ("top" if scope_arg else "auto")
        place_arg = f", placement: {place_val}" if place_val != "auto" else ""
        return f'''
#figure(
  {img_el},
  caption: [*Figure {fig_num} •* {caption}],
  supplement: none{place_arg}{scope_arg}
)
'''
    else:
        width_val = "18cm" if span == "2 колонки (вся ширина)" else "14cm"
        place_arg = f", placement: {pos}" if pos in ("top", "bottom") else ""
        return f'''
#align(center)[
  #block(width: {width_val})[
    #figure(
      {img_el},
      caption: [*Figure {fig_num} •* {caption}],
      supplement: none{place_arg}
    )
  ]
]
'''


def render_typst_table(theme: dict, tbl: dict, tbl_num: int, is_two_col: bool) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]
    rows = tbl.get("rows", [])
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    cells_typ = []
    for r_idx, row in enumerate(rows):
        padded = row + [""] * (ncols - len(row))
        for c in padded:
            txt = escape_typst(c)
            cells_typ.append(f"[*{txt}*]" if r_idx == 0 else f"[{txt}]")
    caption = escape_typst(tbl.get("caption", ""))
    footnote = escape_typst(tbl.get("footnote", ""))
    fn_block = f'#text(size: 8pt)[{footnote}]' if footnote else ""

    table_core = f'''
#align(left)[#text(size: 8.5pt)[*Table {tbl_num} •* {caption}]]
#v(0.1cm)
#table(
  columns: ({", ".join(["1fr"] * ncols)}),
  stroke: (x, y) => (
    top: if y == 0 {{ 1.2pt + rgb("{primary}") }} else if y == 1 {{ 0.8pt + rgb("{primary}") }} else {{ none }},
    bottom: if y == {len(rows) - 1} {{ 1.2pt + rgb("{primary}") }} else {{ none }},
  ),
  fill: (x, y) => if y == 0 {{ rgb("{bg_tint}") }} else {{ none }},
  inset: 4pt,
  {", ".join(cells_typ)}
)
#align(left)[{fn_block}]
'''
    span = tbl.get("span", "1 колонка")
    if is_two_col and span == "2 колонки (вся ширина)":
        pos = tbl.get("position", "top")
        place_val = pos if pos in ("top", "bottom") else "top"
        return f'#place({place_val}, scope: "parent", float: true)[{table_core}]'
    elif not is_two_col:
        w = "18cm" if span == "2 колонки (вся ширина)" else "14cm"
        return f'#align(center)[#block(width: {w})[{table_core}]]'
    return f'#block(above: 6pt, below: 6pt)[{table_core}]'


def render_typst_body_and_headings(theme: dict, blocks: list[dict], figures: list[dict], tables: list[dict]) -> str:
    primary = theme["primary_color"]
    is_two_col = theme.get("layout_mode", "2 колонки") == "2 колонки"
    out = []
    eq_counter = 1

    def wrap_w(content: str) -> str:
        return content if is_two_col else f"#align(center)[#block(width: 14cm)[{content}]]"

    for b in blocks:
        role = b["role"]
        txt = b["typst_text"]
        if role == "H1 (Section)":
            h = f'''
#block(above: 8pt, below: 4pt, width: 100%)[
  #align(left)[
    #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.22cm)
    #line(length: 100%, stroke: 1.4pt + rgb("{primary}"))
  ]
]'''
            out.append(wrap_w(h))
        elif role == "H2 (Subsection)":
            h = f'''
#block(above: 6pt, below: 3pt, width: 100%)[
  #align(left)[
    #text(size: 10pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.22cm)
    #line(length: 100%, stroke: 0.7pt + rgb("{primary}"))
  ]
]'''
            out.append(wrap_w(h))
        elif role == "H3 (Sub-subsection)":
            h = f'''
#block(above: 5pt, below: 3pt, width: 100%)[
  #align(left)[
    #text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.22cm)
    #line(length: 100%, stroke: 0.4pt + rgb("{primary}"))
  ]
]'''
            out.append(wrap_w(h))
        elif role == "Body text":
            p = f'#block(above: 3pt, below: 3pt)[#par(first-line-indent: 0.5cm)[{txt}]]'
            out.append(wrap_w(p))
        elif role == "Equation":
            eq = f'''
#block(above: 4pt, below: 4pt)[
  #grid(columns: (1fr, auto), align: (center + horizon, right + horizon), [#text(style: "italic")[{txt}]], [({eq_counter})])
]'''
            out.append(wrap_w(eq))
            eq_counter += 1

    for i, fig in enumerate(figures, start=1):
        out.append(render_typst_figure(fig, i, is_two_col))

    for i, tbl in enumerate(tables, start=1):
        out.append(render_typst_table(theme, tbl, i, is_two_col))

    body_joined = "\n".join(out)
    if is_two_col:
        return f"#columns(2, gutter: 14pt)[\n{body_joined}\n]"
    return body_joined


def render_typst_disclaimers_two_col(theme: dict, disclaimers: dict, authors: list[dict]) -> str:
    primary = theme["primary_color"]
    credit_pairs = aggregate_credit_from_authors(authors)
    credit_block = " \\\n".join([f"*{escape_typst(r)}:* {escape_typst(a)}" for r, a in credit_pairs]) if credit_pairs else "Not specified."

    def sec(title, body):
        if not body.strip():
            return ""
        return f'''
#align(right)[#text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"))[{title}]]
#v(0.05cm)
#text(size: 8.5pt)[{body}]
#v(0.2cm)
'''

    content = "".join([
        sec("Supplementary materials", escape_typst(disclaimers.get("supplementary", ""))),
        sec("Data availability statement", escape_typst(disclaimers.get("data_availability", ""))),
        sec("Acknowledgments", escape_typst(disclaimers.get("acknowledgments", ""))),
        sec("Author contributions", credit_block),
        sec("Conflict of interest", escape_typst(disclaimers.get("conflict_of_interest", ""))),
        sec("Additional information", escape_typst(disclaimers.get("additional_info", ""))),
    ])

    return f'''
#v(0.3cm)
#columns(2, gutter: 14pt)[
{content}
]
'''


def render_typst_references_two_col(theme: dict, blocks: list[dict]) -> str:
    primary = theme["primary_color"]
    refs = get_blocks_by_role(blocks, "References")
    if not refs:
        return ""
    ref_body = "\n\n".join([f"#par(hanging-indent: 0.5cm)[{r}]" for r in refs])
    return f'''
#v(0.3cm)
#text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[References]
#v(-0.2cm)
#line(length: 100%, stroke: 1.4pt + rgb("{primary}"))
#v(0.15cm)
#columns(2, gutter: 14pt)[
  #set text(size: 8pt)
{ref_body}
]
'''


def build_typst_document(theme, meta, authors, affiliations_df, blocks, figures, tables, disclaimers) -> str:
    qr_bytes = generate_qr_code(meta["doi"])
    qr_path = os.path.join(TEMP_ASSETS_DIR, "qr_current.png").replace("\\", "/")
    with open(qr_path, "wb") as f:
        f.write(qr_bytes)

    parts = [
        render_typst_page_setup(theme, meta),
        render_typst_page1_header(theme, meta),
        render_typst_badges_and_qr(meta, qr_path),
        render_typst_title_and_authors(theme, meta, authors, blocks),
        render_typst_affiliations(affiliations_df, authors),
        render_typst_page1_asymmetric_grid(theme, meta, blocks),
        render_typst_body_and_headings(theme, blocks, figures, tables),
        render_typst_disclaimers_two_col(theme, disclaimers, authors),
        render_typst_references_two_col(theme, blocks),
    ]
    return "\n".join(parts)


@st.cache_data
def compile_typst_to_pdf(typst_source: str, font_dir: str = "fonts") -> bytes:
    build_file = "_temp_build.typ"
    with open(build_file, "w", encoding="utf-8") as f:
        f.write(typst_source)
    font_paths = [font_dir] if os.path.isdir(font_dir) else []
    return typst.compile(build_file, font_paths=font_paths)


def render_tab_theme():
    uploaded_theme = st.file_uploader("Загрузить theme.json (свойства применятся автоматически)", type=["json"], key="theme_json_uploader")
    if uploaded_theme is not None:
        if st.session_state.get("last_uploaded_theme_id") != uploaded_theme.file_id:
            try:
                loaded_data = json.load(uploaded_theme)
                st.session_state.theme.update(loaded_data)
                st.session_state.last_uploaded_theme_id = uploaded_theme.file_id
                st.success(f"Тема из файла {uploaded_theme.name} автоматически применена.")
                st.rerun()
            except Exception as e:
                st.error(f"Ошибка чтения JSON: {e}")

    themes = discover_theme_files()
    if themes:
        col_a, col_b = st.columns([3, 1])
        chosen = col_a.selectbox("Темы в корне репозитория:", themes)
        if col_b.button("Загрузить тему", use_container_width=True):
            st.session_state.theme.update(load_theme_json(chosen))
            st.success(f"Загружено: {chosen}")
            st.rerun()

    with st.form("form_theme"):
        c1, c2, c3 = st.columns(3)
        year = c1.number_input("Год темы", value=int(st.session_state.theme.get("year", 2026)), step=1)
        primary = c2.color_picker("Основной цвет", st.session_state.theme.get("primary_color", "#6B1D1D"))
        bg_tint = c3.color_picker("Цвет подложки", st.session_state.theme.get("bg_tint_color", "#F7EFEF"))

        c4, c5, c6 = st.columns(3)
        hdr_col = c4.color_picker("Цвет колонтитулов", st.session_state.theme.get("header_text_color", "#6B1D1D"))
        curr_layout = st.session_state.theme.get("layout_mode", "2 колонки")
        layout_mode = c5.selectbox("Верстка основного текста", LAYOUT_MODES, index=LAYOUT_MODES.index(curr_layout))
        logo_file = c6.file_uploader("Логотип журнала (PNG/SVG)", type=["png", "svg", "jpg"])

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.theme.update({
                "year": year,
                "primary_color": primary,
                "bg_tint_color": bg_tint,
                "header_text_color": hdr_col,
                "layout_mode": layout_mode,
            })
            if logo_file is not None:
                st.session_state.theme["logo_path"] = save_uploaded_asset(logo_file)
            st.success("Тема и режим верстки применены.")

    st.download_button(
        "Скачать theme.json",
        data=export_theme_json(st.session_state.theme),
        file_name=f"theme_{st.session_state.theme['year']}.json",
        mime="application/json",
    )


def render_tab_metadata():
    with st.form("form_meta"):
        m = st.session_state.meta
        c1, c2, c3, c4 = st.columns(4)
        a_type = c1.selectbox("Тип статьи", ARTICLE_TYPES, index=ARTICLE_TYPES.index(m["article_type"]))
        year = c2.number_input("Год", value=int(m["year"]), step=1)
        vol = c3.text_input("Том (vol.)", value=m["vol"])
        issue = c4.text_input("Номер (No.)", value=m["issue"])

        doi = f"10.15826/chimtech.{issue.strip()}"

        c5, c6 = st.columns([3, 1])
        title = c5.text_input("Название статьи", value=m["title"])
        sdg = c6.selectbox("SDG (иконка 2×2 см)", options=list(range(1, 18)), index=int(m["sdg_number"]) - 1)

        d1, d2, d3, d4 = st.columns(4)
        rec = d1.date_input("Received", value=parse_iso_date(m["received"]))
        rev = d2.date_input("Revised", value=parse_iso_date(m["revised"]))
        acc = d3.date_input("Accepted", value=parse_iso_date(m["accepted"]))
        avl = d4.date_input("Available online (= CrossMark date)", value=parse_iso_date(m["available_online"]))
        st.caption(f"DOI: `{doi}` | CrossMark URL: `{build_crossmark_url(doi, avl.isoformat())}`")

        s1, s2 = st.columns(2)
        supp_url = s1.text_input("Ссылка Supplementary materials", value=m["supp_url"])
        peer_url = s2.text_input("Ссылка Transparent peer-review", value=m["peer_review_url"])

        st.subheader("Аффилиации")
        ed_affils = st.data_editor(
            st.session_state.affiliations_df,
            num_rows="dynamic",
            use_container_width=True,
            key="ed_affils",
        )

        if st.form_submit_button("Apply (Метаданные и аффилиации)", type="primary"):
            errors = []
            if rev < rec:
                errors.append("Дата Revised не может быть раньше Received.")
            if acc < rev:
                errors.append("Дата Accepted не может быть раньше Revised.")
            if avl < acc:
                errors.append("Дата Available online не может быть раньше Accepted (может быть равна или позже).")

            if errors:
                for err in errors:
                    st.error(err)
            else:
                st.session_state.meta.update({
                    "article_type": a_type,
                    "year": year,
                    "vol": vol,
                    "issue": issue,
                    "doi": doi,
                    "sdg_number": sdg,
                    "title": title,
                    "received": rec.isoformat(),
                    "revised": rev.isoformat(),
                    "accepted": acc.isoformat(),
                    "available_online": avl.isoformat(),
                    "supp_url": supp_url,
                    "peer_review_url": peer_url,
                })
                st.session_state.affiliations_df = ed_affils
                st.success("Метаданные и аффилиации сохранены.")

    st.divider()
    st.subheader("Авторы и соавторы (аффилиации, CRediT и до 2 email)")

    col_add, col_del, _ = st.columns([1.5, 1.5, 3])
    if col_add.button("➕ Добавить соавтора", use_container_width=True):
        st.session_state.authors.append({
            "first_name": "",
            "middle_initial": "",
            "last_name": "",
            "affil_letters": [],
            "orcid": "",
            "is_corr": False,
            "email_1": "",
            "email_2": "",
            "credit_roles": [],
        })
        st.rerun()

    if col_del.button("➖ Удалить последнего", use_container_width=True, disabled=len(st.session_state.authors) <= 1):
        st.session_state.authors.pop()
        st.rerun()

    avail_letters = [
        str(x).strip()
        for x in st.session_state.affiliations_df["letter"].dropna().tolist()
        if str(x).strip()
    ]

    with st.form("form_authors"):
        updated_authors = []
        for idx, auth in enumerate(st.session_state.authors):
            with st.expander(f"Автор {idx + 1}: {auth.get('first_name', '')} {auth.get('last_name', '')}", expanded=True):
                r1c1, r1c2, r1c3, r1c4 = st.columns([2, 1, 2, 2])
                fn = r1c1.text_input("First Name / Initial", value=auth.get("first_name", ""), key=f"a_fn_{idx}")
                mi = r1c2.text_input("Second Initial", value=auth.get("middle_initial", ""), key=f"a_mi_{idx}")
                ln = r1c3.text_input("Family Name", value=auth.get("last_name", ""), key=f"a_ln_{idx}")
                orcid = r1c4.text_input("ORCID", value=auth.get("orcid", ""), key=f"a_orc_{idx}")

                r2c1, r2c2 = st.columns(2)
                default_aff = [x for x in auth.get("affil_letters", []) if x in avail_letters]
                sel_aff = r2c1.multiselect("Аффилиации", options=avail_letters, default=default_aff, key=f"a_aff_{idx}")
                sel_cred = r2c2.multiselect("CRediT роли", options=CREDIT_ROLES, default=auth.get("credit_roles", []), key=f"a_cred_{idx}")

                r3c1, r3c2, r3c3 = st.columns([1, 2, 2])
                is_corr = r3c1.checkbox("Corresponding", value=bool(auth.get("is_corr", False)), key=f"a_corr_{idx}")
                em1 = r3c2.text_input("Email 1", value=auth.get("email_1", ""), key=f"a_em1_{idx}")
                em2 = r3c3.text_input("Email 2 (опционально)", value=auth.get("email_2", ""), key=f"a_em2_{idx}")

                updated_authors.append({
                    "first_name": fn,
                    "middle_initial": mi,
                    "last_name": ln,
                    "affil_letters": sel_aff,
                    "orcid": orcid,
                    "is_corr": is_corr,
                    "email_1": em1,
                    "email_2": em2,
                    "credit_roles": sel_cred,
                })

        if st.form_submit_button("Apply (Сохранить авторов)", type="primary"):
            st.session_state.authors = updated_authors
            st.success("Список авторов и CRediT сохранены.")

def render_tab_parser_and_tagging():
    up_docx = st.file_uploader("Загрузить рукопись (.docx)", type=["docx"])
    if up_docx and st.button("Распарсить .docx"):
        blocks, parsed_tables = parse_docx(up_docx.getvalue())
        st.session_state.parsed_blocks = blocks
        st.session_state.tables = parsed_tables
        st.session_state.undo_stack = []
        st.success(f"Найдено абзацев: {len(blocks)}, таблиц: {len(parsed_tables)}.")

    blocks = st.session_state.parsed_blocks
    if not blocks:
        return

    col_ctrl, col_doc = st.columns([1, 2])

    with col_ctrl:
        st.subheader("Назначение роли фрагменту")
        with st.form("form_assign_fragment"):
            max_id = len(blocks)
            start_id = st.number_input("С абзаца №", min_value=1, max_value=max_id, value=1, step=1)
            end_id = st.number_input("По абзац №", min_value=1, max_value=max_id, value=1, step=1)
            target_role = st.selectbox("Присвоить элемент:", BLOCK_ROLES)

            if st.form_submit_button("Apply (Назначить)", type="primary"):
                st.session_state.undo_stack.append(copy.deepcopy(st.session_state.parsed_blocks))
                lo, hi = min(start_id, end_id), max(start_id, end_id)
                for b in st.session_state.parsed_blocks:
                    if lo <= b["id"] <= hi:
                        b["role"] = target_role
                st.success(f"Абзацы #{lo}–#{hi} → {target_role}")
                st.rerun()

        if st.button("↩️ Отменить последнее действие (Undo)", disabled=len(st.session_state.undo_stack) == 0):
            st.session_state.parsed_blocks = st.session_state.undo_stack.pop()
            st.rerun()

    with col_doc:
        st.subheader("Текст документа (как в файле)")
        with st.container(height=550, border=True):
            for b in blocks:
                st.markdown(f"**`#{b['id']}`** `[{b['role']}]` {b['raw_text']}")


def render_tab_media_and_tables():
    is_two_col = st.session_state.theme.get("layout_mode", "2 колонки") == "2 колонки"
    span_opts = ["1 колонка", "2 колонки (вся ширина)"] if is_two_col else ["14 см", "18 см (широкий)"]

    with st.form("form_add_figure"):
        st.subheader("Добавить рисунок / схему")
        fig_file = st.file_uploader("Файл (PNG/JPG/SVG)", type=["png", "jpg", "jpeg", "svg"])
        c1, c2 = st.columns(2)
        f_span = c1.selectbox("Расположение по ширине", span_opts)
        f_pos = c2.selectbox("Позиция", ["auto", "top", "bottom"])
        f_cap = st.text_input("Подпись (Figure / Scheme)")

        if st.form_submit_button("Apply (Добавить рисунок)", type="primary"):
            if fig_file is not None:
                ok_dpi, dpi_val = validate_image_dpi(fig_file.getvalue())
                if not ok_dpi and dpi_val > 0:
                    st.warning(f"Разрешение {dpi_val} dpi (рекомендуется ≥ 300 dpi).")
                path = save_uploaded_asset(fig_file)
                norm_span = "2 колонки (вся ширина)" if "2 колонки" in f_span or "18 см" in f_span else "1 колонка"
                st.session_state.figures.append({
                    "path": path,
                    "span": norm_span,
                    "position": f_pos,
                    "caption": f_cap,
                })
                st.success("Рисунок добавлен.")

    if st.session_state.figures:
        st.dataframe(pd.DataFrame(st.session_state.figures), use_container_width=True)

    if st.session_state.tables:
        with st.form("form_tables"):
            st.subheader("Таблицы из документа")
            for idx, tbl in enumerate(st.session_state.tables):
                st.markdown(f"**Table {idx + 1}**")
                c1, c2 = st.columns(2)
                t_span = c1.selectbox(f"Ширина Table {idx + 1}", span_opts, key=f"ts_{idx}")
                tbl["span"] = "2 колонки (вся ширина)" if "2 колонки" in t_span or "18 см" in t_span else "1 колонка"
                tbl["position"] = c2.selectbox(f"Позиция Table {idx + 1}", ["auto", "top", "bottom"], key=f"tp_{idx}")
                tbl["caption"] = st.text_input(f"Подпись Table {idx + 1}", value=tbl["caption"], key=f"tc_{idx}")
                tbl["footnote"] = st.text_input(f"Сноска Table {idx + 1}", value=tbl["footnote"], key=f"tf_{idx}")
            if st.form_submit_button("Apply (Сохранить таблицы)", type="primary"):
                st.success("Настройки таблиц сохранены.")


def render_tab_disclaimers():
    credit_pairs = aggregate_credit_from_authors(st.session_state.authors)
    st.subheader("Автоматически собранный CRediT (из вкладки Авторы)")
    if credit_pairs:
        for role, auths in credit_pairs:
            st.markdown(f"- **{role}:** {auths}")
    else:
        st.info("Выберите роли CRediT в карточках авторов на вкладке 2.")

    with st.form("form_disclaimers"):
        d = st.session_state.disclaimers
        d_supp = st.text_area("Supplementary materials", value=d["supplementary"], height=70)
        d_data = st.text_area("Data availability statement", value=d["data_availability"], height=70)
        d_ack = st.text_area("Acknowledgments", value=d["acknowledgments"], height=70)
        d_coi = st.text_area("Conflict of interest", value=d["conflict_of_interest"], height=70)
        d_add = st.text_area("Additional information", value=d["additional_info"], height=70)

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.disclaimers = {
                "supplementary": d_supp,
                "data_availability": d_data,
                "acknowledgments": d_ack,
                "conflict_of_interest": d_coi,
                "additional_info": d_add,
            }
            st.success("Дисклеймеры сохранены.")


def render_tab_preview_and_export():
    c1, c2 = st.columns(2)
    with c1:
        proj_up = st.file_uploader("Загрузить проект (article.json)", type=["json"])
        if proj_up and st.button("Восстановить проект"):
            load_article_project(proj_up)
            st.success("Проект загружен.")
    with c2:
        st.download_button(
            "Сохранить проект (article.json)",
            data=export_article_project(),
            file_name="article_project.json",
            mime="application/json",
        )

    st.divider()
    if st.button("Собрать PDF", type="primary"):
        typ_src = build_typst_document(
            st.session_state.theme,
            st.session_state.meta,
            st.session_state.authors,
            st.session_state.affiliations_df,
            st.session_state.parsed_blocks,
            st.session_state.figures,
            st.session_state.tables,
            st.session_state.disclaimers,
        )
        st.session_state.typst_source = typ_src
        try:
            st.session_state.pdf_bytes = compile_typst_to_pdf(typ_src)
            st.success("PDF успешно собран!")
        except Exception as e:
            st.error(f"Ошибка компиляции Typst: {e}")

    if st.session_state.pdf_bytes:
        st.download_button(
            "Скачать готовый PDF",
            data=st.session_state.pdf_bytes,
            file_name=f"CTA_{st.session_state.meta['year']}_{st.session_state.meta['issue']}.pdf",
            mime="application/pdf",
        )

    if st.session_state.typst_source:
        with st.expander("Показать сгенерированный код Typst"):
            st.code(st.session_state.typst_source, language="typst")


def main():
    init_session_state()
    st.title("Chimica Techno Acta — Typesetter")
    tabs = st.tabs([
        "1. Тема и верстка (JSON)",
        "2. Метаданные и Авторы",
        "3. Парсер и Разметка",
        "4. Рисунки и Таблицы",
        "5. Дисклеймеры и CRediT",
        "6. Сборка PDF",
    ])
    with tabs[0]:
        render_tab_theme()
    with tabs[1]:
        render_tab_metadata()
    with tabs[2]:
        render_tab_parser_and_tagging()
    with tabs[3]:
        render_tab_media_and_tables()
    with tabs[4]:
        render_tab_disclaimers()
    with tabs[5]:
        render_tab_preview_and_export()


if __name__ == "__main__":
    main()
