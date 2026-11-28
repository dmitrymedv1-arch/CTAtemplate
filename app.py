import streamlit as st
import pandas as pd
import json
import glob
import os
import io
import re
import qrcode
import docx
import typst
from PIL import Image

st.set_page_config(page_title="CTA Typesetter", layout="wide")

TEMP_ASSETS_DIR = "_temp_assets"
os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)

ARTICLE_TYPES = ["ARTICLE", "FOCUS REVIEW", "REVIEW"]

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
                "year": 2027,
                "primary_color": "#1F4E79",
                "bg_tint_color": "#EEF3F8",
                "header_text_color": "#5B84A2",
                "logo_path": "assets/logo_cta.png",
                "publisher": "published by Ural Federal University",
                "eissn": "eISSN 2411-1414",
                "journal_url": "chimicatechnoacta.ru",
            }

    if "meta" not in st.session_state:
        st.session_state.meta = {
            "article_type": "ARTICLE",
            "year": 2027,
            "vol": "14(X)",
            "issue": "Y",
            "doi": "10.15826/chimtech.2027.14.X.Y",
            "date_stamp": "2027-01-01",
            "title": "Title of this manuscript (up to 20 words, including 2-3 keywords)",
            "received": "XX.YY.2027",
            "revised": "XX.YY.2027",
            "accepted": "XX.YY.2027",
            "available_online": "XX.YY.2027",
            "supp_url": "",
            "peer_review_url": "",
            "sdg_number": 7,
        }

    if "affiliations_df" not in st.session_state:
        st.session_state.affiliations_df = pd.DataFrame([
            {"letter": "a", "text": "Institute of Chemical Engineering, Ural Federal University, Ekaterinburg 620009, Russia", "colab_url": ""},
            {"letter": "b", "text": "School of Chemical Sciences, The University of Auckland, Auckland 1142, New Zealand", "colab_url": ""},
        ])

    if "authors_df" not in st.session_state:
        st.session_state.authors_df = pd.DataFrame([
            {"first_name": "Firstname1", "middle_initial": "", "last_name": "Lastname1", "affil_letters": "a", "orcid": "0000-0000-0000-0001", "is_corr": True, "emails": "author1@urfu.ru"},
            {"first_name": "Firstname2", "middle_initial": "", "last_name": "Lastname2", "affil_letters": "a, b", "orcid": "", "is_corr": False, "emails": ""},
        ])

    if "parsed_blocks" not in st.session_state:
        st.session_state.parsed_blocks = pd.DataFrame(columns=["id", "role", "text", "width", "position"])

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

    if "credit_df" not in st.session_state:
        st.session_state.credit_df = pd.DataFrame([
            {"role": r, "authors": ""} for r in CREDIT_ROLES
        ])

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
        "authors": st.session_state.authors_df.to_dict(orient="records"),
        "parsed_blocks": st.session_state.parsed_blocks.to_dict(orient="records"),
        "figures": st.session_state.figures,
        "tables": st.session_state.tables,
        "disclaimers": st.session_state.disclaimers,
        "credit": st.session_state.credit_df.to_dict(orient="records"),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def load_article_project(uploaded_file) -> None:
    data = json.load(uploaded_file)
    st.session_state.theme = data.get("theme", st.session_state.theme)
    st.session_state.meta = data.get("meta", st.session_state.meta)
    st.session_state.affiliations_df = pd.DataFrame(data.get("affiliations", []))
    st.session_state.authors_df = pd.DataFrame(data.get("authors", []))
    st.session_state.parsed_blocks = pd.DataFrame(data.get("parsed_blocks", []))
    st.session_state.figures = data.get("figures", [])
    st.session_state.tables = data.get("tables", [])
    st.session_state.disclaimers = data.get("disclaimers", st.session_state.disclaimers)
    st.session_state.credit_df = pd.DataFrame(data.get("credit", []))


def build_crossmark_url(doi: str, date_stamp: str) -> str:
    return f"https://crossmark.crossref.org/dialog/?doi={doi}&domain=pdf&date_stamp={date_stamp}"


@st.cache_data
def generate_qr_code(doi: str) -> bytes:
    qr = qrcode.QRCode(box_size=10, border=1)
    qr.add_data(f"https://doi.org/{doi}")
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
    rows_data = []
    for row in table.rows:
        rows_data.append([cell.text.strip() for cell in row.cells])
    return {
        "caption": "Table caption",
        "rows": rows_data,
        "width": "14 cm",
        "position": "auto",
        "footnote": "",
    }


def auto_detect_role(text: str, style_name: str) -> str:
    low = text.lower().strip()
    st_low = style_name.lower()
    if "heading 1" in st_low or re.match(r"^\d+\.\s+[A-Z]", text):
        return "H1 (Section)"
    if "heading 2" in st_low or re.match(r"^\d+\.\d+\.\s+", text):
        return "H2 (Subsection)"
    if "heading 3" in st_low or re.match(r"^\d+\.\d+\.\d+\.\s+", text):
        return "H3 (Sub-subsection)"
    if low.startswith("abstract"):
        return "Abstract"
    if low.startswith("keywords"):
        return "Keywords"
    if low.startswith("funding"):
        return "Funding"
    if low.startswith("figure ") or low.startswith("fig."):
        return "Figure caption"
    if low.startswith("table "):
        return "Table caption"
    if re.match(r"^\[\d+\]", text):
        return "References"
    return "Body text"


@st.cache_data
def parse_docx(file_bytes: bytes) -> tuple[pd.DataFrame, list[dict]]:
    document = docx.Document(io.BytesIO(file_bytes))
    blocks = []
    idx = 1
    for p in document.paragraphs:
        raw = p.text.strip()
        if not raw:
            continue
        typ_text = convert_runs_to_typst(p)
        role = auto_detect_role(raw, p.style.name if p.style else "")
        blocks.append({
            "id": idx,
            "role": role,
            "text": typ_text,
            "width": "14 cm",
            "position": "auto",
        })
        idx += 1

    tables = [parse_table_with_merges(t) for t in document.tables]
    return pd.DataFrame(blocks), tables


def get_blocks_by_role(df: pd.DataFrame, role: str) -> list[str]:
    if df.empty:
        return []
    return df[df["role"] == role]["text"].tolist()


def render_typst_page_setup(theme: dict, meta: dict) -> str:
    primary = theme["primary_color"]
    hdr_col = theme.get("header_text_color", primary)
    journal_line = escape_typst(f"Chimica Techno Acta {meta['year']}, vol. {meta['vol']}, No. {meta['issue']}")
    art_type = escape_typst(meta["article_type"])
    doi = escape_typst(meta["doi"])
    doi_url = f"https://doi.org/{meta['doi']}"

    return f'''
#set page(
  paper: "a4",
  margin: (top: 2.2cm, bottom: 2.0cm, left: 1.5cm, right: 1.5cm),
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
        [#link("{doi_url}")[DOI: {doi}]]
      )
    }}
  }}
)
#set text(font: ("Sitka Text", "Georgia", "Liberation Serif"), size: 9.5pt, lang: "en")
#set par(justify: true, leading: 0.65em)
'''


def render_typst_page1_header(theme: dict, meta: dict) -> str:
    hdr_col = theme.get("header_text_color", theme["primary_color"])
    logo_path = theme.get("logo_path", "")
    if logo_path and os.path.exists(logo_path):
        logo_block = f'#image("{logo_path}", height: 1.4cm)'
    else:
        logo_block = f'#box(stroke: 0.5pt + rgb("{hdr_col}"), inset: 6pt)[*Chimica Techno Acta*]'

    pub = escape_typst(theme.get("publisher", "published by Ural Federal University"))
    eissn = escape_typst(theme.get("eissn", "eISSN 2411-1414"))
    j_url = theme.get("journal_url", "chimicatechnoacta.ru")
    art_type = escape_typst(meta["article_type"])
    vol_line = escape_typst(f"{meta['year']}, vol. {meta['vol']}, No. {meta['issue']}")
    doi = escape_typst(meta["doi"])

    return f'''
#set text(size: 8.5pt, fill: rgb("{hdr_col}"))
#grid(
  columns: (auto, 1fr, auto),
  gutter: 10pt,
  align: (left + top, left + top, right + top),
  [{logo_block}],
  [
    {pub} \\
    {eissn} \\
    #link("https://{j_url}")[{escape_typst(j_url)}]
  ],
  [
    {art_type} \\
    {vol_line} \\
    DOI: #link("https://doi.org/{meta['doi']}")[{doi}]
  ]
)
#set text(size: 9.5pt, fill: black)
#v(0.3cm)
'''


def render_typst_badges_and_qr(meta: dict, qr_path: str) -> str:
    cm_url = build_crossmark_url(meta["doi"], meta["date_stamp"])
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
  #grid(
    columns: (auto, auto, auto),
    gutter: 8pt,
    align: horizon,
    [{oa_el}], [{qr_el}], [{cm_el}]
  )
]
#v(0.2cm)
'''


def render_typst_title_and_authors(theme: dict, meta: dict, authors_df: pd.DataFrame, blocks_df: pd.DataFrame) -> str:
    primary = theme["primary_color"]
    titles = get_blocks_by_role(blocks_df, "Title")
    title_str = titles[0] if titles else escape_typst(meta["title"])

    orcid_icon = "assets/icons/orcid.svg"
    has_orcid_icon = os.path.exists(orcid_icon)

    author_chunks = []
    for _, row in authors_df.iterrows():
        name_parts = [str(row.get("first_name", "")).strip(), str(row.get("middle_initial", "")).strip(), str(row.get("last_name", "")).strip()]
        full_name = escape_typst(" ".join([p for p in name_parts if p]))
        if not full_name:
            continue
        affils = str(row.get("affil_letters", "")).strip()
        is_corr = bool(row.get("is_corr", False))
        sup_str = affils + (", *" if (affils and is_corr) else ("*" if is_corr else ""))
        sup_typ = f"#super[{escape_typst(sup_str)}]" if sup_str else ""

        orcid = str(row.get("orcid", "")).strip()
        orcid_typ = ""
        if orcid:
            url = f"https://orcid.org/{orcid}"
            if has_orcid_icon:
                orcid_typ = f' #link("{url}")[#box(baseline: 20%, image("{orcid_icon}", height: 9pt))]'
            else:
                orcid_typ = f' #link("{url}")[#text(size: 7pt, fill: rgb("#A6CE39"))[*iD*]]'

        author_chunks.append(f"*{full_name}*{sup_typ}{orcid_typ}")

    authors_line = ", ".join(author_chunks)

    return f'''
#text(size: 15pt, weight: "bold", fill: rgb("{primary}"))[{title_str}]
#v(0.25cm)
#text(size: 10pt)[{authors_line}]
#v(0.2cm)
'''


def render_typst_affiliations(affiliations_df: pd.DataFrame, authors_df: pd.DataFrame) -> str:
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
            if has_colab:
                colab_typ = f' #link("{colab_url}")[#box(baseline: 20%, image("{colab_icon}", height: 9pt))]'
            else:
                colab_typ = f' #link("{colab_url}")[#text(size: 7pt, fill: blue)[\\[Colab.ws\\]]]'
        lines.append(f"*{letter}:* {text}{colab_typ}")

    corr_emails = []
    for _, row in authors_df.iterrows():
        if bool(row.get("is_corr", False)):
            raw_emails = str(row.get("emails", "")).strip()
            for em in [e.strip() for e in raw_emails.split(",") if e.strip()]:
                corr_emails.append(f'#link("mailto:{em}")[{escape_typst(em)}]')

    if corr_emails:
        lines.append("*\\* Corresponding author:* " + ", ".join(corr_emails))

    body = " \\\n".join(lines)
    return f'''
#text(size: 8pt)[
{body}
]
#v(0.35cm)
'''


def render_typst_page1_asymmetric_grid(theme: dict, meta: dict, blocks_df: pd.DataFrame) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]

    abstracts = get_blocks_by_role(blocks_df, "Abstract")
    abstract_text = " \\\n".join(abstracts) if abstracts else "Abstract text goes here."

    kf_items = []
    for i in range(1, 6):
        kf_items.extend(get_blocks_by_role(blocks_df, f"Key finding {i}"))
    kf_bullets = "\n".join([f"- {item}" for item in kf_items]) if kf_items else "- Key finding 1."

    kw_list = get_blocks_by_role(blocks_df, "Keywords")
    keywords_text = ", ".join(kw_list) if kw_list else "keyword 1; keyword 2; keyword 3"

    fund_list = get_blocks_by_role(blocks_df, "Funding")
    funding_text = " ".join(fund_list) if fund_list else "None."

    sdg_num = int(meta.get("sdg_number", 7))
    sdg_path = get_sdg_icon_path(sdg_num)
    if sdg_path:
        sdg_block = f'#image("{sdg_path}", width: 2cm, height: 2cm)'
    else:
        sdg_block = f'#box(width: 2cm, height: 2cm, stroke: 0.7pt + rgb("{primary}"), fill: rgb("{bg_tint}"), align(center + horizon)[*SDG {sdg_num}*])'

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
      #v(0.35cm)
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
      Received: {escape_typst(meta['received'])} \\
      Revised: {escape_typst(meta['revised'])} \\
      Accepted: {escape_typst(meta['accepted'])} \\
      Available online: {escape_typst(meta['available_online'])}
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


def render_typst_figure(fig: dict, fig_num: int) -> str:
    width_val = "18cm" if fig.get("width") == "18 cm" else "14cm"
    pos = fig.get("position", "auto")
    place_arg = f", placement: {pos}" if pos in ("top", "bottom") else ""
    img_path = fig.get("path", "")
    caption = escape_typst(fig.get("caption", ""))
    img_el = f'#image("{img_path}", width: 100%)' if (img_path and os.path.exists(img_path)) else '#box(width: 100%, height: 3cm, stroke: 0.5pt)[Missing image]'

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
#v(0.25cm)
'''


def render_typst_table(theme: dict, tbl: dict, tbl_num: int) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]
    width_val = "18cm" if tbl.get("width") == "18 cm" else "14cm"
    rows = tbl.get("rows", [])
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    cells_typ = []
    for r_idx, row in enumerate(rows):
        padded = row + [""] * (ncols - len(row))
        for c in padded:
            txt = escape_typst(c)
            if r_idx == 0:
                cells_typ.append(f"[*{txt}*]")
            else:
                cells_typ.append(f"[{txt}]")
    cells_str = ", ".join(cells_typ)
    caption = escape_typst(tbl.get("caption", ""))
    footnote = escape_typst(tbl.get("footnote", ""))
    fn_block = f'#text(size: 8pt)[{footnote}]' if footnote else ""

    return f'''
#align(center)[
  #block(width: {width_val})[
    #align(left)[#text(size: 9pt)[*Table {tbl_num} •* {caption}]]
    #v(0.1cm)
    #table(
      columns: ({", ".join(["1fr"] * ncols)}),
      stroke: (x, y) => (
        top: if y == 0 {{ 1.2pt + rgb("{primary}") }} else if y == 1 {{ 0.8pt + rgb("{primary}") }} else {{ none }},
        bottom: if y == {len(rows) - 1} {{ 1.2pt + rgb("{primary}") }} else {{ none }},
      ),
      fill: (x, y) => if y == 0 {{ rgb("{bg_tint}") }} else {{ none }},
      inset: 5pt,
      {cells_str}
    )
    #align(left)[{fn_block}]
  ]
]
#v(0.25cm)
'''


def render_typst_equation(eq_text: str, eq_num: int) -> str:
    return f'''
#align(center)[
  #block(width: 14cm)[
    #grid(
      columns: (1fr, auto),
      align: (center + horizon, right + horizon),
      [#text(style: "italic")[{eq_text}]],
      [({eq_num})]
    )
  ]
]
#v(0.2cm)
'''


def render_typst_body_and_headings(theme: dict, blocks_df: pd.DataFrame, figures: list[dict], tables: list[dict]) -> str:
    primary = theme["primary_color"]
    out = []
    eq_counter = 1

    for _, row in blocks_df.iterrows():
        role = row["role"]
        txt = row["text"]
        if role == "H1 (Section)":
            out.append(f'''
#align(center)[
  #block(width: 14cm, align(left)[
    #v(0.25cm)
    #text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.2cm)
    #line(length: 100%, stroke: 1.5pt + rgb("{primary}"))
    #v(0.1cm)
  ])
]''')
        elif role == "H2 (Subsection)":
            out.append(f'''
#align(center)[
  #block(width: 14cm, align(left)[
    #v(0.15cm)
    #text(size: 10.5pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.2cm)
    #line(length: 100%, stroke: 0.7pt + rgb("{primary}"))
    #v(0.1cm)
  ])
]''')
        elif role == "H3 (Sub-subsection)":
            out.append(f'''
#align(center)[
  #block(width: 14cm, align(left)[
    #v(0.1cm)
    #text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"))[{txt}]
    #v(-0.2cm)
    #line(length: 100%, stroke: 0.4pt + rgb("{primary}"))
    #v(0.05cm)
  ])
]''')
        elif role == "Body text":
            out.append(f'#align(center)[#block(width: 14cm)[#par(first-line-indent: 0.75cm)[{txt}]]]')
        elif role == "Equation":
            out.append(render_typst_equation(txt, eq_counter))
            eq_counter += 1

    for i, fig in enumerate(figures, start=1):
        out.append(render_typst_figure(fig, i))

    for i, tbl in enumerate(tables, start=1):
        out.append(render_typst_table(theme, tbl, i))

    return "\n".join(out)


def render_typst_disclaimers_two_col(theme: dict, disclaimers: dict, credit_df: pd.DataFrame) -> str:
    primary = theme["primary_color"]
    credit_lines = []
    for _, row in credit_df.iterrows():
        auths = str(row.get("authors", "")).strip()
        if auths:
            credit_lines.append(f"*{escape_typst(row['role'])}:* {escape_typst(auths)}")
    credit_block = " \\\n".join(credit_lines) if credit_lines else "Not specified."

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


def render_typst_references_two_col(theme: dict, blocks_df: pd.DataFrame) -> str:
    primary = theme["primary_color"]
    refs = get_blocks_by_role(blocks_df, "References")
    if not refs:
        return ""
    ref_body = "\n\n".join([f"#par(hanging-indent: 0.5cm)[{r}]" for r in refs])
    return f'''
#v(0.3cm)
#text(size: 11.5pt, weight: "bold", fill: rgb("{primary}"))[References]
#v(-0.2cm)
#line(length: 100%, stroke: 1.5pt + rgb("{primary}"))
#v(0.15cm)
#columns(2, gutter: 14pt)[
  #set text(size: 8pt)
{ref_body}
]
'''


def build_typst_document(theme, meta, authors_df, affiliations_df, blocks_df, figures, tables, disclaimers, credit_df) -> str:
    qr_bytes = generate_qr_code(meta["doi"])
    qr_path = os.path.join(TEMP_ASSETS_DIR, "qr_current.png").replace("\\", "/")
    with open(qr_path, "wb") as f:
        f.write(qr_bytes)

    parts = [
        render_typst_page_setup(theme, meta),
        render_typst_page1_header(theme, meta),
        render_typst_badges_and_qr(meta, qr_path),
        render_typst_title_and_authors(theme, meta, authors_df, blocks_df),
        render_typst_affiliations(affiliations_df, authors_df),
        render_typst_page1_asymmetric_grid(theme, meta, blocks_df),
        render_typst_body_and_headings(theme, blocks_df, figures, tables),
        render_typst_disclaimers_two_col(theme, disclaimers, credit_df),
        render_typst_references_two_col(theme, blocks_df),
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
    themes = discover_theme_files()
    if themes:
        col_a, col_b = st.columns([3, 1])
        chosen = col_a.selectbox("Темы в корне репозитория:", themes)
        if col_b.button("Загрузить тему", use_container_width=True):
            st.session_state.theme = load_theme_json(chosen)
            st.success(f"Загружено: {chosen}")

    with st.form("form_theme"):
        c1, c2, c3 = st.columns(3)
        year = c1.number_input("Год темы", value=int(st.session_state.theme.get("year", 2027)), step=1)
        primary = c2.color_picker("Основной цвет", st.session_state.theme.get("primary_color", "#1F4E79"))
        bg_tint = c3.color_picker("Цвет подложки", st.session_state.theme.get("bg_tint_color", "#EEF3F8"))

        c4, c5 = st.columns(2)
        hdr_col = c4.color_picker("Цвет колонтитулов", st.session_state.theme.get("header_text_color", "#5B84A2"))
        logo_file = c5.file_uploader("Логотип журнала (PNG/SVG)", type=["png", "svg", "jpg"])

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.theme.update({
                "year": year,
                "primary_color": primary,
                "bg_tint_color": bg_tint,
                "header_text_color": hdr_col,
            })
            if logo_file is not None:
                st.session_state.theme["logo_path"] = save_uploaded_asset(logo_file)
            st.success("Тема применена.")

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

        c5, c6, c7 = st.columns([2, 1, 1])
        doi = c5.text_input("DOI", value=m["doi"])
        date_stamp = c6.text_input("Дата CrossMark (YYYY-MM-DD)", value=m["date_stamp"])
        sdg = c7.selectbox("SDG (1–17)", options=list(range(1, 18)), index=int(m["sdg_number"]) - 1)

        title = st.text_input("Название статьи (если не задано в парсере)", value=m["title"])

        d1, d2, d3, d4 = st.columns(4)
        rec = d1.text_input("Received", value=m["received"])
        rev = d2.text_input("Revised", value=m["revised"])
        acc = d3.text_input("Accepted", value=m["accepted"])
        avl = d4.text_input("Available online", value=m["available_online"])

        s1, s2 = st.columns(2)
        supp_url = s1.text_input("Ссылка Supplementary materials", value=m["supp_url"])
        peer_url = s2.text_input("Ссылка Transparent peer-review", value=m["peer_review_url"])

        st.subheader("Аффилиации")
        ed_affils = st.data_editor(st.session_state.affiliations_df, num_rows="dynamic", use_container_width=True, key="ed_affils")

        st.subheader("Авторы (аффилиации и email можно указывать через запятую)")
        ed_authors = st.data_editor(st.session_state.authors_df, num_rows="dynamic", use_container_width=True, key="ed_authors")

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.meta.update({
                "article_type": a_type,
                "year": year,
                "vol": vol,
                "issue": issue,
                "doi": doi,
                "date_stamp": date_stamp,
                "sdg_number": sdg,
                "title": title,
                "received": rec,
                "revised": rev,
                "accepted": acc,
                "available_online": avl,
                "supp_url": supp_url,
                "peer_review_url": peer_url,
            })
            st.session_state.affiliations_df = ed_affils
            st.session_state.authors_df = ed_authors
            st.success("Метаданные, авторы и аффилиации сохранены.")


def render_tab_parser_and_tagging():
    up_docx = st.file_uploader("Загрузить рукопись (.docx)", type=["docx"])
    if up_docx and st.button("Распарсить .docx"):
        df_blocks, parsed_tables = parse_docx(up_docx.getvalue())
        st.session_state.parsed_blocks = df_blocks
        st.session_state.tables = parsed_tables
        st.success(f"Найдено фрагментов: {len(df_blocks)}, таблиц: {len(parsed_tables)}.")

    if not st.session_state.parsed_blocks.empty:
        with st.form("form_tagging"):
            edited = st.data_editor(
                st.session_state.parsed_blocks,
                use_container_width=True,
                num_rows="dynamic",
                column_config={
                    "role": st.column_config.SelectboxColumn("Роль", options=BLOCK_ROLES, required=True),
                    "width": st.column_config.SelectboxColumn("Ширина", options=["14 cm", "18 cm"]),
                    "position": st.column_config.SelectboxColumn("Позиция", options=["auto", "top", "bottom", "here"]),
                },
            )
            if st.form_submit_button("Apply", type="primary"):
                st.session_state.parsed_blocks = edited
                st.success("Разметка применена.")


def render_tab_media_and_tables():
    with st.form("form_add_figure"):
        st.subheader("Добавить рисунок")
        fig_file = st.file_uploader("Файл рисунка (PNG/JPG/SVG)", type=["png", "jpg", "jpeg", "svg"])
        c1, c2 = st.columns(2)
        f_width = c1.selectbox("Ширина", ["14 cm", "18 cm"])
        f_pos = c2.selectbox("Позиция", ["auto", "top", "bottom", "here"])
        f_cap = st.text_input("Подрисуночная подпись")

        if st.form_submit_button("Apply (Добавить рисунок)", type="primary"):
            if fig_file is not None:
                ok_dpi, dpi_val = validate_image_dpi(fig_file.getvalue())
                if not ok_dpi and dpi_val > 0:
                    st.warning(f"Разрешение рисунка {dpi_val} dpi (рекомендуется ≥ 300 dpi).")
                path = save_uploaded_asset(fig_file)
                st.session_state.figures.append({
                    "path": path,
                    "width": f_width,
                    "position": f_pos,
                    "caption": f_cap,
                })
                st.success("Рисунок добавлен.")

    if st.session_state.figures:
        st.write("Загруженные рисунки:", pd.DataFrame(st.session_state.figures))

    if st.session_state.tables:
        with st.form("form_tables"):
            st.subheader("Настройки распознанных таблиц")
            for idx, tbl in enumerate(st.session_state.tables):
                st.markdown(f"**Table {idx + 1}**")
                c1, c2 = st.columns(2)
                tbl["width"] = c1.selectbox(f"Ширина Table {idx + 1}", ["14 cm", "18 cm"], index=0 if tbl["width"] == "14 cm" else 1)
                tbl["position"] = c2.selectbox(f"Позиция Table {idx + 1}", ["auto", "top", "bottom", "here"])
                tbl["caption"] = st.text_input(f"Подпись Table {idx + 1}", value=tbl["caption"])
                tbl["footnote"] = st.text_input(f"Сноска под Table {idx + 1}", value=tbl["footnote"])
            if st.form_submit_button("Apply (Сохранить таблицы)", type="primary"):
                st.success("Настройки таблиц сохранены.")


def render_tab_disclaimers():
    with st.form("form_disclaimers"):
        d = st.session_state.disclaimers
        d_supp = st.text_area("Supplementary materials", value=d["supplementary"], height=70)
        d_data = st.text_area("Data availability statement", value=d["data_availability"], height=70)
        d_ack = st.text_area("Acknowledgments", value=d["acknowledgments"], height=70)
        d_coi = st.text_area("Conflict of interest", value=d["conflict_of_interest"], height=70)
        d_add = st.text_area("Additional information", value=d["additional_info"], height=70)

        st.subheader("Author contributions (CRediT)")
        ed_credit = st.data_editor(st.session_state.credit_df, use_container_width=True, key="ed_credit")

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.disclaimers = {
                "supplementary": d_supp,
                "data_availability": d_data,
                "acknowledgments": d_ack,
                "conflict_of_interest": d_coi,
                "additional_info": d_add,
            }
            st.session_state.credit_df = ed_credit
            st.success("Дисклеймеры и CRediT сохранены.")


def render_tab_preview_and_export():
    c1, c2 = st.columns(2)
    with c1:
        proj_up = st.file_uploader("Загрузить сохраненный проект (article.json)", type=["json"])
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
            st.session_state.authors_df,
            st.session_state.affiliations_df,
            st.session_state.parsed_blocks,
            st.session_state.figures,
            st.session_state.tables,
            st.session_state.disclaimers,
            st.session_state.credit_df,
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
            file_name=f"CTA_{st.session_state.meta['year']}.pdf",
            mime="application/pdf",
        )

    if st.session_state.typst_source:
        with st.expander("Показать сгенерированный код Typst"):
            st.code(st.session_state.typst_source, language="typst")


def main():
    init_session_state()
    st.title("Chimica Techno Acta — Typesetter")
    tabs = st.tabs([
        "1. Тема (JSON)",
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
