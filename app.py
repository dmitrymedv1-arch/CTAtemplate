import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import json
import glob
import os
import io
import re
import copy
import struct
import zipfile
import datetime
import base64
import shutil
import subprocess
import tempfile
import qrcode
import doi as cta_doi
import docx
import html_exporter
import recommendations as cta_rec
from docx.oxml import parse_xml
from docx.oxml.ns import qn
import typst
from PIL import Image

try:
    import fitz
    HAS_PYMUPDF = True
except ImportError:
    HAS_PYMUPDF = False

try:
    import olefile
    HAS_OLEFILE = True
except ImportError:
    HAS_OLEFILE = False

try:
    from rapid_latex_ocr import LaTeXOCR
    HAS_RAPID_OCR = True
except ImportError:
    HAS_RAPID_OCR = False

SOFFICE_PATH = shutil.which("soffice") or shutil.which("libreoffice")

st.set_page_config(page_title="CTA Typesetter", layout="wide")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMP_ASSETS_DIR = "_temp_assets"
os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)

ARTICLE_TYPES = ["ARTICLE", "FOCUS REVIEW", "REVIEW"]
LAYOUT_MODES = ["1 колонка (14 см)", "2 колонки"]

BLOCK_ROLES = [
    "Ignore",
    "Title",
    "Authors",
    "Affiliations",
    "Abstract",
    "Keywords",
    "Key findings",
    "H1 (Section)",
    "H2 (Subsection)",
    "H3 (Sub-subsection)",
    "Body text",
    "Equation",
    "Figure caption",
    "Scheme caption",
    "Table caption",
    "Funding",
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

UNITS_PATTERN = (
    r"(?:"
    r"°C|°F|K|"
    r"[nμµmc kMG]?[WVAFJSΩ]|eV|Hz|kHz|MHz|GHz|"
    r"[nμµmc kM]?m|[nμµm k]?g|[nμµm]?L|mol|mmol|μmol|"
    r"ms|μs|ns|min|h|s|Pa|kPa|MPa|GPa|bar|mbar|atm|rpm|"
    r"wt\.?%|at\.?%|vol\.?%|%"
    r")"
)

UNICODE_TO_LATEX = {
    "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ", "δ": r"\delta ",
    "ε": r"\varepsilon ", "ϵ": r"\epsilon ", "ζ": r"\zeta ", "η": r"\eta ",
    "θ": r"\theta ", "ι": r"\iota ", "κ": r"\kappa ", "λ": r"\lambda ",
    "μ": r"\mu ", "µ": r"\mu ", "ν": r"\nu ", "ξ": r"\xi ",
    "π": r"\pi ", "ρ": r"\rho ", "σ": r"\sigma ", "τ": r"\tau ",
    "υ": r"\upsilon ", "φ": r"\varphi ", "ϕ": r"\phi ", "χ": r"\chi ",
    "ψ": r"\psi ", "ω": r"\omega ",
    "Γ": r"\Gamma ", "Δ": r"\Delta ", "∆": r"\Delta ", "Θ": r"\Theta ",
    "Λ": r"\Lambda ", "Ξ": r"\Xi ", "Π": r"\Pi ", "Σ": r"\Sigma ",
    "Φ": r"\Phi ", "Ψ": r"\Psi ", "Ω": r"\Omega ",
    "±": r"\pm ", "∓": r"\mp ", "×": r"\times ", "÷": r"\div ",
    "·": r"\cdot ", "⋅": r"\cdot ", "∙": r"\cdot ",
    "≤": r"\leq ", "≥": r"\geq ", "≠": r"\neq ", "≈": r"\approx ",
    "≡": r"\equiv ", "∝": r"\propto ", "∞": r"\infty ", "∂": r"\partial ",
    "∇": r"\nabla ", "∑": r"\sum ", "∏": r"\prod ", "∫": r"\int ",
    "→": r"\to ", "←": r"\leftarrow ", "↔": r"\leftrightarrow ",
    "⇒": r"\Rightarrow ", "⇔": r"\Leftrightarrow ", "⇌": r"\rightleftharpoons ",
    "−": "-", "–": "-", "—": "-", "′": "'", "″": "''", "°": r"^\circ ",
    "‖": r"\parallel ", "∥": r"\parallel ",
}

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

SCHEME_MENTION_RE = re.compile(r"\b(?:Schemes?|Схем[аы]?)\s+(?:S?\d+)\b", re.IGNORECASE)

EQ_NUM_TOKEN_PAT = r"\d+(?:[a-zа-яё]|\.\d+|'{1,3}|′{1,3}|″)?"
EQ_NUM_ONLY_RE = re.compile(rf"^[.,;:\s]*\(({EQ_NUM_TOKEN_PAT})\)[.,;:\s]*$")
EQ_TRAILING_NUM_RE = re.compile(rf"\s*\(({EQ_NUM_TOKEN_PAT})\)\s*$")
EQ_MATH_MARKER_RE = re.compile(r"[=→←↔⇌±∓×÷≤≥≠≈Δ∆∑∫∏\t]|\s{2,}\(")

_CYR_TO_LAT_EQ = str.maketrans({
    "а": "a", "б": "b", "в": "b", "с": "c", "д": "d", "е": "e",
    "А": "a", "Б": "b", "В": "b", "С": "c", "Д": "d", "Е": "e",
})


def normalize_eq_label(raw_lbl: str) -> str:
    s = str(raw_lbl or "").strip()
    s = s.replace("″", "''").replace("′", "'").translate(_CYR_TO_LAT_EQ)
    return s


def eq_label_to_typst_id(lbl: str) -> str:
    norm = normalize_eq_label(lbl)
    safe = norm.replace("'", "p")
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", safe)
    return f"eq-{safe}"


def _get_image_px_info(img_path: str) -> str:
    if not img_path or not os.path.exists(img_path):
        return ""
    if img_path.lower().endswith(".svg"):
        return "SVG"
    try:
        with Image.open(img_path) as im:
            w, h = im.size
            return f"{w}×{h} px"
    except Exception:
        return ""


def _extract_embedded_image_from_paragraph(paragraph, file_stem: str) -> tuple[bool, str]:
    """Извлекает картинку из w:object (DrawCad/ChemDraw) или w:drawing/w:pict и сохраняет в TEMP_ASSETS_DIR."""
    rels = paragraph.part.rels
    r_id = None

    # 1. Не-MathType OLE-объекты (ChemDraw, DrawCad, ChemSketch и т.д.)
    for obj_el in paragraph._p.findall(f".//{qn('w:object')}"):
        ole_el = obj_el.find(".//{urn:schemas-microsoft-com:office:office}OLEObject")
        if ole_el is not None:
            prog_id = (ole_el.get("ProgID") or "").lower()
            if "equation" in prog_id or "mathtype" in prog_id:
                continue
        img_el = obj_el.find(".//{urn:schemas-microsoft-com:vml}imagedata")
        if img_el is not None:
            r_id = img_el.get(qn("r:id"))
            if r_id:
                break

    # 2. Встроенные рисунки DrawingML (w:drawing -> a:blip)
    if not r_id:
        blip = paragraph._p.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip")
        if blip is not None:
            r_id = blip.get(qn("r:embed"))

    # 3. Устаревшие VML-картинки (w:pict -> v:imagedata)
    if not r_id:
        pict = paragraph._p.find(f".//{qn('w:pict')}")
        if pict is not None:
            img_el = pict.find(".//{urn:schemas-microsoft-com:vml}imagedata")
            if img_el is not None:
                r_id = img_el.get(qn("r:id"))

    if not r_id:
        return False, ""

    if r_id not in rels:
        return True, ""

    try:
        part = rels[r_id].target_part
        ext = (os.path.splitext(str(part.partname))[1] or ".png").lower()
        os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)

        if ext == ".svg":
            out_path = os.path.join(TEMP_ASSETS_DIR, f"{file_stem}.svg").replace("\\", "/")
            with open(out_path, "wb") as f:
                f.write(part.blob)
            return True, out_path

        # Для формул/реакций и WMF/EMF сначала конвертируем и обрезаем пустые поля
        if file_stem.startswith("eq_") or ext in (".wmf", ".emf"):
            png_bytes = _convert_formula_preview_to_png(part.blob, ext)
            if png_bytes:
                opt_bytes, opt_ext = _optimize_raster_bytes(png_bytes, "png")
                out_path = os.path.join(TEMP_ASSETS_DIR, f"{file_stem}.{opt_ext}").replace("\\", "/")
                with open(out_path, "wb") as f:
                    f.write(opt_bytes)
                return True, out_path

        # Для обычных встроенных рисунков (JPG/PNG) оптимизируем напрямую без принудительного перевода в RGBA PNG
        if ext in (".jpg", ".jpeg", ".png"):
            opt_bytes, opt_ext = _optimize_raster_bytes(part.blob, ext)
            out_path = os.path.join(TEMP_ASSETS_DIR, f"{file_stem}.{opt_ext}").replace("\\", "/")
            with open(out_path, "wb") as f:
                f.write(opt_bytes)
            return True, out_path

        # Прочие форматы (TIFF, BMP и т.д.)
        png_bytes = _convert_formula_preview_to_png(part.blob, ext)
        if png_bytes:
            opt_bytes, opt_ext = _optimize_raster_bytes(png_bytes, "png")
            out_path = os.path.join(TEMP_ASSETS_DIR, f"{file_stem}.{opt_ext}").replace("\\", "/")
            with open(out_path, "wb") as f:
                f.write(opt_bytes)
            return True, out_path
    except Exception:
        pass
    return True, ""

def init_session_state():
    if "theme" not in st.session_state:
        themes = discover_theme_files()
        if themes:
            st.session_state.theme = load_theme_json(themes[0])
        else:
            st.session_state.theme = {
                "year": 2026,
                "primary_color": "#6B1D1D",
                "header_text_color": "#8C4A4A",
                "bg_tint_color": "#F7EFEF",
                "layout_mode": "2 колонки",
                "logo_path": "assets/logo_cta.png",
                "publisher": "published by Ural Federal University",
                "eissn": "eISSN 2411-1414",
                "journal_url": "chimicatechnoacta.ru",
            }

    if "meta_gen" not in st.session_state:
        st.session_state.meta_gen = 0
    if "meta" not in st.session_state:
        today = datetime.date.today()
        st.session_state.meta = {
            "article_type": "ARTICLE",
            "year": int(st.session_state.theme.get("year", today.year)),
            "vol": "14(1)",
            "issue": "10434",
            "doi": "10.15826/chimtech.10434",
            "title": "Title of this manuscript",
            "received": today.isoformat(),
            "revised": today.isoformat(),
            "accepted": today.isoformat(),
            "available_online": today.isoformat(),
            "has_supp": False,
            "has_peer_review": False,
            "include_toc": False,
            "sdg_number": 7,
        }

    if "fm_gen" not in st.session_state:
        st.session_state.fm_gen = 0
    if "front_matter" not in st.session_state:
        st.session_state.front_matter = {
            "abstract": "Abstract text goes here.",
            "keywords": "keyword 1; keyword 2; keyword 3",
            "key_findings": ["Key finding 1.", "Key finding 2.", "Key finding 3.", "", ""],
            "funding": "None.",
        }

    if "affiliations_df" not in st.session_state:
        st.session_state.affiliations_df = pd.DataFrame([
            {"letter": "a", "text": "Institute of Chemical Engineering, Ural Federal University, Ekaterinburg 620009, Russia", "colab_url": ""},
            {"letter": "b", "text": "School of Chemical Sciences, The University of Auckland, Auckland 1142, New Zealand", "colab_url": ""},
        ])

    if "authors_gen" not in st.session_state:
        st.session_state.authors_gen = 0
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

    if "raw_authors_preview" not in st.session_state:
        st.session_state.raw_authors_preview = ""
    if "raw_affils_preview" not in st.session_state:
        st.session_state.raw_affils_preview = ""
    if "parsed_blocks" not in st.session_state:
        st.session_state.parsed_blocks = []
    if "undo_stack" not in st.session_state:
        st.session_state.undo_stack = []
    if "figures" not in st.session_state:
        st.session_state.figures = []
    if "schemes" not in st.session_state:
        st.session_state.schemes = []
    if "tables" not in st.session_state:
        st.session_state.tables = []
    if "disc_gen" not in st.session_state:
        st.session_state.disc_gen = 0
    if "media_gen" not in st.session_state:
        st.session_state.media_gen = 0
    if "disclaimers" not in st.session_state:
        st.session_state.disclaimers = {
            "supplementary": "No supplementary materials are available.",
            "data_availability": "Data will be made available on request.",
            "acknowledgments": "None.",
            "conflict_of_interest": "The authors declare no conflict of interest.",
            "additional_info": "",
            "additional_info_body_style": False,
            "additional_photos": [],
        }
    if "pdf_bytes" not in st.session_state:
        st.session_state.pdf_bytes = None
    if "authors_print_pdf_bytes" not in st.session_state:
        st.session_state.authors_print_pdf_bytes = None
    if "proof_pdf_bytes" not in st.session_state:
        st.session_state.proof_pdf_bytes = None
    if "ojs_html_zip_bytes" not in st.session_state:
        st.session_state.ojs_html_zip_bytes = None
    if "proof_aq_state" not in st.session_state:
        st.session_state.proof_aq_state = {"general_notes": "", "auto_overrides": {}}
    if "ap_cover_path" not in st.session_state:
        st.session_state.ap_cover_path = ""
    if "ap_issue_url" not in st.session_state:
        st.session_state.ap_issue_url = "https://chimicatechnoacta.ru"
    if "typst_source" not in st.session_state:
        st.session_state.typst_source = ""
    if "diagnostics" not in st.session_state:
        st.session_state.diagnostics = []
    if "source_docx_bytes" not in st.session_state:
        st.session_state.source_docx_bytes = None
    if "source_docx_name" not in st.session_state:
        st.session_state.source_docx_name = ""
    if "proof_changes" not in st.session_state:
        st.session_state.proof_changes = {}
    if "proof_editing_id" not in st.session_state:
        st.session_state.proof_editing_id = None
    if "show_recommendations" not in st.session_state:
        st.session_state.show_recommendations = True
    if "cta_recommendations" not in st.session_state:
        st.session_state.cta_recommendations = []
    if "cta_recommendations_meta" not in st.session_state:
        st.session_state.cta_recommendations_meta = {}
    if "recommendations_target" not in st.session_state:
        st.session_state.recommendations_target = "pdf_and_ap"
        

def discover_theme_files() -> list[str]:
    return sorted(glob.glob("theme*.json"), reverse=True)


def load_theme_json(filepath: str) -> dict:
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def export_theme_json(theme: dict) -> str:
    return json.dumps(theme, indent=2, ensure_ascii=False)


def sanitize_filename(name: str, fallback: str = "article") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        return fallback
    return cleaned[:180]


def get_pdf_filename() -> str:
    meta = st.session_state.meta
    fallback = f"CTA_{meta.get('year', '2026')}_{meta.get('issue', 'article')}"
    safe_title = sanitize_filename(meta.get("title", ""), fallback=fallback)
    return f"{safe_title}.pdf"


def get_project_zip_filename() -> str:
    meta = st.session_state.meta
    year = re.sub(r"[^0-9]", "", str(meta.get("year", "2026"))) or "2026"
    issue = re.sub(r"[^a-zA-Z0-9_-]", "", str(meta.get("issue", "article"))) or "article"
    return f"CTA_{year}_{issue}_project.zip"


def export_project_zip() -> bytes:
    buf = io.BytesIO()
    figures_copy = copy.deepcopy(st.session_state.figures)
    schemes_copy = copy.deepcopy(st.session_state.schemes)
    blocks_copy = copy.deepcopy(st.session_state.parsed_blocks)
    disclaimers_copy = copy.deepcopy(st.session_state.disclaimers)

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, fig in enumerate(figures_copy):
            p = fig.get("path", "")
            if p and os.path.exists(p):
                ext = os.path.splitext(p)[1] or ".png"
                arc_name = f"media/fig_{idx + 1}_{os.path.basename(p)}"
                if not arc_name.lower().endswith(ext.lower()):
                    arc_name += ext
                zf.write(p, arcname=arc_name)
                fig["zip_media_path"] = arc_name
            else:
                fig["zip_media_path"] = ""

        for idx, sch in enumerate(schemes_copy):
            p = sch.get("path", "")
            if p and os.path.exists(p):
                ext = os.path.splitext(p)[1] or ".png"
                arc_name = f"media/sch_{idx + 1}_{os.path.basename(p)}"
                if not arc_name.lower().endswith(ext.lower()):
                    arc_name += ext
                zf.write(p, arcname=arc_name)
                sch["zip_media_path"] = arc_name
            else:
                sch["zip_media_path"] = ""

        for b in blocks_copy:
            if b.get("role") == "Equation":
                p = b.get("eq_img_path", "")
                if p and os.path.exists(p):
                    ext = os.path.splitext(p)[1] or ".png"
                    arc_name = f"media/eq_{b['id']}_{os.path.basename(p)}"
                    if not arc_name.lower().endswith(ext.lower()):
                        arc_name += ext
                    zf.write(p, arcname=arc_name)
                    b["zip_eq_img_path"] = arc_name
                else:
                    b["zip_eq_img_path"] = ""

        for idx, ph in enumerate(disclaimers_copy.get("additional_photos", [])):
            p = ph.get("path", "")
            if p and os.path.exists(p):
                ext = os.path.splitext(p)[1] or ".png"
                arc_name = f"media/add_photo_{idx + 1}_{os.path.basename(p)}"
                if not arc_name.lower().endswith(ext.lower()):
                    arc_name += ext
                zf.write(p, arcname=arc_name)
                ph["zip_media_path"] = arc_name
            else:
                ph["zip_media_path"] = ""
        
        source_arc_name = ""
        if st.session_state.get("source_docx_bytes"):
            safe_doc = sanitize_filename(st.session_state.get("source_docx_name") or "manuscript.docx", fallback="manuscript.docx")
            if not safe_doc.lower().endswith((".docx", ".doc")):
                safe_doc += ".docx"
            source_arc_name = f"source/{safe_doc}"
            zf.writestr(source_arc_name, st.session_state.source_docx_bytes)

        ap_cover_arc = ""
        ap_cover_p = st.session_state.get("ap_cover_path", "")
        if ap_cover_p and os.path.exists(ap_cover_p):
            ext = os.path.splitext(ap_cover_p)[1] or ".png"
            ap_cover_arc = f"media/ap_issue_cover{ext}"
            zf.write(ap_cover_p, arcname=ap_cover_arc)

        payload = {
            "version": 2,
            "theme": st.session_state.theme,
            "meta": st.session_state.meta,
            "front_matter": st.session_state.front_matter,
            "affiliations": st.session_state.affiliations_df.to_dict(orient="records"),
            "authors": st.session_state.authors,
            "raw_authors_preview": st.session_state.raw_authors_preview,
            "raw_affils_preview": st.session_state.raw_affils_preview,
            "parsed_blocks": blocks_copy,
            "figures": figures_copy,
            "schemes": schemes_copy,
            "tables": st.session_state.tables,
            "disclaimers": disclaimers_copy,
            "proof_changes": st.session_state.get("proof_changes", {}),
            "source_docx_arc": source_arc_name,
            "proof_aq_state": st.session_state.get("proof_aq_state", {"general_notes": "", "auto_overrides": {}}),
            "source_docx_name": st.session_state.get("source_docx_name", ""),
            "ap_cover_arc": ap_cover_arc,
            "ap_issue_url": st.session_state.get("ap_issue_url", "https://chimicatechnoacta.ru"),
            "show_recommendations": st.session_state.get("show_recommendations", True),
            "cta_recommendations": st.session_state.get("cta_recommendations", []),
            "cta_recommendations_meta": st.session_state.get("cta_recommendations_meta", {}),
            "recommendations_target": st.session_state.get("recommendations_target", "pdf_and_ap"),
        }
        zf.writestr("project.json", json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))

        doi_val = st.session_state.meta.get("doi", "")
        if doi_val:
            primary_col = st.session_state.theme.get("primary_color", "#6B1D1D")
            zf.writestr("qr/qr_black.png", generate_qr_code(doi_val, fill_color="black"))
            zf.writestr("qr/qr_primary.png", generate_qr_code(doi_val, fill_color=primary_col))

    return buf.getvalue()


def load_project_zip(uploaded_file) -> None:
    raw_bytes = uploaded_file.getvalue()
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        if "project.json" not in zf.namelist():
            raise ValueError("В архиве не найден файл project.json.")
        data = json.loads(zf.read("project.json").decode("utf-8"))

        if os.path.exists(TEMP_ASSETS_DIR):
            shutil.rmtree(TEMP_ASSETS_DIR, ignore_errors=True)
        os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)

        figures_restored = []
        for fig in data.get("figures", []):
            arc_p = fig.pop("zip_media_path", "")
            if arc_p and arc_p in zf.namelist():
                fname = os.path.basename(arc_p)
                out_path = os.path.join(TEMP_ASSETS_DIR, fname).replace("\\", "/")
                with open(out_path, "wb") as f:
                    f.write(zf.read(arc_p))
                fig["path"] = out_path
            else:
                fig["path"] = ""
            figures_restored.append(fig)

        schemes_restored = []
        for sch in data.get("schemes", []):
            arc_p = sch.pop("zip_media_path", "")
            if arc_p and arc_p in zf.namelist():
                fname = os.path.basename(arc_p)
                out_path = os.path.join(TEMP_ASSETS_DIR, fname).replace("\\", "/")
                with open(out_path, "wb") as f:
                    f.write(zf.read(arc_p))
                sch["path"] = out_path
            else:
                sch["path"] = ""
            schemes_restored.append(sch)

        blocks_restored = []
        for b in data.get("parsed_blocks", []):
            arc_p = b.pop("zip_eq_img_path", "")
            if arc_p and arc_p in zf.namelist():
                fname = os.path.basename(arc_p)
                out_path = os.path.join(TEMP_ASSETS_DIR, fname).replace("\\", "/")
                with open(out_path, "wb") as f:
                    f.write(zf.read(arc_p))
                b["eq_img_path"] = out_path
            blocks_restored.append(b)

        src_arc = data.get("source_docx_arc", "")
        if src_arc and src_arc in zf.namelist():
            st.session_state.source_docx_bytes = zf.read(src_arc)
            st.session_state.source_docx_name = data.get("source_docx_name") or os.path.basename(src_arc)
        else:
            st.session_state.source_docx_bytes = None
            st.session_state.source_docx_name = ""

        ap_arc = data.get("ap_cover_arc", "")
        if ap_arc and ap_arc in zf.namelist():
            out_ap = os.path.join(TEMP_ASSETS_DIR, os.path.basename(ap_arc)).replace("\\", "/")
            with open(out_ap, "wb") as f:
                f.write(zf.read(ap_arc))
            st.session_state.ap_cover_path = out_ap
        else:
            st.session_state.ap_cover_path = ""
        st.session_state.ap_issue_url = data.get("ap_issue_url", "https://chimicatechnoacta.ru")
        st.session_state.authors_print_pdf_bytes = None
        st.session_state.proof_pdf_bytes = None
        st.session_state.ojs_html_zip_bytes = None
        st.session_state.pop("tab7_ap_issue_url", None)
        st.session_state.pop("tab8_ap_issue_url", None)

    _clear_author_widget_keys()
    _bump_ui_generations(meta=True, fm=True, disc=True, media=True)
    st.session_state.theme = data.get("theme", st.session_state.theme)
    st.session_state.meta = data.get("meta", st.session_state.meta)
    st.session_state.front_matter = data.get("front_matter", st.session_state.front_matter)
    aff_records = data.get("affiliations", [])
    st.session_state.affiliations_df = pd.DataFrame(aff_records) if aff_records else pd.DataFrame(columns=["letter", "text", "colab_url"])
    st.session_state.authors = data.get("authors", [])
    st.session_state.raw_authors_preview = data.get("raw_authors_preview", "")
    st.session_state.raw_affils_preview = data.get("raw_affils_preview", "")
    st.session_state.parsed_blocks = blocks_restored
    st.session_state.figures = figures_restored
    st.session_state.schemes = schemes_restored
    st.session_state.tables = data.get("tables", [])
    restored_disc = data.get("disclaimers", st.session_state.disclaimers)
    restored_disc.setdefault("additional_info_body_style", False)
    restored_photos = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf_ph:
        for ph in restored_disc.get("additional_photos", []):
            arc_p = ph.pop("zip_media_path", "")
            if arc_p and arc_p in zf_ph.namelist():
                out_path = os.path.join(TEMP_ASSETS_DIR, os.path.basename(arc_p)).replace("\\", "/")
                with open(out_path, "wb") as f:
                    f.write(zf_ph.read(arc_p))
                ph["path"] = out_path
            else:
                ph["path"] = ""
            restored_photos.append(ph)
    restored_disc["additional_photos"] = restored_photos
    st.session_state.disclaimers = restored_disc
    st.session_state.proof_aq_state = data.get(
        "proof_aq_state", {"general_notes": "", "auto_overrides": {}}
    )
    st.session_state.pop("tab8_general_aq", None)
    for k in list(st.session_state.keys()):
        if k.startswith(("aq_auto_use_", "aq_auto_txt_")):
            st.session_state.pop(k, None)
    st.session_state.undo_stack = []
    st.session_state.pdf_bytes = None
    st.session_state.typst_source = ""
    st.session_state.diagnostics = []
    st.session_state.proof_changes = data.get("proof_changes", {})
    st.session_state.proof_editing_id = None
    st.session_state.show_recommendations = data.get("show_recommendations", True)
    st.session_state.cta_recommendations = data.get("cta_recommendations", [])
    st.session_state.cta_recommendations_meta = data.get("cta_recommendations_meta", {})
    st.session_state.recommendations_target = data.get("recommendations_target", "pdf_and_ap")


def parse_iso_date(val: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(str(val))
    except Exception:
        return datetime.date.today()


MONTHS_EN = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def format_display_date(iso_str: str) -> str:
    if not str(iso_str or "").strip():
        return ""
    d = parse_iso_date(iso_str)
    return f"{MONTHS_EN[d.month]} {d.day}, {d.year}"


def build_crossmark_url(doi: str, date_stamp_iso: str) -> str:
    clean_doi = doi.replace("https://doi.org/", "").strip()
    return f"https://crossmark.crossref.org/dialog/?doi=https://doi.org/{clean_doi}&domain=pdf&date_stamp={date_stamp_iso}"


@st.cache_data
def generate_qr_code(doi: str, fill_color: str = "black") -> bytes:
    clean_doi = doi.replace("https://doi.org/", "").strip()
    qr = qrcode.QRCode(box_size=10, border=1)
    qr.add_data(f"https://doi.org/{clean_doi}")
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_sdg_icon_path(sdg_number: int) -> str:
    for ext in ("png", "svg", "jpg"):
        path = f"assets/sdg/sdg_{sdg_number:02d}.{ext}"
        if os.path.exists(path):
            return path
    return ""


def _optimize_raster_bytes(raw_bytes: bytes, ext: str, max_width_px: int = 2125) -> tuple[bytes, str]:
    """
    Оптимизирует растровое изображение под 300 DPI (до 2125 px по ширине):
    - JPEG сохраняет как JPEG (quality=88, subsampling=0), без раздувания в PNG;
    - PNG-графики/схемы (<= 512 цветов) сжимает в чёткий 256-цветный PNG;
    - PNG-фотографии/градиенты без прозрачности переводит в высококачественный JPEG.
    Возвращает (bytes, итоговое_расширение_без_точки).
    """
    ext_clean = ext.lower().lstrip(".")
    if ext_clean not in ("png", "jpg", "jpeg"):
        return raw_bytes, ext_clean

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            resized = False
            if w > max_width_px:
                new_h = max(1, round(h * (max_width_px / w)))
                img = img.resize((max_width_px, new_h), Image.Resampling.LANCZOS)
                resized = True

            has_real_alpha = False
            if img.mode in ("RGBA", "LA") or ("transparency" in img.info):
                rgba = img.convert("RGBA")
                alpha_min, _ = rgba.getchannel("A").getextrema()
                if alpha_min < 250:
                    has_real_alpha = True
                else:
                    bg = Image.new("RGB", rgba.size, (255, 255, 255))
                    bg.paste(rgba, mask=rgba.split()[3])
                    img = bg

            out = io.BytesIO()
            if ext_clean in ("jpg", "jpeg"):
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                img.save(out, format="JPEG", quality=88, subsampling=0, optimize=True, dpi=(300, 300))
                optimized = out.getvalue()
                if resized or len(optimized) < len(raw_bytes):
                    return optimized, "jpg"
                return raw_bytes, ext_clean

            # Для PNG проверяем, есть ли реальная прозрачность и сколько цветов
            if has_real_alpha:
                img.save(out, format="PNG", optimize=True, dpi=(300, 300))
                optimized = out.getvalue()
                if resized or len(optimized) < len(raw_bytes):
                    return optimized, "png"
                return raw_bytes, "png"

            rgb_img = img.convert("RGB") if img.mode != "RGB" else img
            is_diagram = rgb_img.getcolors(maxcolors=512) is not None

            if is_diagram:
                q_img = rgb_img.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
                q_img.save(out, format="PNG", optimize=True, dpi=(300, 300))
                optimized = out.getvalue()
                if resized or len(optimized) < len(raw_bytes):
                    return optimized, "png"
                return raw_bytes, "png"
            else:
                rgb_img.save(out, format="JPEG", quality=88, subsampling=0, optimize=True, dpi=(300, 300))
                optimized = out.getvalue()
                if resized or len(optimized) < len(raw_bytes):
                    return optimized, "jpg"
                return raw_bytes, "png"
    except Exception:
        return raw_bytes, ext_clean


def save_uploaded_asset(uploaded_file, target_dir: str = TEMP_ASSETS_DIR) -> str:
    os.makedirs(target_dir, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", uploaded_file.name)
    stem, ext = os.path.splitext(safe_name)
    raw_bytes = uploaded_file.getvalue()
    final_bytes, final_ext = _optimize_raster_bytes(raw_bytes, ext)
    final_name = f"{stem}.{final_ext}" if final_ext else safe_name
    path = os.path.join(target_dir, final_name)
    with open(path, "wb") as f:
        f.write(final_bytes)
    return path.replace("\\", "/")


def natural_sort_key(filename: str):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", str(filename))]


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
    for ch in ("\\", "#", "$", "*", "_", "`", "<", ">", "@", "[", "]", "~", "{", "}"):
        text = text.replace(ch, "\\" + ch)
    text = text.replace("//", r"\/\/")
    return convert_unicode_scripts_to_typst(text)


UNICODE_SUB_MAP = str.maketrans({
    "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    "₊": "+", "₋": "−", "₌": "=", "₍": "(", "₎": ")",
    "ₐ": "a", "ₑ": "e", "ₒ": "o", "ₓ": "x", "ₕ": "h",
    "ₖ": "k", "ₗ": "l", "ₘ": "m", "ₙ": "n", "ₚ": "p",
    "ₛ": "s", "ₜ": "t", "ᵢ": "i", "ⱼ": "j", "ᵣ": "r",
    "ᵤ": "u", "ᵥ": "v", "ᵦ": "β", "ᵧ": "γ", "ᵨ": "ρ",
    "ᵩ": "φ", "ᵪ": "χ",
})

UNICODE_SUP_MAP = str.maketrans({
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁺": "+", "⁻": "−", "⁼": "=", "⁽": "(", "⁾": ")",
    "ⁱ": "i", "ⁿ": "n", "ᵃ": "a", "ᵇ": "b", "ᶜ": "c",
    "ᵈ": "d", "ᵉ": "e", "ᶠ": "f", "ᵍ": "g", "ʰ": "h",
    "ʲ": "j", "ᵏ": "k", "ˡ": "l", "ᵐ": "m", "ᵒ": "o",
    "ᵖ": "p", "ʳ": "r", "ˢ": "s", "ᵗ": "t", "ᵘ": "u",
    "ᵛ": "v", "ʷ": "w", "ˣ": "x", "ʸ": "y", "ᶻ": "z",
})

_UNICODE_SUB_CHARS = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥᵦᵧᵨᵩᵪ"
_UNICODE_SUP_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"
_UNICODE_SUB_RE = re.compile(rf"[{_UNICODE_SUB_CHARS}]+(?:[.,][{_UNICODE_SUB_CHARS}]+)*")
_UNICODE_SUP_RE = re.compile(rf"[{_UNICODE_SUP_CHARS}]+(?:[.,][{_UNICODE_SUP_CHARS}]+)*")


def convert_unicode_scripts_to_typst(text: str) -> str:
    """Конвертирует все Unicode-индексы (одиночные и составные) в нативные #sub/#super Typst."""
    if not text:
        return text

    def _repl_sub(m):
        norm = m.group(0).translate(UNICODE_SUB_MAP).replace('"', '\\"')
        return f'#sub("{norm}");'

    def _repl_sup(m):
        norm = m.group(0).translate(UNICODE_SUP_MAP).replace('"', '\\"')
        return f'#super("{norm}");'

    text = _UNICODE_SUB_RE.sub(_repl_sub, text)
    text = _UNICODE_SUP_RE.sub(_repl_sup, text)
    return text
    

_AUTO_ITALIC_PROTECT_RE = re.compile(
    r'#emph\[[^\]]*\]'
    r'|#link\("[^"]*"\)\[[^\]]*\]'
    r'|#(?:mi|mitex)\("(?:\\.|[^"\\])*"\)'
    r'|#(?:sub|super)\("[^"]*"\);?'
    r'|#aq_mark\([^)]*\)'
    r'|https?://\S+'
)

_AUTO_ITALIC_LATIN_RE = re.compile(
    r'\b('
    r'in\s+situ|ex\s+situ|operando|in\s+vitro|in\s+vivo|in\s+vacuo|'
    r'ab\s+initio|de\s+novo|ad\s+hoc|a\s+priori|'
    r'vice\s+versa|per\s+se|inter\s+alia|sensu\s+lato|sensu\s+stricto|'
    r'et\s+al\.|cf\.|ibid\.'
    r')(?!\w)',
    re.IGNORECASE,
)

_AUTO_ITALIC_IUPAC_RE = re.compile(
    r'(?<![A-Za-z0-9\-])('
    r'cis|trans|tert|sec|ortho|meta|para|syn|anti|endo|exo|'
    r'fac|mer|meso|rac|erythro|threo|closo|nido|arachno|hypho|catena|'
    r"N,N'|N,N|N,O|O,O"
    r')(?=-[A-Za-z])'
)

_AUTO_ITALIC_SINGLE_PREFIX_RE = re.compile(
    r'(?<![A-Za-z0-9\-])([ompn])(?=-[a-z]{2,})'
)


def apply_auto_italics_typst(typst_text: str) -> str:
    """Автоматически выделяет курсивом однозначные латинизмы и IUPAC-префиксы."""
    if not typst_text:
        return typst_text
    stash: list[str] = []

    def _hide(m):
        idx = len(stash)
        stash.append(m.group(0))
        return f"\x00ITSTASH{idx}\x00"

    s = _AUTO_ITALIC_PROTECT_RE.sub(_hide, typst_text)
    s = _AUTO_ITALIC_LATIN_RE.sub(r"#emph[\1]", s)
    s = _AUTO_ITALIC_IUPAC_RE.sub(r"#emph[\1]", s)
    s = _AUTO_ITALIC_SINGLE_PREFIX_RE.sub(r"#emph[\1]", s)

    for idx, val in enumerate(stash):
        s = s.replace(f"\x00ITSTASH{idx}\x00", val)
    return s


def bind_units_nbsp(typst_text: str) -> str:
    unit_atom = rf"(?:mol|mmol|μmol|{UNITS_PATTERN})(?![A-Za-z])(?:#(?:super|sub)\(\"[^\"]*\"\);?)*"

    def _repl_unit(m):
        num = m.group(1)
        unit_chain = re.sub(r"\s+", "~", m.group(2).strip())
        if any(ch in unit_chain for ch in ("/", "-", "–", "—", "·")):
            return f"{num}~#box[{unit_chain}];"
        return f"{num}~{unit_chain}"

    txt = re.sub(
        rf"(\d)\s+({unit_atom}(?:(?:[/·\-–—]|\s+)(?:{unit_atom}|-?\d+))*)",
        _repl_unit,
        typst_text,
    )
    txt = re.sub(r"([±×=]|\\<|\\>)\s+(\d)", r"\1~\2", txt)
    return apply_auto_italics_typst(txt)



class _MTEFReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.length = len(data)
        self.steps = 0

    def eof(self) -> bool:
        return self.pos >= self.length

    def read_u8(self) -> int:
        if self.pos >= self.length:
            return 0
        val = self.data[self.pos]
        self.pos += 1
        return val

    def read_u16(self) -> int:
        if self.pos + 2 > self.length:
            self.pos = self.length
            return 0
        val = struct.unpack_from("<H", self.data, self.pos)[0]
        self.pos += 2
        return val

    def read_mtef_uint(self) -> int:
        b = self.read_u8()
        return b if b < 255 else self.read_u16()

    def read_cstr(self) -> str:
        start = self.pos
        while self.pos < self.length and self.data[self.pos] != 0:
            self.pos += 1
        s = self.data[start:self.pos].decode("latin1", errors="ignore")
        if self.pos < self.length:
            self.pos += 1
        return s

    def skip_nudge(self):
        dx = self.read_u8()
        dy = self.read_u8()
        if dx == 128 and dy == 128:
            self.pos = min(self.length, self.pos + 4)

    def skip_ruler(self):
        n_stops = self.read_u8()
        self.pos = min(self.length, self.pos + n_stops * 3)

    def parse_to_latex(self) -> str:
        if self.length < 6:
            return ""
        mtef_ver = self.read_u8()
        for _ in range(4):
            self.read_u8()
        if mtef_ver >= 5:
            self.read_cstr()
            self.read_u8()
        elif mtef_ver < 3:
            return ""
        return self._read_record_list(mtef_ver).strip()

    def _mtcode_to_latex(self, code: int) -> str:
        if code == 0:
            return ""
        if code in (0xEF01, 0xEF02, 0xEF03, 0xEF04, 0xEF05, 0x00A0):
            return " "
        if 0xE000 <= code <= 0xF8FF:
            return ""
        ch = chr(code)
        if ch in UNICODE_TO_LATEX:
            return UNICODE_TO_LATEX[ch]
        if ch in ("%", "$", "#", "&", "_"):
            return "\\" + ch
        return ch

    def _apply_embell(self, base: str, embells: list[int]) -> str:
        res = base
        for e in embells:
            if e == 2:
                res = f"\\dot{{{res}}}"
            elif e == 3:
                res = f"\\ddot{{{res}}}"
            elif e == 5:
                res = f"{res}'"
            elif e == 6:
                res = f"{res}''"
            elif e == 8:
                res = f"\\tilde{{{res}}}"
            elif e == 9:
                res = f"\\hat{{{res}}}"
            elif e == 11:
                res = f"\\vec{{{res}}}"
            elif e == 17:
                res = f"\\bar{{{res}}}"
        return res

    def _read_embell_list(self) -> list[int]:
        embells = []
        while not self.eof():
            self.steps += 1
            if self.steps > 20000:
                break
            tag = self.read_u8()
            rec_type = tag & 0x0F
            if rec_type == 0:
                break
            if rec_type == 6:
                opts = self.read_u8()
                if opts & 0x01:
                    self.skip_nudge()
                embells.append(self.read_u8())
            else:
                break
        return embells

    def _read_subobjects(self, mtef_ver: int) -> list[str]:
        slots = []
        while not self.eof():
            self.steps += 1
            if self.steps > 20000:
                break
            tag = self.read_u8()
            if (tag & 0x0F) == 0:
                break
            slots.append(self._parse_single_record(tag, mtef_ver))
        return slots

    def _read_record_list(self, mtef_ver: int) -> str:
        parts = []
        while not self.eof():
            self.steps += 1
            if self.steps > 20000:
                break
            tag = self.read_u8()
            if (tag & 0x0F) == 0:
                break
            parts.append(self._parse_single_record(tag, mtef_ver))
        return "".join(parts)

    def _parse_single_record(self, tag: int, mtef_ver: int) -> str:
        rec_type = tag & 0x0F
        if tag >= 16 and mtef_ver >= 5 and tag in (16, 17, 18, 19):
            rec_type = tag

        if rec_type == 1:
            opts = self.read_u8()
            if opts & 0x01:
                self.skip_nudge()
            if opts & 0x04:
                self.read_u16()
            if opts & 0x08:
                self.skip_ruler()
            if opts & 0x02:
                return ""
            return self._read_record_list(mtef_ver)

        if rec_type == 2:
            opts = self.read_u8()
            if opts & 0x01:
                self.skip_nudge()
            self.read_u8()
            ch_str = ""
            if mtef_ver >= 5:
                if not (opts & 0x04):
                    ch_str = self._mtcode_to_latex(self.read_u16())
                if opts & 0x08:
                    b_ch = self.read_u8()
                    if not ch_str and 32 <= b_ch <= 126:
                        ch_str = chr(b_ch)
                if opts & 0x10:
                    self.read_u16()
            else:
                ch_str = self._mtcode_to_latex(self.read_u16())
            if opts & 0x02:
                ch_str = self._apply_embell(ch_str, self._read_embell_list())
            return ch_str

        if rec_type == 3:
            opts = self.read_u8()
            if opts & 0x01:
                self.skip_nudge()
            selector = self.read_u8()
            var1 = self.read_u8()
            if var1 & 0x80:
                self.read_u8()
            variation = var1 & 0x7F
            self.read_u8()
            slots = self._read_subobjects(mtef_ver)
            s0 = slots[0].strip() if len(slots) > 0 else ""
            s1 = slots[1].strip() if len(slots) > 1 else ""
            s2 = slots[2].strip() if len(slots) > 2 else ""

            if selector == 0:
                return f"\\left\\langle {s0} \\right\\rangle "
            if selector == 1:
                return f"\\left({s0}\\right)"
            if selector == 2:
                return f"\\left\\{{{s0}\\right\\}}"
            if selector == 3:
                return f"\\left[{s0}\\right]"
            if selector == 4:
                return f"\\left|{s0}\\right|"
            if selector == 5:
                return f"\\left\\|{s0}\\right\\|"
            if selector == 10:
                return f"\\sqrt[{s1}]{{{s0}}}" if (variation == 1 and s1) else f"\\sqrt{{{s0}}}"
            if selector == 11:
                return f"\\frac{{{s0}}}{{{s1}}}"
            if selector == 12:
                return f"\\underline{{{s0}}}"
            if selector == 13:
                return f"\\overline{{{s0}}}"
            if selector == 14:
                return f"\\xrightarrow{{{s0}}}"
            if selector in (15, 16, 17):
                cmd = {15: r"\int", 16: r"\sum", 17: r"\prod"}[selector]
                sub_s = f"_{{{s1}}}" if s1 else ""
                sup_s = f"^{{{s2}}}" if s2 else ""
                return f"{cmd}{sub_s}{sup_s} {s0}"
            if selector == 21:
                return f"\\lim_{{{s1}}} {s0}" if s1 else f"\\lim {s0}"
            if selector == 27:
                return f"_{{{s0}}}"
            if selector == 28:
                return f"^{{{s1 or s0}}}"
            if selector == 29:
                return (f"_{{{s0}}}" if s0 else "") + (f"^{{{s1}}}" if s1 else "")
            if selector == 30:
                return f"\\underset{{{s1}}}{{{s0}}}"
            if selector == 31:
                return f"\\overset{{{s1}}}{{{s0}}}"
            return " ".join([x for x in slots if x])

        if rec_type == 4:
            opts = self.read_u8()
            if opts & 0x01:
                self.skip_nudge()
            self.read_u8()
            self.read_u8()
            if opts & 0x02:
                self.skip_ruler()
            lines = self._read_subobjects(mtef_ver)
            return r" \\ ".join([l for l in lines if l])

        if rec_type == 5:
            opts = self.read_u8()
            if opts & 0x01:
                self.skip_nudge()
            for _ in range(3):
                self.read_u8()
            rows = self.read_u8()
            cols = self.read_u8()
            self.pos = min(self.length, self.pos + ((rows + 1 + 3) // 4) + ((cols + 1 + 3) // 4))
            elems = self._read_subobjects(mtef_ver)
            return " ".join([e for e in elems if e])

        if rec_type == 7:
            self.skip_ruler()
            return ""
        if rec_type == 8:
            self.read_mtef_uint()
            self.read_u8()
            return ""
        if rec_type == 9:
            lsize = self.read_u8()
            if lsize == 101:
                self.read_u16()
            elif lsize == 100:
                self.read_u8()
                self.read_u16()
            else:
                self.read_u8()
            return ""
        if rec_type in (10, 11, 12, 13, 14):
            return ""
        if rec_type == 15:
            self.read_mtef_uint()
            return ""
        if rec_type == 16:
            opts = self.read_u8()
            for _ in range(4 if (opts & 0x01) else 3):
                self.read_u16()
            if opts & 0x04:
                self.read_cstr()
            return ""
        if rec_type == 17:
            self.read_mtef_uint()
            self.read_cstr()
            return ""
        if rec_type == 18:
            self.read_u8()
            for _ in range(2):
                nibbles_left = self.read_u8()
                while nibbles_left > 0 and not self.eof():
                    b = self.read_u8()
                    if (b >> 4) == 0x0F:
                        nibbles_left -= 1
                    if (b & 0x0F) == 0x0F and nibbles_left > 0:
                        nibbles_left -= 1
            st_cnt = self.read_u8()
            for _ in range(st_cnt):
                if self.read_mtef_uint() != 0:
                    self.read_u8()
            return ""
        if rec_type == 19:
            self.read_cstr()
            return ""
        return ""


def decode_mathtype_ole_to_latex(ole_bytes: bytes) -> str:
    if not HAS_OLEFILE or not ole_bytes:
        return ""
    try:
        with olefile.OleFileIO(io.BytesIO(ole_bytes)) as ole:
            if not ole.exists("Equation Native"):
                return ""
            stream = ole.openstream("Equation Native").read()
        if len(stream) < 30:
            return ""
        cb_hdr = struct.unpack_from("<H", stream, 0)[0]
        if cb_hdr < 12 or cb_hdr >= len(stream):
            return ""
        latex = _MTEFReader(stream[cb_hdr:]).parse_to_latex()
        latex = re.sub(r"\s+", " ", latex).strip()
        return latex if (latex and len(latex) <= 1500) else ""
    except Exception:
        return ""


@st.cache_resource
def _get_latex_ocr_model():
    if not HAS_RAPID_OCR:
        return None
    try:
        return LaTeXOCR()
    except Exception:
        return None


def convert_docx_via_libreoffice(file_bytes: bytes) -> bytes | None:
    if not SOFFICE_PATH:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, "input.docx")
            out_dir = os.path.join(tmpdir, "out")
            os.makedirs(out_dir, exist_ok=True)
            with open(in_path, "wb") as f:
                f.write(file_bytes)
            subprocess.run(
                [SOFFICE_PATH, "--headless", "--convert-to", "docx", "--outdir", out_dir, in_path],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
            )
            out_path = os.path.join(out_dir, "input.docx")
            if os.path.exists(out_path):
                with open(out_path, "rb") as f:
                    return f.read()
    except Exception:
        return None
    return None


def _trim_image_whitespace(png_bytes: bytes, pad: int = 6) -> bytes:
    """Обрезает лишние белые и прозрачные поля вокруг формул/схем."""
    try:
        from PIL import ImageChops
        with Image.open(io.BytesIO(png_bytes)) as im:
            rgba = im.convert("RGBA")
            # Накладываем на белый фон, чтобы одинаково обработать и прозрачность, и белые поля LibreOffice
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            diff = ImageChops.difference(bg, Image.new("RGB", bg.size, (255, 255, 255)))
            # Порог отсекает едва заметный шум сжатия/антиалиасинга у краёв листа
            mask = diff.convert("L").point(lambda x: 255 if x > 12 else 0)
            bbox = mask.getbbox()
            if not bbox:
                return png_bytes
            x0 = max(0, bbox[0] - pad)
            y0 = max(0, bbox[1] - pad)
            x1 = min(rgba.width, bbox[2] + pad)
            y1 = min(rgba.height, bbox[3] + pad)
            cropped = rgba.crop((x0, y0, x1, y1))
            out = io.BytesIO()
            cropped.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except Exception:
        return png_bytes


def _convert_formula_preview_to_png(img_bytes: bytes, ext: str) -> bytes | None:
    ext = ext.lower().lstrip(".")
    png_bytes = None

    if ext == "png":
        png_bytes = img_bytes
    else:
        try:
            with Image.open(io.BytesIO(img_bytes)) as im:
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, format="PNG")
                png_bytes = buf.getvalue()
        except Exception:
            png_bytes = None

    if png_bytes is None and SOFFICE_PATH and ext in ("wmf", "emf"):
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                in_path = os.path.join(tmpdir, f"eq.{ext}")
                with open(in_path, "wb") as f:
                    f.write(img_bytes)
                subprocess.run(
                    [SOFFICE_PATH, "--headless", "--convert-to", "png", "--outdir", tmpdir, in_path],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
                out_path = os.path.join(tmpdir, "eq.png")
                if os.path.exists(out_path):
                    with open(out_path, "rb") as f:
                        png_bytes = f.read()
        except Exception:
            return None

    return _trim_image_whitespace(png_bytes) if png_bytes else None


def ocr_formula_from_b64(img_b64: str) -> str:
    model = _get_latex_ocr_model()
    if not model or not img_b64:
        return ""
    try:
        png_bytes = base64.b64decode(img_b64)
        res, _ = model(png_bytes)
        return clean_mathtype_latex(res)
    except Exception:
        return ""


def clean_mathtype_latex(raw_str: str) -> str:
    if not raw_str:
        return ""
    s = str(raw_str).strip()
    m_disp = re.search(r"\\\[(.*?)\\\]", s, flags=re.DOTALL)
    if m_disp:
        s = m_disp.group(1)
    else:
        m_dd = re.search(r"\$\$(.*?)\$\$", s, flags=re.DOTALL)
        if m_dd:
            s = m_dd.group(1)
        else:
            s = re.sub(r"%\s*MathType!.*?(?=\n|$)", "", s)
            s = re.sub(r"(?m)^\s*%.*$", "", s).strip()
            if s.startswith("$") and s.endswith("$") and len(s) >= 2:
                s = s[1:-1]

    s = re.sub(
        r"\\mathbin\{\\lower[^}]*\\hbox\{\$\\buildrel\\textstyle\\rightarrow\\over\s*\{\\smash\{\\leftarrow\}\\vphantom\{_\{\\vbox[^}]*\{\\vss\}\}\}\}\$\}\}",
        r"\\rightleftharpoons",
        s,
        flags=re.DOTALL,
    )
    s = re.sub(
        r"\\mathop\s*(\\rightleftharpoons|\\rightarrow|\\leftarrow|\\leftrightarrow|\\to)\s*\\limits\s*\^(\{[^{}]*\}|\\\w+|\S)\s*_(\{[^{}]*\}|\\\w+|\S)",
        r"\\underset{\3}{\\overset{\2}{\1}}",
        s,
    )
    s = re.sub(
        r"\\mathop\s*(\\rightleftharpoons|\\rightarrow|\\leftarrow|\\leftrightarrow|\\to)\s*\\limits\s*_(\{[^{}]*\}|\\\w+|\S)\s*\^(\{[^{}]*\}|\\\w+|\S)",
        r"\\underset{\2}{\\overset{\3}{\1}}",
        s,
    )
    s = re.sub(
        r"\\mathop\s*(\\rightleftharpoons|\\rightarrow|\\leftarrow|\\leftrightarrow|\\to)\s*\\limits\s*\^(\{[^{}]*\}|\\\w+|\S)",
        r"\\overset{\2}{\1}",
        s,
    )
    s = re.sub(
        r"\\mathop\s*(\\rightleftharpoons|\\rightarrow|\\leftarrow|\\leftrightarrow|\\to)\s*\\limits\s*_(\{[^{}]*\}|\\\w+|\S)",
        r"\\underset{\2}{\1}",
        s,
    )
    s = re.sub(r"\\mathop\s*(\\rightleftharpoons|\\rightarrow|\\leftarrow|\\leftrightarrow|\\to)", r"\1", s)
    s = re.sub(r"\{\s*\\mathop\{\\rm\s+([^{}]+)\}\\nolimits\s*\}", r"\\mathrm{\1}", s)
    s = re.sub(r"\\mathop\{\\rm\s+([^{}]+)\}\\nolimits", r"\\mathrm{\1}", s)
    s = re.sub(r"\{\\rm\s+([^{}]+)\}", r"\\mathrm{\1}", s)
    s = re.sub(r"\{\\bf\s+([^{}]+)\}", r"\\mathbf{\1}", s)
    s = re.sub(r"\{\\it\s+([^{}]+)\}", r"\\mathit{\1}", s)
    s = s.replace(r"\[", "").replace(r"\]", "")
    s = re.sub(r"(\\(?:rangle|langle))(?=[A-Za-z])", r"\1 ", s)
    s = re.sub(r"\\kai\b", r"\\kappa", s)
    s = re.sub(r"\{\s*\^\{\\prime\}\s*\}", r"'", s)
    s = re.sub(r"(^|[\{\s])(?:\{\})?\^\{\\prime\}", r"\1'", s)
    s = re.sub(r"(^|[\{\s])(?:\{\})?\^", r"\1\\text{}^", s)
    return re.sub(r"\s+", " ", s).strip()


def _extract_mathtype_latex_from_object(obj_el, rels) -> tuple[bool, str, str]:
    ole_el = obj_el.find(".//{urn:schemas-microsoft-com:office:office}OLEObject")
    if ole_el is None:
        return False, "", ""
    prog_id = (ole_el.get("ProgID") or "").lower()
    if "equation" not in prog_id and "mathtype" not in prog_id:
        return False, "", ""

    img_b64 = ""
    img_el = obj_el.find(".//{urn:schemas-microsoft-com:vml}imagedata")
    if img_el is not None:
        img_rid = img_el.get(qn("r:id"))
        if img_rid and img_rid in rels:
            try:
                part = rels[img_rid].target_part
                ext = os.path.splitext(str(part.partname))[1]
                png_bytes = _convert_formula_preview_to_png(part.blob, ext)
                if png_bytes:
                    img_b64 = base64.b64encode(png_bytes).decode("ascii")
            except Exception:
                pass

    ltx = ""
    r_id = ole_el.get(qn("r:id"))
    if r_id and r_id in rels:
        try:
            ltx = decode_mathtype_ole_to_latex(rels[r_id].target_part.blob)
        except Exception:
            ltx = ""

    if not ltx and img_b64 and HAS_RAPID_OCR:
        ltx = ocr_formula_from_b64(img_b64)

    return True, ltx, img_b64


def _run_xml_to_typst(r_el) -> str:
    texts = [t.text for t in r_el.findall(qn("w:t")) if t.text]
    raw = "".join(texts).replace("\u200b", "")
    if not raw:
        return ""
    txt = escape_typst(raw)
    rPr = r_el.find(qn("w:rPr"))
    if rPr is not None:
        va = rPr.find(qn("w:vertAlign"))
        if va is not None:
            val = va.get(qn("w:val"))
            if val == "subscript":
                norm_raw = raw.translate(UNICODE_SUB_MAP).replace("-", "−").replace("\\", "\\\\").replace('"', '\\"')
                txt = f'#sub("{norm_raw}");'
            elif val == "superscript":
                norm_raw = raw.translate(UNICODE_SUP_MAP).replace("-", "−").replace("\\", "\\\\").replace('"', '\\"')
                txt = f'#super("{norm_raw}");'
        if rPr.find(qn("w:b")) is not None:
            b_val = rPr.find(qn("w:b")).get(qn("w:val"))
            if b_val not in ("0", "false"):
                txt = f"#strong[{txt}]"
        if rPr.find(qn("w:i")) is not None:
            i_val = rPr.find(qn("w:i")).get(qn("w:val"))
            if i_val not in ("0", "false"):
                txt = f"#emph[{txt}]"
    return txt


def extract_docx_footnotes(file_bytes: bytes) -> dict[str, str]:
    footnotes = {}
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
            if "word/footnotes.xml" not in zf.namelist():
                return {}
            root = parse_xml(zf.read("word/footnotes.xml"))
        for fn_el in root.findall(qn("w:footnote")):
            fn_id = fn_el.get(qn("w:id"))
            fn_type = fn_el.get(qn("w:type")) or ""
            if not fn_id or fn_id in ("-1", "0") or fn_type in ("separator", "continuationSeparator"):
                continue
            para_texts = []
            for p_el in fn_el.findall(qn("w:p")):
                runs = [_run_xml_to_typst(r_el) for r_el in p_el.findall(qn("w:r"))]
                p_txt = "".join(runs).strip()
                if p_txt:
                    para_texts.append(p_txt)
            if para_texts:
                footnotes[fn_id] = " \\\n".join(para_texts)
    except Exception:
        return {}
    return footnotes


def omml_to_latex(el) -> str:
    tag = el.tag.split("}")[-1]
    math_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    if tag == "t":
        return el.text or ""
    if tag == "f":
        num = el.find(f".//{math_ns}num")
        den = el.find(f".//{math_ns}den")
        n_str = "".join(omml_to_latex(c) for c in num) if num is not None else ""
        d_str = "".join(omml_to_latex(c) for c in den) if den is not None else ""
        return f"\\frac{{{n_str}}}{{{d_str}}}"
    if tag == "sSup":
        e = el.find(f"{math_ns}e")
        sup = el.find(f"{math_ns}sup")
        e_str = "".join(omml_to_latex(c) for c in e) if e is not None else ""
        s_str = "".join(omml_to_latex(c) for c in sup) if sup is not None else ""
        return f"{e_str}^{{{s_str}}}"
    if tag == "sSub":
        e = el.find(f"{math_ns}e")
        sub = el.find(f"{math_ns}sub")
        e_str = "".join(omml_to_latex(c) for c in e) if e is not None else ""
        s_str = "".join(omml_to_latex(c) for c in sub) if sub is not None else ""
        return f"{e_str}_{{{s_str}}}"
    if tag == "sSubSup":
        e = el.find(f"{math_ns}e")
        sub = el.find(f"{math_ns}sub")
        sup = el.find(f"{math_ns}sup")
        e_str = "".join(omml_to_latex(c) for c in e) if e is not None else ""
        sb_str = "".join(omml_to_latex(c) for c in sub) if sub is not None else ""
        sp_str = "".join(omml_to_latex(c) for c in sup) if sup is not None else ""
        return f"{e_str}_{{{sb_str}}}^{{{sp_str}}}"
    if tag == "rad":
        e = el.find(f"{math_ns}e")
        e_str = "".join(omml_to_latex(c) for c in e) if e is not None else ""
        return f"\\sqrt{{{e_str}}}"
    if tag == "d":
        inner = "".join(omml_to_latex(c) for c in el if c.tag.split("}")[-1] == "e")
        return f"\\left({inner}\\right)"
    return "".join(omml_to_latex(c) for c in el)


def convert_paragraph_to_typst_with_math(paragraph, footnotes_map: dict[str, str] | None = None) -> tuple[str, list[dict], list[dict]]:
    parts = []
    inline_maths = []
    para_footnotes = []
    rels = paragraph.part.rels
    math_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

    def _register_inline_math(ltx: str, img_b64: str = "") -> str:
        idx_m = len(inline_maths)
        inline_maths.append({"idx": idx_m, "latex": ltx, "failed": not bool(ltx.strip()), "img_b64": img_b64})
        return f"@@INLINEMATH_{idx_m}@@"

    for child in paragraph._p:
        tag = child.tag
        if tag == qn("w:r"):
            fn_ref = child.find(qn("w:footnoteReference"))
            if fn_ref is not None:
                fn_id = fn_ref.get(qn("w:id"))
                if footnotes_map and fn_id in footnotes_map:
                    fn_idx = len(para_footnotes)
                    para_footnotes.append({"idx": fn_idx, "id": fn_id, "typst_text": footnotes_map[fn_id]})
                    parts.append(f"@@FOOTNOTE_{fn_idx}@@")
                continue

            obj_els = child.findall(qn("w:object"))
            if obj_els:
                txt_part = _run_xml_to_typst(child)
                if txt_part:
                    parts.append(txt_part)
                for obj_el in obj_els:
                    is_math, ltx, img_b64 = _extract_mathtype_latex_from_object(obj_el, rels)
                    if is_math:
                        parts.append(_register_inline_math(ltx, img_b64))
            else:
                parts.append(_run_xml_to_typst(child))
        elif tag == qn("w:hyperlink"):
            r_id = child.get(qn("r:id"))
            url = rels[r_id].target_ref if (r_id and r_id in rels) else ""
            link_texts = [_run_xml_to_typst(r_el) for r_el in child.findall(qn("w:r"))]
            inner = "".join(link_texts).strip()
            if inner:
                parts.append(f'#link("{url}")[{inner}]' if url else inner)
        elif tag in (f"{math_ns}oMath", f"{math_ns}oMathPara"):
            ltx = omml_to_latex(child).strip()
            parts.append(_register_inline_math(ltx))

    result = "".join(parts).strip()
    result = result.replace("#emph[]", "").replace("#strong[]", "")
    return (result if result else escape_typst(paragraph.text.strip())), inline_maths, para_footnotes


def convert_paragraph_with_links_to_typst(paragraph) -> str:
    txt, inline_maths, _ = convert_paragraph_to_typst_with_math(paragraph)
    for im in inline_maths:
        ph = f"@@INLINEMATH_{im['idx']}@@"
        ltx = im["latex"].strip()
        if ltx:
            ltx_esc = ltx.replace("\\", "\\\\").replace('"', '\\"')
            txt = txt.replace(ph, f'#mi("{ltx_esc}");')
        else:
            txt = txt.replace(ph, "[MATH]")
    return txt


def _cell_to_typst(cell) -> str:
    paras = [convert_paragraph_with_links_to_typst(p) for p in cell.paragraphs]
    paras = [p for p in paras if p]
    return " \\\n".join(paras) if paras else escape_typst(cell.text.strip())


def parse_table_with_merges(table) -> dict:
    raw_rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
    typst_rows = [[_cell_to_typst(cell) for cell in row.cells] for row in table.rows]

    n_rows = len(table.rows)
    n_cols = max((len(r.cells) for r in table.rows), default=0)
    spans: dict[str, dict] = {}

    # Читаем реальные w:gridSpan и w:vMerge напрямую из XML каждой уникальной ячейки строки
    grid_info: dict[tuple[int, int], tuple[int, str | None]] = {}
    for r_idx, tr in enumerate(table._tbl.findall(qn("w:tr"))):
        col_ptr = 0
        for tc in tr.findall(qn("w:tc")):
            tcPr = tc.find(qn("w:tcPr"))
            gs = 1
            vm_state = None
            if tcPr is not None:
                gs_el = tcPr.find(qn("w:gridSpan"))
                if gs_el is not None:
                    try:
                        gs = max(1, int(gs_el.get(qn("w:val"), "1")))
                    except ValueError:
                        gs = 1
                vm_el = tcPr.find(qn("w:vMerge"))
                if vm_el is not None:
                    vm_state = vm_el.get(qn("w:val"), "continue")
            grid_info[(r_idx, col_ptr)] = (gs, vm_state)
            for offset in range(1, gs):
                spans[f"{r_idx}_{col_ptr + offset}"] = {"skip": True}
            col_ptr += gs

    for (r_idx, c_idx), (gs, vm_state) in grid_info.items():
        if vm_state == "continue":
            for offset in range(gs):
                spans[f"{r_idx}_{c_idx + offset}"] = {"skip": True}
            continue

        rs = 1
        if vm_state == "restart":
            while (r_idx + rs, c_idx) in grid_info and grid_info[(r_idx + rs, c_idx)][1] == "continue":
                rs += 1

        if gs > 1 or rs > 1:
            spans[f"{r_idx}_{c_idx}"] = {"colspan": gs, "rowspan": rs}

    return {
        "caption": "Table caption",
        "rows": typst_rows,
        "raw_rows": raw_rows,
        "spans": spans,
        "span": "2 колонки (вся ширина)" if n_cols >= 6 else "1 колонка",
        "position": "top",
        "footnote": "",
    }


def auto_detect_role(text: str, style_name: str) -> str:
    stripped = text.strip()
    st_low = style_name.lower()
    if re.match(r"^(?:[Ff]igure|[Ff]ig\.)\s+\d+(?:\s*[\.\:\-–—•●▪◦·∙]\s*|\s+)[A-ZА-ЯЁ\d]", stripped):
        return "Figure caption"
    if re.match(r"^(?:[Ss]cheme|[Сс]хема)\s+\d+(?:\s*[\.\:\-–—•●▪◦·∙]\s*|\s+)[A-ZА-ЯЁ\d]", stripped):
        return "Scheme caption"
    if re.match(r"^(?:[Tt]able|[Тт]аблица)\s+\d+(?:\s*[\.\:\-–—•●▪◦·∙]\s*|\s+)[A-ZА-ЯЁ\d]", stripped):
        return "Table caption"
    if "heading 1" in st_low or re.match(r"^\d+\.\s+[A-Z]", stripped):
        return "H1 (Section)"
    if "heading 2" in st_low or re.match(r"^\d+\.\d+\.\s+", stripped):
        return "H2 (Subsection)"
    if "heading 3" in st_low or re.match(r"^\d+\.\d+\.\d+\.\s+", stripped):
        return "H3 (Sub-subsection)"
    if re.match(r"^\[\d+\]", stripped):
        return "References"
    return "Body text"

def parse_docx(file_bytes: bytes) -> tuple[list[dict], list[dict]]:
    footnotes_map = extract_docx_footnotes(file_bytes)
    document = docx.Document(io.BytesIO(file_bytes))
    paragraphs = document.paragraphs
    blocks = []
    idx = 1
    eq_auto_num = 1
    media_auto_num = 1
    in_references = False
    math_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    pending_caption_images: dict[int, str] = {}

    for p_idx, p in enumerate(paragraphs):
        rels = p.part.rels
        omaths = p._p.findall(f".//{math_ns}oMath")
        obj_els = p._p.findall(f".//{qn('w:object')}")
        mt_results = [_extract_mathtype_latex_from_object(o, rels) for o in obj_els]
        mt_found = [ltx for is_m, ltx, _ in mt_results if is_m]
        mt_imgs = [img for is_m, _, img in mt_results if is_m and img]
        raw = p.text.strip()

        eq_num_match = EQ_NUM_ONLY_RE.match(raw) if raw else None
        is_display_eq = bool((omaths or mt_found) and (not raw or eq_num_match))

        if is_display_eq:
            eq_label = normalize_eq_label(eq_num_match.group(1)) if eq_num_match else str(eq_auto_num)
            decoded_parts = []
            if omaths:
                decoded_parts.extend([omml_to_latex(m).strip() for m in omaths if omml_to_latex(m).strip()])
            if mt_found:
                decoded_parts.extend([x.strip() for x in mt_found if x.strip()])
            latex_str = " ".join(decoded_parts).strip()
            blocks.append({
                "id": idx,
                "role": "Equation",
                "eq_mode": "latex",
                "raw_text": f"[Equation ({eq_label})]: {latex_str}" if latex_str else f"[Equation ({eq_label})]: [MathType — не распознано, заполните на вкладке 5]",
                "typst_text": latex_str,
                "latex": latex_str,
                "eq_label": eq_label,
                "eq_full_width": len(latex_str) > 65,
                "eq_num_in_img": False,
                "eq_img_path": "",
                "math_failed": not bool(latex_str),
                "img_b64": mt_imgs[0] if mt_imgs else "",
                "inline_maths": [],
                "footnotes": [],
            })
            eq_auto_num += 1
            idx += 1
            continue

        # 1. DrawCad / ChemDraw + номер (...) в той же строке -> Equation (image)
        if eq_num_match:
            has_img, saved_img_path = _extract_embedded_image_from_paragraph(p, f"eq_img_{eq_auto_num}")
            if has_img:
                eq_label = normalize_eq_label(eq_num_match.group(1))
                blocks.append({
                    "id": idx,
                    "role": "Equation",
                    "eq_mode": "image",
                    "raw_text": f"[Equation ({eq_label}) — Image/DrawCad]",
                    "typst_text": "",
                    "latex": "",
                    "eq_label": eq_label,
                    "eq_full_width": False,
                    "eq_num_in_img": False,
                    "eq_img_path": saved_img_path,
                    "math_failed": not bool(saved_img_path),
                    "img_b64": "",
                    "inline_maths": [],
                    "footnotes": [],
                })
                eq_auto_num += 1
                idx += 1
                continue

        # 2. Пустой абзац с картинкой -> проверяем следующий абзац (или через один пустой) на Figure/Scheme caption
        if not raw and not omaths and not mt_found:
            target_cap_idx = None
            for offset in (1, 2):
                cand_idx = p_idx + offset
                if cand_idx >= len(paragraphs):
                    break
                cand_raw = paragraphs[cand_idx].text.strip()
                if not cand_raw:
                    continue
                cand_role = auto_detect_role(
                    cand_raw,
                    paragraphs[cand_idx].style.name if paragraphs[cand_idx].style else "",
                )
                if cand_role in ("Figure caption", "Scheme caption"):
                    target_cap_idx = cand_idx
                break

            if target_cap_idx is not None:
                has_img, saved_img_path = _extract_embedded_image_from_paragraph(p, f"docx_media_{media_auto_num}")
                if has_img and saved_img_path:
                    pending_caption_images[target_cap_idx] = saved_img_path
                    media_auto_num += 1
            continue

        role = auto_detect_role(raw, p.style.name if p.style else "")
        if raw.lower() in ("references", "5. references"):
            in_references = True
            continue
        if in_references and role == "Body text":
            role = "References"

        typ_text, inline_maths, para_footnotes = convert_paragraph_to_typst_with_math(p, footnotes_map)

        # Распознавание однострочных текстовых уравнений с номером (5), (5a), (5.1), (5') в конце
        if role == "Body text" and "\n" not in raw and len(raw) <= 200:
            m_trail = EQ_TRAILING_NUM_RE.search(raw)
            if m_trail:
                before_num = raw[:m_trail.start()].rstrip()
                if before_num and not before_num.endswith(".") and EQ_MATH_MARKER_RE.search(raw):
                    eq_label = normalize_eq_label(m_trail.group(1))
                    clean_typ = EQ_TRAILING_NUM_RE.sub("", typ_text).strip()
                    blocks.append({
                        "id": idx,
                        "role": "Equation",
                        "eq_mode": "text",
                        "raw_text": raw,
                        "typst_text": clean_typ,
                        "latex": "",
                        "eq_label": eq_label,
                        "eq_full_width": len(before_num) > 65,
                        "eq_num_in_img": False,
                        "eq_img_path": "",
                        "math_failed": False,
                        "inline_maths": inline_maths,
                        "footnotes": para_footnotes,
                    })
                    eq_auto_num += 1
                    idx += 1
                    continue

        block_item = {
            "id": idx,
            "role": role,
            "raw_text": raw,
            "typst_text": typ_text,
            "inline_maths": inline_maths,
            "footnotes": para_footnotes,
        }
        if role in ("Figure caption", "Scheme caption"):
            if p_idx in pending_caption_images:
                block_item["extracted_img_path"] = pending_caption_images[p_idx]
            else:
                has_img, saved_img_path = _extract_embedded_image_from_paragraph(p, f"docx_media_{media_auto_num}")
                if has_img and saved_img_path:
                    block_item["extracted_img_path"] = saved_img_path
                    media_auto_num += 1

        if role == "Equation":
            block_item["eq_mode"] = "latex"
            block_item["latex"] = raw
            block_item["eq_label"] = str(eq_auto_num)
            block_item["eq_full_width"] = len(raw) > 65
            block_item["eq_num_in_img"] = False
            block_item["eq_img_path"] = ""
            block_item["math_failed"] = False
            eq_auto_num += 1
        blocks.append(block_item)
        idx += 1

    auto_tag_special_sections(blocks)
    tables = [parse_table_with_merges(t) for t in document.tables]
    return blocks, tables


def _index_token_to_letter(tok: str) -> str:
    tok = tok.strip()
    if tok.isdigit():
        num = int(tok)
        if 1 <= num <= 26:
            return chr(ord("a") + num - 1)
    if len(tok) == 1 and tok.isalpha():
        return tok.lower()
    return ""


def _parse_affil_tokens(index_str: str) -> tuple[list[str], bool]:
    is_corr = any(sym in index_str for sym in ("*", "∗", "†"))
    cleaned = re.sub(r"[*∗†\s]", "", index_str)
    letters = []
    for part in re.split(r"[,;]", cleaned):
        part = part.strip()
        if not part:
            continue
        m_range = re.match(r"^(\d+)[-–—](\d+)$", part)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            for n in range(a, b + 1):
                ltr = _index_token_to_letter(str(n))
                if ltr and ltr not in letters:
                    letters.append(ltr)
        elif re.match(r"^[a-zA-Z][-–—][a-zA-Z]$", part):
            a, b = ord(part[0].lower()), ord(part[-1].lower())
            for code in range(a, b + 1):
                ltr = chr(code)
                if ltr not in letters:
                    letters.append(ltr)
        else:
            ltr = _index_token_to_letter(part)
            if ltr and ltr not in letters:
                letters.append(ltr)
    return letters, is_corr


def _split_author_name(full_name: str) -> tuple[str, str, str]:
    clean = re.sub(r"\s+", " ", full_name).strip(" ,;.")
    if not clean:
        return "", "", ""
    parts = clean.split()
    if len(parts) == 1:
        return "", "", parts[0]
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return parts[0], " ".join(parts[1:-1]), parts[-1]


def parse_authors_blocks(selected_blocks: list[dict]) -> list[dict]:
    typ_joined = ", ".join(b.get("typst_text", "").strip() for b in selected_blocks if b.get("typst_text", "").strip())
    raw_joined = ", ".join(b.get("raw_text", "").strip() for b in selected_blocks if b.get("raw_text", "").strip())

    if '#super("' in typ_joined:
        norm = re.sub(r"#(?:strong|emph)\[([^\]]*)\]", r"\1", typ_joined)
        norm = norm.replace(r"\*", "*").replace(r"\,", ",")
        while True:
            merged = re.sub(r'#super\("([^"]*)"\);?\s*#super\("([^"]*)"\);?', r'#super("\1\2");', norm)
            if merged == norm:
                break
            norm = merged

        sup_store: list[str] = []

        def _hide_sup(m):
            sup_store.append(m.group(1))
            return f" @@SUP{len(sup_store) - 1}@@ "

        masked = re.sub(r'#super\("([^"]*)"\);?', _hide_sup, norm)
        masked = re.sub(r"\s+and\s+", ", ", masked)
        chunks = [c.strip() for c in re.split(r"[,;]\s*", masked) if c.strip()]

        authors = []
        for ch in chunks:
            sup_indices = re.findall(r"@@SUP(\d+)@@", ch)
            sup_text = ",".join(sup_store[int(i)] for i in sup_indices)
            name_part = re.sub(r"@@SUP\d+@@", "", ch).strip(" ,;*∗")
            extra_corr = any(sym in ch for sym in ("*", "∗"))
            if not name_part:
                continue
            affils, is_corr = _parse_affil_tokens(sup_text)
            fn, mi, ln = _split_author_name(name_part)
            authors.append({
                "first_name": fn,
                "middle_initial": mi,
                "last_name": ln,
                "affil_letters": affils,
                "orcid": "",
                "is_corr": is_corr or extra_corr,
                "email_1": "",
                "email_2": "",
                "credit_roles": [],
            })
        if authors:
            return authors

    text = re.sub(r"\s+and\s+", ", ", raw_joined)
    raw_chunks = [c.strip() for c in re.split(r",\s*(?=[A-ZА-ЯЁ])", text) if c.strip()]
    authors = []
    for ch in raw_chunks:
        m = re.match(
            r"^(?P<name>.+?)(?:\s+(?P<idx_sp>(?:[0-9]+|[a-z])(?:\s*,\s*(?:[0-9]+|[a-z]|\*|∗))*|\*|∗)|"
            r"(?P<idx_num>[0-9]+(?:\s*,\s*(?:[0-9]+|\*|∗))*)|"
            r"(?P<idx_let>[a-z](?:\s*,\s*(?:[a-z]|\*|∗))+)|"
            r"(?P<idx_star>[*∗]))\s*$",
            ch,
        )
        if m:
            name_part = m.group("name").strip(" ,;")
            idx_part = m.group("idx_sp") or m.group("idx_num") or m.group("idx_let") or m.group("idx_star") or ""
        else:
            name_part = ch.strip(" ,;")
            idx_part = ""

        affils, is_corr = _parse_affil_tokens(idx_part)
        fn, mi, ln = _split_author_name(name_part)
        if not (fn or ln):
            continue
        authors.append({
            "first_name": fn,
            "middle_initial": mi,
            "last_name": ln,
            "affil_letters": affils,
            "orcid": "",
            "is_corr": is_corr,
            "email_1": "",
            "email_2": "",
            "credit_roles": [],
        })
    return authors


def parse_affiliations_blocks(selected_blocks: list[dict]) -> pd.DataFrame:
    rows = []
    auto_idx = 1

    for b in selected_blocks:
        raw_lines = [ln.strip() for ln in b.get("raw_text", "").splitlines() if ln.strip()]
        typ_text = b.get("typst_text", "").strip()

        if len(raw_lines) == 1 and typ_text:
            m_sup = re.match(r'^#super\("([^"]+)"\);?\s*(.*)$', typ_text)
            if m_sup:
                raw_marker = m_sup.group(1).strip(" .)")
                letter = _index_token_to_letter(raw_marker) or _index_token_to_letter(str(auto_idx))
                raw_line = raw_lines[0]
                if raw_line.startswith(raw_marker):
                    clean_text = raw_line[len(raw_marker):].lstrip(" .):,")
                else:
                    clean_text = raw_line
                rows.append({"letter": letter, "text": clean_text.strip(), "colab_url": ""})
                auto_idx += 1
                continue

        for line in raw_lines:
            m = re.match(r"^(?:(\d{1,2})\s*[.):,]?\s*([A-ZА-ЯЁ].*)|([a-z])\s*[.):,]?\s+([A-ZА-ЯЁ].*)|([a-z])([A-ZА-ЯЁ].*))$", line)
            if m:
                if m.group(1):
                    letter = _index_token_to_letter(m.group(1))
                    text_part = m.group(2).strip()
                elif m.group(3):
                    letter = m.group(3).lower()
                    text_part = m.group(4).strip()
                else:
                    letter = m.group(5).lower()
                    text_part = m.group(6).strip()
            else:
                letter = _index_token_to_letter(str(auto_idx))
                text_part = line
            rows.append({"letter": letter or "a", "text": text_part, "colab_url": ""})
            auto_idx += 1

    if not rows:
        return pd.DataFrame(columns=["letter", "text", "colab_url"])
    return pd.DataFrame(rows)

def _strip_caption_prefix_typst(typst_text: str, prefix_re: re.Pattern) -> str:
    txt = typst_text.strip()
    txt = re.sub(r"^#(?:strong|emph)\[(.*?)\]", r"\1", txt)
    m = prefix_re.match(txt)
    if m:
        txt = txt[m.end():].strip()
    return txt

def _ensure_trailing_dot(text: str) -> str:
    s = str(text or "").rstrip()
    if not s:
        return s
    # Проверяем последний видимый символ (без учёта закрывающих ] от Typst-разметки вроде #emph[...])
    visible = s.rstrip("]")
    if visible and visible[-1] in ".!?…:":
        return s
    return s + "."


def _render_caption_typst(
    item: dict,
    primary: str,
    valid_figs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    valid_ref_count: int,
    valid_secs: set[str],
    valid_schs: set[int],
) -> str:
    raw_cap = item.get("caption", "")
    stored_raw = item.get("_caption_raw_ref")
    stored_typ = item.get("caption_typst", "")

    if stored_typ and stored_raw == raw_cap:
        base_typ = stored_typ
    else:
        base_typ = escape_typst(raw_cap)

    linked = process_text_crossrefs(
        base_typ, primary, valid_figs, valid_tbls, valid_eqs, valid_ref_count, valid_secs, valid_schs
    )
    if item.get("inline_maths"):
        linked = _inject_inline_maths(linked, item["inline_maths"])
    opens = len(re.findall(r"(?<!\\)\[", linked))
    closes = len(re.findall(r"(?<!\\)\]", linked))
    if opens > closes:
        linked += "]" * (opens - closes)
    return _ensure_trailing_dot(linked)


def _apply_caption_blocks_to_media(target_role: str, selected_blocks: list[dict]) -> str:
    is_two_col = st.session_state.theme.get("layout_mode", "2 колонки") == "2 колонки"
    default_w = 8.5 if is_two_col else 14.0
    updated = 0

    if target_role == "Figure caption":
        prefix_re = re.compile(r"^(?:Figure|Fig\.?)\s*(\d+)\s*[\.\:\-–—•●▪◦·∙]?\s*", re.IGNORECASE)
        target_list = st.session_state.figures
        label_ru = "рисунков"
    elif target_role == "Scheme caption":
        prefix_re = re.compile(r"^(?:Scheme|Схема)\s*(\d+)\s*[\.\:\-–—•●▪◦·∙]?\s*", re.IGNORECASE)
        target_list = st.session_state.schemes
        label_ru = "схем"
    elif target_role == "Table caption":
        prefix_re = re.compile(r"^(?:Table|Таблица)\s*(\d+)\s*[\.\:\-–—•●▪◦·∙]?\s*", re.IGNORECASE)
        target_list = st.session_state.tables
        label_ru = "таблиц"
    else:
        return ""

    next_fallback_idx = 0
    for b in selected_blocks:
        raw = b.get("raw_text", "").strip()
        if not raw:
            continue
        m = prefix_re.match(raw)
        if m:
            slot_idx = max(0, int(m.group(1)) - 1)
            cap_text = raw[m.end():].strip()
        else:
            slot_idx = next_fallback_idx
            cap_text = raw
        next_fallback_idx = slot_idx + 1

        typ_src = b.get("typst_text", "").strip()
        cap_typst = _strip_caption_prefix_typst(typ_src, prefix_re) if typ_src else escape_typst(cap_text)
        inl_maths = copy.deepcopy(b.get("inline_maths", []))
        ext_img = b.get("extracted_img_path", "")

        if target_role in ("Figure caption", "Scheme caption"):
            while len(target_list) <= slot_idx:
                target_list.append({
                    "path": "",
                    "width_cm": default_w,
                    "position": "top",
                    "caption": "",
                    "auto_extracted": False,
                })
            target_list[slot_idx]["caption"] = cap_text
            target_list[slot_idx]["_caption_raw_ref"] = cap_text
            target_list[slot_idx]["caption_typst"] = cap_typst
            target_list[slot_idx]["inline_maths"] = inl_maths
            if ext_img and os.path.exists(ext_img) and not target_list[slot_idx].get("path"):
                target_list[slot_idx]["path"] = ext_img
                target_list[slot_idx]["auto_extracted"] = True
            updated += 1
        elif target_role == "Table caption":
            if slot_idx < len(target_list):
                target_list[slot_idx]["caption"] = cap_text
                target_list[slot_idx]["_caption_raw_ref"] = cap_text
                target_list[slot_idx]["caption_typst"] = cap_typst
                target_list[slot_idx]["inline_maths"] = inl_maths
                updated += 1

    if updated > 0:
        _bump_ui_generations(media=True)
        return f"Передано подписей для {label_ru}: {updated}. Проверьте вкладку 5."
    if target_role == "Table caption":
        return "В документе не найдено подходящих таблиц для назначения подписи."
    return ""


def sync_detected_captions_from_blocks(blocks: list[dict]) -> int:
    total = 0
    for role in ("Figure caption", "Scheme caption", "Table caption"):
        matched = [b for b in blocks if b.get("role") == role]
        if matched:
            msg = _apply_caption_blocks_to_media(role, matched)
            if msg:
                total += len(matched)
    return total

SPECIAL_SECTION_PATTERNS = [
    ("Abstract", r"abstract"),
    ("Keywords", r"key\s*words?"),
    ("Funding", r"funding(?:\s+information|\s+statement)?"),
    ("Supplementary materials", r"supplementary\s+materials?"),
    ("Data availability statement", r"data\s+availability(?:\s+statement)?"),
    ("Acknowledgments", r"acknowledg(?:e)?ments?"),
    ("Conflict of interest", r"conflicts?\s+of\s+interest"),
    ("Additional information", r"additional\s+information"),
]


def auto_tag_special_sections(blocks: list[dict]) -> None:
    """
    Автоматически размечает Abstract, Keywords, Funding и дисклеймеры:
    - Отдельный заголовок (ABSTRACT, Keywords и т.п.) -> Ignore, следующий абзац(ы) -> роль раздела.
    - Заголовок с разделителем в той же строке (Abstract. / Abstract: / Abstract - / Abstract –) ->
      вырезает заголовок с разделителем и сразу назначает роль раздела.
    """
    pending_role: str | None = None

    for b in blocks:
        raw = b.get("raw_text", "").strip()
        if not raw:
            continue

        matched_standalone = None
        matched_inline = None
        inline_pat = ""

        for role_name, pat in SPECIAL_SECTION_PATTERNS:
            if re.fullmatch(rf"(?:{pat})\s*[:.\-–—]?", raw, flags=re.IGNORECASE):
                matched_standalone = role_name
                break
            if re.match(rf"^(?:{pat})\s*[:.\-–—]\s+\S", raw, flags=re.IGNORECASE):
                matched_inline = role_name
                inline_pat = pat
                break

        if matched_standalone:
            b["role"] = "Ignore"
            pending_role = matched_standalone
            continue

        if matched_inline:
            b["raw_text"] = re.sub(
                rf"^(?:{inline_pat})\s*[:.\-–—]\s+",
                "",
                raw,
                count=1,
                flags=re.IGNORECASE,
            ).strip()
            typ = b.get("typst_text", "").strip()
            if typ:
                b["typst_text"] = re.sub(
                    rf"^(?:#(?:strong|emph)\[)?(?:{inline_pat})(?:\])?\s*(?:#(?:strong|emph)\[)?[:.\-–—](?:\])?\s+",
                    "",
                    typ,
                    count=1,
                    flags=re.IGNORECASE,
                ).strip()
            b["role"] = matched_inline
            pending_role = None
            continue

        if b.get("role") in (
            "H1 (Section)",
            "H2 (Subsection)",
            "H3 (Sub-subsection)",
            "References",
            "Figure caption",
            "Scheme caption",
            "Table caption",
            "Equation",
        ):
            pending_role = None
            continue

        if pending_role and b.get("role") == "Body text":
            b["role"] = pending_role
            if pending_role == "Keywords":
                pending_role = None


def sync_auto_detected_roles_to_session(blocks: list[dict]) -> int:
    """Переносит автоматически распознанные разделы на вкладки 4 и 6 сразу после парсинга."""
    synced = 0
    for role_name, _ in SPECIAL_SECTION_PATTERNS:
        matched = [b for b in blocks if b.get("role") == role_name]
        if matched:
            msg = apply_role_to_session(role_name, matched)
            if msg:
                synced += 1
    return synced

def auto_process_cta_references(blocks: list[dict]):
    """Автоматически конвертирует новые блоки References в формат CTA по DOI."""
    has_unprocessed = any(
        b.get("role") == "References" and not b.get("cta_ref_info")
        for b in blocks
    )
    if not has_unprocessed:
        return
    p_bar = st.progress(0.0, text="Обработка References по DOI (CTA)...")
    try:
        cta_doi.process_reference_blocks(
            blocks,
            force=False,
            progress_callback=lambda frac, msg: p_bar.progress(min(1.0, max(0.0, frac)), text=msg),
        )
    finally:
        p_bar.empty()

def _clear_author_widget_keys():
    st.session_state.authors_gen = st.session_state.get("authors_gen", 0) + 1
    prefixes = ("a_fn_", "a_mi_", "a_ln_", "a_orc_", "a_aff_", "a_cred_", "a_corr_", "a_em1_", "a_em2_")
    for k in list(st.session_state.keys()):
        if k.startswith(prefixes):
            del st.session_state[k]

def _bump_ui_generations(
    meta: bool = False,
    fm: bool = False,
    disc: bool = False,
    media: bool = False,
):
    """Сбрасывает кэш виджетов вкладок 3–6 при программном обновлении данных."""
    if meta:
        st.session_state.meta_gen = st.session_state.get("meta_gen", 0) + 1
        for k in list(st.session_state.keys()):
            if k.startswith("ed_affils"):
                del st.session_state[k]
    if fm:
        st.session_state.fm_gen = st.session_state.get("fm_gen", 0) + 1
    if disc:
        st.session_state.disc_gen = st.session_state.get("disc_gen", 0) + 1
    if media:
        st.session_state.media_gen = st.session_state.get("media_gen", 0) + 1
        media_prefixes = (
            "fc_", "fw_", "fp_", "fl_",
            "sc_", "sw_", "sp_", "sl_",
            "tc_", "tf_", "ts_", "tp_", "tfs_", "tz_", "tl_",
        )
        for k in list(st.session_state.keys()):
            if k.startswith(media_prefixes):
                del st.session_state[k]


def _render_rich_field_typst(container: dict, key: str, apply_nbsp: bool = False) -> str:
    raw_val = str(container.get(key, ""))
    ref_val = container.get(f"_{key}_raw_ref")
    typ_val = container.get(f"{key}_typst", "")

    if typ_val and ref_val == raw_val:
        res = typ_val
    else:
        res = escape_typst(raw_val)

    if apply_nbsp:
        res = bind_units_nbsp(res)

    inl = container.get(f"{key}_inline_maths", [])
    if inl:
        res = _inject_inline_maths(res, inl)
    return res

def apply_role_to_session(target_role: str, selected_blocks: list[dict]) -> str:
    if not selected_blocks:
        return ""
    raw_lines = [b["raw_text"].strip() for b in selected_blocks if b.get("raw_text", "").strip()]
    typ_lines = [b.get("typst_text", "").strip() or escape_typst(b["raw_text"].strip()) for b in selected_blocks if b.get("raw_text", "").strip()]
    joined_space = " ".join(raw_lines).strip()
    joined_nl = "\n".join(raw_lines).strip()
    joined_typ_space = " ".join(typ_lines).strip()
    joined_typ_nl = " \\\n".join(typ_lines).strip()

    merged_inline_maths = []
    for b in selected_blocks:
        for im in b.get("inline_maths", []):
            merged_inline_maths.append(copy.deepcopy(im))

    if target_role == "Title":
        st.session_state.meta["title"] = joined_space
        st.session_state.meta["_title_raw_ref"] = joined_space
        st.session_state.meta["title_typst"] = joined_typ_space
        st.session_state.meta["title_inline_maths"] = merged_inline_maths
        _bump_ui_generations(meta=True)
        return "Заголовок статьи обновлён на вкладке 3."

    if target_role == "Authors":
        st.session_state.raw_authors_preview = joined_nl
        parsed = parse_authors_blocks(selected_blocks)
        if parsed:
            _clear_author_widget_keys()
            st.session_state.authors = parsed
            return f"Распознано авторов: {len(parsed)}. Проверьте и уточните на вкладке 3."
        return "Фрагмент сохранён в предпросмотр авторов на вкладке 3 (автораспознавание не нашло записей)."

    if target_role == "Affiliations":
        st.session_state.raw_affils_preview = joined_nl
        df = parse_affiliations_blocks(selected_blocks)
        if not df.empty:
            st.session_state.affiliations_df = df
            _bump_ui_generations(meta=True)
            return f"Распознано аффилиаций: {len(df)}. Проверьте и уточните на вкладке 3."
        return "Фрагмент сохранён в предпросмотр аффилиаций на вкладке 3."

    if target_role == "Abstract":
        cleaned = re.sub(r"^abstract\s*[:.\-–—]?\s*", "", joined_nl, flags=re.IGNORECASE).strip()
        cleaned_typ = re.sub(r"^(?:#(?:strong|emph)\[)?abstract(?:\])?\s*[:.\-–—]?\s*", "", joined_typ_nl, flags=re.IGNORECASE).strip()
        st.session_state.front_matter["abstract"] = cleaned
        st.session_state.front_matter["_abstract_raw_ref"] = cleaned
        st.session_state.front_matter["abstract_typst"] = cleaned_typ
        st.session_state.front_matter["abstract_inline_maths"] = merged_inline_maths
        _bump_ui_generations(fm=True)
        return "Abstract перенесён на вкладку 4."

    if target_role == "Keywords":
        cleaned = re.sub(r"^key\s*words?\s*[:.\-–—]?\s*", "", joined_space, flags=re.IGNORECASE).strip()
        parts = [p.strip(" .;") for p in re.split(r"[;,]", cleaned) if p.strip(" .;")]
        final_raw = "; ".join(parts) if parts else cleaned

        cleaned_typ = re.sub(r"^(?:#(?:strong|emph)\[)?key\s*words?(?:\])?\s*[:.\-–—]?\s*", "", joined_typ_space, flags=re.IGNORECASE).strip()
        typ_parts = [p.strip(" .;") for p in re.split(r"[;,]", cleaned_typ) if p.strip(" .;")]
        final_typ = "; ".join(typ_parts) if typ_parts else cleaned_typ

        st.session_state.front_matter["keywords"] = final_raw
        st.session_state.front_matter["_keywords_raw_ref"] = final_raw
        st.session_state.front_matter["keywords_typst"] = final_typ
        st.session_state.front_matter["keywords_inline_maths"] = merged_inline_maths
        _bump_ui_generations(fm=True)
        return "Keywords перенесены на вкладку 4."

    if target_role == "Funding":
        cleaned = re.sub(r"^funding(?:\s+information|\s+statement)?\s*[:.\-–—]?\s*", "", joined_nl, flags=re.IGNORECASE).strip()
        cleaned_typ = re.sub(
            r"^(?:#(?:strong|emph)\[)?funding(?:\s+information|\s+statement)?(?:\])?\s*[:.\-–—]?\s*",
            "",
            joined_typ_nl,
            flags=re.IGNORECASE,
        ).strip()
        st.session_state.front_matter["funding"] = cleaned
        st.session_state.front_matter["_funding_raw_ref"] = cleaned
        st.session_state.front_matter["funding_typst"] = cleaned_typ
        st.session_state.front_matter["funding_inline_maths"] = merged_inline_maths
        _bump_ui_generations(fm=True)
        return "Funding перенесён на вкладку 4."

    if target_role == "Key findings":
        items_raw = []
        items_typ = []
        for b in selected_blocks:
            r_ln = b.get("raw_text", "").strip()
            t_ln = b.get("typst_text", "").strip() or escape_typst(r_ln)
            if not r_ln or re.fullmatch(r"(?:key\s*findings?|highlights?)\s*[:.\-–—]?", r_ln, flags=re.IGNORECASE):
                continue
            r_subs = r_ln.splitlines()
            t_subs = t_ln.split(" \\\n") if " \\\n" in t_ln else t_ln.splitlines()
            if len(t_subs) != len(r_subs):
                t_subs = [escape_typst(s) for s in r_subs]

            for r_sub, t_sub in zip(r_subs, t_subs):
                r_clean = re.sub(r"^(?:key\s*findings?|highlights?)\s*[:.\-–—]\s*", "", r_sub.strip(), flags=re.IGNORECASE)
                r_clean = re.sub(r"^(?:[•●▪◦\-–—*]|\d+[.)])\s*", "", r_clean).strip()
                t_clean = re.sub(r"^(?:#(?:strong|emph)\[)?(?:key\s*findings?|highlights?)(?:\])?\s*[:.\-–—]\s*", "", t_sub.strip(), flags=re.IGNORECASE)
                t_clean = re.sub(r"^(?:[•●▪◦\-–—]|\\\*|\d+[.)])\s*", "", t_clean).strip()
                if r_clean:
                    items_raw.append(r_clean)
                    items_typ.append(t_clean)

        kfs_raw = (items_raw[:5] + ["", "", "", "", ""])[:5]
        kfs_typ = (items_typ[:5] + ["", "", "", "", ""])[:5]
        st.session_state.front_matter["key_findings"] = kfs_raw
        st.session_state.front_matter["_key_findings_raw_ref"] = list(kfs_raw)
        st.session_state.front_matter["key_findings_typst"] = kfs_typ
        st.session_state.front_matter["key_findings_inline_maths"] = merged_inline_maths
        _bump_ui_generations(fm=True)
        return f"Key findings ({len(items_raw[:5])} п.) перенесены на вкладку 4."

    if target_role in ("Figure caption", "Scheme caption", "Table caption"):
        return _apply_caption_blocks_to_media(target_role, selected_blocks)

    disclaimer_map = {
        "Supplementary materials": ("supplementary", r"^supplementary\s+materials?\s*[:.\-–—]?\s*"),
        "Data availability statement": ("data_availability", r"^data\s+availability(?:\s+statement)?\s*[:.\-–—]?\s*"),
        "Acknowledgments": ("acknowledgments", r"^acknowledg(?:e)?ments?\s*[:.\-–—]?\s*"),
        "Conflict of interest": ("conflict_of_interest", r"^conflicts?\s+of\s+interest\s*[:.\-–—]?\s*"),
        "Additional information": ("additional_info", r"^additional\s+information\s*[:.\-–—]?\s*"),
    }
    if target_role in disclaimer_map:
        d_key, prefix_re = disclaimer_map[target_role]
        cleaned = re.sub(prefix_re, "", joined_nl, flags=re.IGNORECASE).strip()
        cleaned_typ = re.sub(
            r"^(?:#(?:strong|emph)\[)?" + prefix_re.lstrip("^"),
            "",
            joined_typ_nl,
            flags=re.IGNORECASE,
        ).strip()
        st.session_state.disclaimers[d_key] = cleaned
        st.session_state.disclaimers[f"_{d_key}_raw_ref"] = cleaned
        st.session_state.disclaimers[f"{d_key}_typst"] = cleaned_typ
        _bump_ui_generations(disc=True)
        return f"Раздел «{target_role}» перенесён на вкладку 6."

    return ""


def collect_valid_sections(blocks: list[dict]) -> set[str]:
    valid_secs = set()
    h1_num, h2_num, h3_num = 0, 0, 0
    for b in blocks:
        role = b.get("role")
        if role == "H1 (Section)":
            h1_num += 1
            h2_num, h3_num = 0, 0
            valid_secs.add(f"{h1_num}")
        elif role == "H2 (Subsection)":
            if h1_num == 0:
                h1_num = 1
            h2_num += 1
            h3_num = 0
            valid_secs.add(f"{h1_num}.{h2_num}")
        elif role == "H3 (Sub-subsection)":
            if h1_num == 0:
                h1_num = 1
            if h2_num == 0:
                h2_num = 1
            h3_num += 1
            valid_secs.add(f"{h1_num}.{h2_num}.{h3_num}")
    return valid_secs


def has_scheme_mentions(blocks: list[dict], schemes: list[dict]) -> bool:
    if schemes:
        return True
    for b in blocks:
        if b.get("role") == "Scheme caption":
            return True
        if b.get("role") in ("Body text", "H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            if SCHEME_MENTION_RE.search(b.get("raw_text", "")):
                return True
    return False


def expand_letter_range(spec: str) -> list[str]:
    letters = []
    for part in re.split(r"[,&]", spec):
        part = part.strip()
        m = re.match(r"^([a-z])\s*[-–—]\s*([a-z])$", part)
        if m:
            for code in range(ord(m.group(1)), ord(m.group(2)) + 1):
                letters.append(chr(code))
        elif re.match(r"^[a-z]$", part):
            letters.append(part)
    return letters


def expand_num_list(spec: str) -> list[int]:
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


def compress_citations(nums: list[int]) -> list[tuple[int, int]]:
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


def format_citation_typst(nums: list[int], primary_color: str, valid_ref_count: int) -> str:
    groups = compress_citations(nums)
    parts = []
    for a, b in groups:
        def mk_link(n: int) -> str:
            if 1 <= n <= valid_ref_count:
                return f'#link(<ref-{n}>)[#text(fill: rgb("{primary_color}"), weight: "bold")[{n}]]'
            return f'#text(fill: rgb("{primary_color}"), weight: "bold")[{n}]'

        if b - a >= 2:
            parts.append(f'{mk_link(a)}#text(fill: rgb("{primary_color}"), weight: "bold")[–]{mk_link(b)}')
        elif b == a + 1:
            parts.append(f'{mk_link(a)}#text(fill: rgb("{primary_color}"), weight: "bold")[,]{mk_link(b)}')
        else:
            parts.append(mk_link(a))
    inner = f'#text(fill: rgb("{primary_color}"), weight: "bold")[,]'.join(parts)
    return f'#text(fill: rgb("{primary_color}"), weight: "bold")[\\[]{inner}#text(fill: rgb("{primary_color}"), weight: "bold")[\\]]'


def extract_panels_from_caption(caption: str) -> set[str]:
    panels: set[str] = set()
    for m in re.finditer(
        r"\(([a-z](?:\s*(?:[-–—,&]|\band\b)\s*[a-z])*)\)",
        str(caption or ""),
    ):
        spec = re.sub(r"\band\b", ",", m.group(1))
        panels.update(expand_letter_range(spec))
    return panels


def style_bold_primary(text: str, primary_color: str, label: str = "") -> str:
    styled = f'#text(fill: rgb("{primary_color}"), weight: "bold")[{text}]'
    return f'#link(<{label}>)[{styled}]' if label else styled


def process_text_crossrefs(
    typst_text: str,
    primary_color: str,
    valid_figs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    valid_ref_count: int,
    valid_secs: set[str] | None = None,
    valid_schs: set[int] | None = None,
) -> str:
    valid_secs = valid_secs or set()
    valid_schs = valid_schs or set()
    cleaned_in = typst_text.replace("\u200b", "")
    cleaned_in = cleaned_in.replace(r"#super[\*]", '#super("*");')
    cleaned_in = re.sub(r"_([^_\[\]#]+)_#(sub|super)", r"#emph[\1]#\2", cleaned_in)
    cleaned_in = re.sub(r"_([^_\[\]#]+)#(sub|super)\[([^\]]+)\]_", r"#emph[\1#\2[\3]]", cleaned_in)
    cleaned_in = re.sub(r"\*([^\*\n]+?)\s+\*", r"*\1* ", cleaned_in)
    cleaned_in = cleaned_in.replace("]#strong[", "").replace("]#emph[", "")
    txt = bind_units_nbsp(cleaned_in)

    def repl_sfig_pair(m):
        n1, l1, conj, n2, l2 = m.group(2), m.group(3) or "", m.group(4), m.group(5), m.group(6) or ""
        left = style_bold_primary(f"Figures~S{n1}{l1.replace(' ', '')}", primary_color)
        right = style_bold_primary(f"S{n2}{l2.replace(' ', '')}", primary_color)
        return f"{left}{conj}{right}"

    txt = re.sub(
        r"\b(Figures?|Figs?\.)\s+S(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?(\s+and\s+)S(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?\b",
        repl_sfig_pair,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sfig(m):
        n = m.group(2)
        l = (m.group(3) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        return style_bold_primary(f"Figure~S{n}{l}", primary_color)

    txt = re.sub(
        r"\b(Figures?|Figs?\.)\s+S(\d+)(?:\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)\)?)?\b",
        repl_sfig,
        txt,
        flags=re.IGNORECASE,
    )

    txt = re.sub(
        r"\b(Tables?)\s+S(\d+)\b",
        lambda m: style_bold_primary(f"Table~S{m.group(2)}", primary_color),
        txt,
        flags=re.IGNORECASE,
    )

    def repl_fig_pair(m):
        n1, l1, conj, n2, l2 = int(m.group(2)), (m.group(3) or "").replace(" ", ""), m.group(4), int(m.group(5)), (m.group(6) or "").replace(" ", "")
        lbl1 = f"fig-{n1}" if n1 in valid_figs else ""
        lbl2 = f"fig-{n2}" if n2 in valid_figs else ""
        left = style_bold_primary(f"Figures~{n1}{l1}", primary_color, lbl1)
        right = style_bold_primary(f"{n2}{l2}", primary_color, lbl2)
        return f"{left}{conj}{right}"

    txt = re.sub(
        r"\b(Figures?|Figs?\.)\s+(\d+)\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)?\)?(\s+and\s+)(\d+)\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)?\)?\b",
        repl_fig_pair,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_fig_single(m):
        n = int(m.group(2))
        l = (m.group(3) or m.group(4) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        lbl = f"fig-{n}" if n in valid_figs else ""
        return style_bold_primary(f"Figure~{n}{l}", primary_color, lbl)

    txt = re.sub(
        r"\b(Figures?|Figs?\.)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?\b",
        repl_fig_single,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_tbl_range(m):
        n1, n2 = int(m.group(2)), int(m.group(3))
        p1 = style_bold_primary(f"Tables~{n1}", primary_color, f"tbl-{n1}" if n1 in valid_tbls else "")
        dash = style_bold_primary("–", primary_color)
        p2 = style_bold_primary(str(n2), primary_color, f"tbl-{n2}" if n2 in valid_tbls else "")
        return f"{p1}{dash}{p2}"

    txt = re.sub(
        r"\b(Tables?)\s+(\d+)\s*[-–—]\s*(\d+)\b",
        repl_tbl_range,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_tbl_list(m):
        tokens = re.split(r"(\s*,\s*and\s+|\s*,\s*|\s+and\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if tok.isdigit():
                n = int(tok)
                lbl = f"tbl-{n}" if n in valid_tbls else ""
                if first:
                    out_parts.append(style_bold_primary(f"Tables~{n}", primary_color, lbl))
                    first = False
                else:
                    out_parts.append(style_bold_primary(str(n), primary_color, lbl))
            else:
                out_parts.append(style_bold_primary(tok, primary_color) if tok.strip() == "," else tok)
        return "".join(out_parts)

    txt = re.sub(
        r"\b(Tables?)\s+(\d+(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)\d+)+)\b",
        repl_tbl_list,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_tbl(m):
        n = int(m.group(2))
        lbl = f"tbl-{n}" if n in valid_tbls else ""
        return style_bold_primary(f"Table~{n}", primary_color, lbl)

    txt = re.sub(r"\b(Tables?)\s+(\d+)\b", repl_tbl, txt, flags=re.IGNORECASE)

    def _sch_word(raw_w: str, plural: bool) -> str:
        is_ru = raw_w.lower().startswith("схем")
        if is_ru:
            return "Схемы" if plural else "Схема"
        return "Schemes" if plural else "Scheme"

    txt = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+S(\d+)(?:\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)\)?)?\b",
        lambda m: style_bold_primary(
            f"{_sch_word(m.group(1), False)}~S{m.group(2)}"
            + (m.group(3) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–"),
            primary_color,
        ),
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sch_range(m):
        w, n1, n2 = m.group(1), int(m.group(2)), int(m.group(3))
        p1 = style_bold_primary(f"{_sch_word(w, True)}~{n1}", primary_color, f"sch-{n1}" if n1 in valid_schs else "")
        dash = style_bold_primary("–", primary_color)
        p2 = style_bold_primary(str(n2), primary_color, f"sch-{n2}" if n2 in valid_schs else "")
        return f"{p1}{dash}{p2}"

    txt = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+(\d+)\s*[-–—]\s*(\d+)\b",
        repl_sch_range,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sch_list(m):
        w = m.group(1)
        tokens = re.split(r"(\s*,\s*(?:and|и)\s+|\s*,\s*|\s+(?:and|и)\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if tok.isdigit():
                n = int(tok)
                lbl = f"sch-{n}" if n in valid_schs else ""
                if first:
                    out_parts.append(style_bold_primary(f"{_sch_word(w, True)}~{n}", primary_color, lbl))
                    first = False
                else:
                    out_parts.append(style_bold_primary(str(n), primary_color, lbl))
            else:
                out_parts.append(tok)
        return "".join(out_parts)

    txt = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+(\d+(?:(?:\s*,\s*(?:and|и)\s+|\s*,\s*|\s+(?:and|и)\s+)\d+)+)\b",
        repl_sch_list,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sch_single(m):
        w, n = m.group(1), int(m.group(2))
        l = (m.group(3) or m.group(4) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        lbl = f"sch-{n}" if n in valid_schs else ""
        return style_bold_primary(f"{_sch_word(w, False)}~{n}{l}", primary_color, lbl)

    txt = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?\b",
        repl_sch_single,
        txt,
        flags=re.IGNORECASE,
    )

    def _eq_lbl(raw_n: str) -> str:
        norm = normalize_eq_label(raw_n)
        return eq_label_to_typst_id(norm) if norm in valid_eqs else ""

    def repl_eq_range(m):
        n1, n2 = normalize_eq_label(m.group(2)), normalize_eq_label(m.group(3))
        p1 = style_bold_primary(f"Equations~({n1})", primary_color, _eq_lbl(n1))
        dash = style_bold_primary("–", primary_color)
        p2 = style_bold_primary(f"({n2})", primary_color, _eq_lbl(n2))
        return f"{p1}{dash}{p2}"

    txt = re.sub(
        rf"\b(Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)\s*[-–—]\s*\(({EQ_NUM_TOKEN_PAT})\)",
        repl_eq_range,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_eq_pair(m):
        n1, n2 = normalize_eq_label(m.group(2)), normalize_eq_label(m.group(3))
        p1 = style_bold_primary(f"Equations~({n1})", primary_color, _eq_lbl(n1))
        comma = style_bold_primary(",", primary_color)
        p2 = style_bold_primary(f"({n2})", primary_color, _eq_lbl(n2))
        return f"{p1}{comma}{p2}"

    txt = re.sub(
        rf"\b(Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)\s*,\s*\(({EQ_NUM_TOKEN_PAT})\)",
        repl_eq_pair,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_eq_single(m):
        n = normalize_eq_label(m.group(2))
        return style_bold_primary(f"Equation~({n})", primary_color, _eq_lbl(n))

    txt = re.sub(
        rf"\b(Equation|Eq\.)\s*\(({EQ_NUM_TOKEN_PAT})\)",
        repl_eq_single,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sec_range(m):
        s1, s2 = m.group(2), m.group(3)
        p1 = style_bold_primary(f"Sections~{s1}", primary_color, f"sec-{s1}" if s1 in valid_secs else "")
        dash = style_bold_primary("–", primary_color)
        p2 = style_bold_primary(s2, primary_color, f"sec-{s2}" if s2 in valid_secs else "")
        return f"{p1}{dash}{p2}"

    txt = re.sub(
        r"\b(Sections?)\s+(\d+(?:\.\d+)*)\s*[-–—]\s*(\d+(?:\.\d+)*)\b",
        repl_sec_range,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sec_list(m):
        tokens = re.split(r"(\s*,\s*and\s+|\s*,\s*|\s+and\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if re.fullmatch(r"\d+(?:\.\d+)*", tok):
                lbl = f"sec-{tok}" if tok in valid_secs else ""
                if first:
                    out_parts.append(style_bold_primary(f"Sections~{tok}", primary_color, lbl))
                    first = False
                else:
                    out_parts.append(style_bold_primary(tok, primary_color, lbl))
            else:
                out_parts.append(tok)
        return "".join(out_parts)

    txt = re.sub(
        r"\b(Sections?)\s+(\d+(?:\.\d+)*(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)\d+(?:\.\d+)*)+)\b",
        repl_sec_list,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_sec_single(m):
        sec_n = m.group(2)
        lbl = f"sec-{sec_n}" if sec_n in valid_secs else ""
        return style_bold_primary(f"Section~{sec_n}", primary_color, lbl)

    txt = re.sub(
        r"\b(Section)\s+(\d+(?:\.\d+)*)\b",
        repl_sec_single,
        txt,
        flags=re.IGNORECASE,
    )

    def repl_cit(m):
        leading_ws, inner = m.group(1), m.group(2)
        if len(inner) > 400:
            return m.group(0)
        cleaned = inner
        for _ in range(3):
            cleaned = re.sub(r'#link\("[^"]*"\)\[([^\[\]]*)\]', r"\1", cleaned)
            cleaned = re.sub(r"#(?:strong|emph)\[([^\[\]]*)\]", r"\1", cleaned)
        cleaned = cleaned.strip()
        if not re.fullmatch(r"\d+(?:\s*[-–—,]\s*\d+)*", cleaned):
            return m.group(0)
        nums = expand_num_list(cleaned)
        if not nums:
            return m.group(0)
        prefix = "~" if leading_ws else ""
        return prefix + format_citation_typst(nums, primary_color, valid_ref_count)

    txt = re.sub(r"([ \t]*)\\\[((?:(?!\\\[|\\\]).)+)\\\]", repl_cit, txt)
    return txt

def _parse_caption_panels_cta(caption_text: str) -> dict[str, str]:
    panels: dict[str, str] = {"_all": caption_text}
    matches = list(re.finditer(r"(?:(?<=^)|(?<=[\s:;.,–—]))\(([a-z])\)(?=\s)", caption_text))
    if not matches:
        return panels
    panels["_pre"] = caption_text[: matches[0].start()]
    for i, m in enumerate(matches):
        letter = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(caption_text)
        panels[letter] = caption_text[start:end]
    return panels


def compute_cta_reference_renumber_plan(
    blocks: list[dict],
    figures: list[dict],
    tables: list[dict],
    schemes: list[dict] | None = None,
) -> dict:
    """
    Строит карту перенумерации old_num -> new_num по порядку первого упоминания
    (с учётом панелей Figure/Scheme и содержимого Table в точке первого упоминания).
    Непроцитированные ссылки сохраняют свои текущие номера.
    """
    schemes = schemes or []
    ref_blocks = [b for b in blocks if b.get("role") == "References"]
    ref_count = len(ref_blocks)

    fig_panels = {i + 1: _parse_caption_panels_cta(f.get("caption", "")) for i, f in enumerate(figures)}
    sch_panels = {i + 1: _parse_caption_panels_cta(s.get("caption", "")) for i, s in enumerate(schemes)}

    seen_order: list[int] = []
    seen_set: set[int] = set()
    scanned_panels: set[tuple[str, int, str]] = set()
    scanned_tables: set[int] = set()

    def register_text(text_str: str):
        for m in re.finditer(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", str(text_str or "")):
            for n in expand_num_list(m.group(1)):
                if 1 <= n <= ref_count and n not in seen_set:
                    seen_set.add(n)
                    seen_order.append(n)

    def scan_media_caption(kind: str, num: int, panel_letters: list[str]):
        p_map = fig_panels if kind == "fig" else sch_panels
        if num not in p_map:
            return
        pdict = p_map[num]
        if not panel_letters:
            if (kind, num, "_all") not in scanned_panels:
                scanned_panels.add((kind, num, "_all"))
                register_text(pdict["_all"])
        else:
            if "_pre" in pdict and (kind, num, "_pre") not in scanned_panels:
                scanned_panels.add((kind, num, "_pre"))
                register_text(pdict["_pre"])
            for ltr in panel_letters:
                if ltr in pdict and (kind, num, ltr) not in scanned_panels:
                    scanned_panels.add((kind, num, ltr))
                    register_text(pdict[ltr])

    def scan_table(tn: int):
        if tn in scanned_tables or not (1 <= tn <= len(tables)):
            return
        scanned_tables.add(tn)
        tbl = tables[tn - 1]
        register_text(tbl.get("caption", ""))
        for row in (tbl.get("raw_rows") or tbl.get("rows") or []):
            for cell in row:
                register_text(str(cell))
        register_text(tbl.get("footnote", ""))

    fig_pat = re.compile(
        r"\b(?:Figures?|Figs?\.)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?",
        re.IGNORECASE,
    )
    sch_pat = re.compile(
        r"\b(?:Schemes?|Схем[аы]?)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?",
        re.IGNORECASE,
    )
    tbl_pat = re.compile(
        r"\bTables?\s+(\d+(?:\s*(?:[-–—,]|\band\b)\s*\d+)*)\b",
        re.IGNORECASE,
    )

    for b in blocks:
        if b.get("role") not in ("Body text", "H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            continue
        raw = b.get("raw_text", "")
        events: list[tuple[int, str, object]] = []

        for m in re.finditer(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", raw):
            events.append((m.start(), "cit", m.group(1)))

        for m in fig_pat.finditer(raw):
            fn = int(m.group(1))
            panel_spec = m.group(2) or m.group(3) or ""
            events.append((m.start(), "fig", (fn, expand_letter_range(panel_spec))))

        for m in sch_pat.finditer(raw):
            sn = int(m.group(1))
            panel_spec = m.group(2) or m.group(3) or ""
            events.append((m.start(), "sch", (sn, expand_letter_range(panel_spec))))

        for m in tbl_pat.finditer(raw):
            spec = re.sub(r"\band\b", ",", m.group(1), flags=re.IGNORECASE)
            events.append((m.start(), "tbl", expand_num_list(spec)))

        events.sort(key=lambda x: x[0])
        for _, etype, payload in events:
            if etype == "cit":
                for n in expand_num_list(str(payload)):
                    if 1 <= n <= ref_count and n not in seen_set:
                        seen_set.add(n)
                        seen_order.append(n)
            elif etype in ("fig", "sch"):
                num, panels = payload
                scan_media_caption(etype, num, panels)
            elif etype == "tbl":
                for tn in payload:
                    scan_table(tn)

        for fn_obj in b.get("footnotes", []):
            register_text(fn_obj.get("typst_text", "").replace(r"\[", "[").replace(r"\]", "]"))

    # Добираем не упомянутые в тексте рисунки, схемы и таблицы
    for fn in sorted(fig_panels.keys()):
        scan_media_caption("fig", fn, [])
    for sn in sorted(sch_panels.keys()):
        scan_media_caption("sch", sn, [])
    for tn in range(1, len(tables) + 1):
        scan_table(tn)

    uncited = [i for i in range(1, ref_count + 1) if i not in seen_set]
    uncited_set = set(uncited)
    free_slots = [i for i in range(1, ref_count + 1) if i not in uncited_set]

    old_to_new: dict[int, int] = {}
    for u in uncited:
        old_to_new[u] = u
    for old_n, new_slot in zip(seen_order, free_slots):
        old_to_new[old_n] = new_slot

    moved_count = sum(1 for k, v in old_to_new.items() if k != v)
    return {
        "ref_count": ref_count,
        "seen_order": seen_order,
        "uncited": uncited,
        "old_to_new": old_to_new,
        "moved_count": moved_count,
    }


def _format_compressed_bracket_nums(nums: list[int]) -> str:
    groups = compress_citations(nums)
    parts = []
    for a, b in groups:
        if b - a >= 2:
            parts.append(f"{a}–{b}")
        elif b == a + 1:
            parts.append(f"{a}, {b}")
        else:
            parts.append(str(a))
    return ", ".join(parts)


def _rewrite_citations_in_text(text: str, old_to_new: dict[int, int], is_typst: bool = False) -> str:
    if not text or not old_to_new:
        return text

    def _map_nums(inner_nums_str: str) -> str | None:
        old_nums = expand_num_list(inner_nums_str)
        if not old_nums:
            return None
        mapped = [old_to_new.get(n, n) for n in old_nums]
        return _format_compressed_bracket_nums(mapped)

    if not is_typst:
        def _repl_raw(m):
            res = _map_nums(m.group(1))
            return f"[{res}]" if res else m.group(0)

        return re.sub(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", _repl_raw, text)

    def _repl_typ(m):
        inner = m.group(1)
        if len(inner) > 400:
            return m.group(0)
        cleaned = inner
        for _ in range(3):
            cleaned = re.sub(r'#link\("[^"]*"\)\[([^\[\]]*)\]', r"\1", cleaned)
            cleaned = re.sub(r"#(?:strong|emph)\[([^\[\]]*)\]", r"\1", cleaned)
        cleaned = cleaned.strip()
        if not re.fullmatch(r"\d+(?:\s*[-–—,]\s*\d+)*", cleaned):
            return m.group(0)
        res = _map_nums(cleaned)
        return rf"\[{res}\]" if res else m.group(0)

    return re.sub(r"\\\[((?:(?!\\\[|\\\]).)+)\\\]", _repl_typ, text)


def apply_cta_reference_renumbering(
    blocks: list[dict],
    figures: list[dict],
    tables: list[dict],
    schemes: list[dict] | None = None,
) -> dict:
    """
    Перезаписывает цитирования в parsed_blocks, рисунках, схемах и таблицах,
    перестраивает блоки References и помечает непроцитированные флагом ref_uncited.
    """
    schemes = schemes or []
    plan = compute_cta_reference_renumber_plan(blocks, figures, tables, schemes)
    old_to_new = plan["old_to_new"]
    uncited_set = set(plan["uncited"])

    # 1. Перезапись цитирований в основном тексте, заголовках и сносках
    for b in blocks:
        if b.get("role") in ("Body text", "H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            b["raw_text"] = _rewrite_citations_in_text(b.get("raw_text", ""), old_to_new, is_typst=False)
            b["typst_text"] = _rewrite_citations_in_text(b.get("typst_text", ""), old_to_new, is_typst=True)
            for fn_obj in b.get("footnotes", []):
                fn_obj["typst_text"] = _rewrite_citations_in_text(fn_obj.get("typst_text", ""), old_to_new, is_typst=True)

    # 2. Перезапись цитирований в подписях рисунков и схем
    for media_list in (figures, schemes):
        for item in media_list:
            if item.get("caption"):
                new_cap = _rewrite_citations_in_text(item["caption"], old_to_new, is_typst=False)
                item["caption"] = new_cap
                if "_caption_raw_ref" in item:
                    item["_caption_raw_ref"] = new_cap
            if item.get("caption_typst"):
                item["caption_typst"] = _rewrite_citations_in_text(item["caption_typst"], old_to_new, is_typst=True)

    # 3. Перезапись цитирований в таблицах (подпись, ячейки, сноска)
    for tbl in tables:
        if tbl.get("caption"):
            new_cap = _rewrite_citations_in_text(tbl["caption"], old_to_new, is_typst=False)
            tbl["caption"] = new_cap
            if "_caption_raw_ref" in tbl:
                tbl["_caption_raw_ref"] = new_cap
        if tbl.get("caption_typst"):
            tbl["caption_typst"] = _rewrite_citations_in_text(tbl["caption_typst"], old_to_new, is_typst=True)
        if tbl.get("footnote"):
            new_fn = _rewrite_citations_in_text(tbl["footnote"], old_to_new, is_typst=False)
            tbl["footnote"] = new_fn
            if "_footnote_raw_ref" in tbl:
                tbl["_footnote_raw_ref"] = new_fn
        if tbl.get("footnote_typst"):
            tbl["footnote_typst"] = _rewrite_citations_in_text(tbl["footnote_typst"], old_to_new, is_typst=True)
        if tbl.get("raw_rows"):
            tbl["raw_rows"] = [
                [_rewrite_citations_in_text(str(c), old_to_new, is_typst=False) for c in row]
                for row in tbl["raw_rows"]
            ]
        if tbl.get("rows"):
            tbl["rows"] = [
                [_rewrite_citations_in_text(str(c), old_to_new, is_typst=True) for c in row]
                for row in tbl["rows"]
            ]

    # 4. Перестановка блоков References на новые места + пометка непроцитированных
    ref_indices = [i for i, b in enumerate(blocks) if b.get("role") == "References"]
    if ref_indices:
        old_ref_blocks = [blocks[i] for i in ref_indices]
        new_ref_blocks: list[dict | None] = [None] * len(old_ref_blocks)

        for old_i, blk in enumerate(old_ref_blocks, start=1):
            new_i = old_to_new.get(old_i, old_i)
            blk_copy = copy.deepcopy(blk)
            blk_copy["raw_text"] = re.sub(r"^\[\d+\]\s*", f"[{new_i}] ", blk_copy.get("raw_text", "").strip())
            blk_copy["typst_text"] = re.sub(r"^\\\[\d+\\\]\s*", rf"\[{new_i}\] ", blk_copy.get("typst_text", "").strip())
            blk_copy["ref_uncited"] = new_i in uncited_set
            new_ref_blocks[new_i - 1] = blk_copy

        for pos, new_blk in zip(ref_indices, new_ref_blocks):
            if new_blk is not None:
                new_blk["id"] = blocks[pos]["id"]
                blocks[pos] = new_blk

    return plan


def run_document_diagnostics(
    blocks: list[dict],
    figures: list[dict],
    tables: list[dict],
    schemes: list[dict] | None = None,
) -> list[tuple[str, str]]:
    schemes = schemes or []
    issues = []
    ref_count = len([b for b in blocks if b["role"] == "References"])
    eq_blocks = [x for x in blocks if x["role"] == "Equation"]
    eq_labels_list = [normalize_eq_label(b.get("eq_label", i + 1)) for i, b in enumerate(eq_blocks)]
    eq_labels_avail = set(eq_labels_list)
    valid_secs = collect_valid_sections(blocks)

    for i, b in enumerate(eq_blocks):
        mode = b.get("eq_mode", "latex")
        lbl = normalize_eq_label(b.get("eq_label", i + 1))
        if mode == "image":
            p = b.get("eq_img_path", "")
            if not p or not os.path.exists(p):
                issues.append(("error", f"Уравнение ({lbl}) [абзац #{b['id']}]: изображение (DrawCad/ChemDraw) не загружено — добавьте на вкладке 5."))
        elif mode == "text":
            if not str(b.get("typst_text", "")).strip():
                issues.append(("error", f"Уравнение ({lbl}) [абзац #{b['id']}]: пустой текст уравнения — проверьте на вкладке 5."))
        else:
            if not str(b.get("latex", "")).strip():
                issues.append(("error", f"Уравнение ({lbl}) [абзац #{b['id']}] пустое или не распознано — заполните LaTeX на вкладке 5."))

    # Проверка парности (5a -> 5b, 5.1 -> 5.2, 5' -> 5'') и последовательности базовых номеров уравнений
    base_eq_nums = set()
    for lbl in eq_labels_list:
        m_base = re.match(r"^(\d+)", lbl)
        if m_base:
            base_eq_nums.add(int(m_base.group(1)))
        m_alpha = re.match(r"^(\d+)a$", lbl)
        if m_alpha and f"{m_alpha.group(1)}b" not in eq_labels_avail:
            issues.append(("warning", f"Уравнение ({lbl}): указан буквенный субиндекс 'a', но отсутствует ({m_alpha.group(1)}b)."))
        m_dot = re.match(r"^(\d+)\.1$", lbl)
        if m_dot and f"{m_dot.group(1)}.2" not in eq_labels_avail:
            issues.append(("warning", f"Уравнение ({lbl}): указан субиндекс '.1', но отсутствует ({m_dot.group(1)}.2)."))
        m_prime = re.match(r"^(\d+)'$", lbl)
        if m_prime and f"{m_prime.group(1)}''" not in eq_labels_avail:
            issues.append(("warning", f"Уравнение ({lbl}): указан штрих ('), но отсутствует ({m_prime.group(1)}'')."))

    if base_eq_nums:
        missing_eq_nums = [n for n in range(1, max(base_eq_nums) + 1) if n not in base_eq_nums]
        if missing_eq_nums:
            issues.append(("warning", f"Пропущены базовые номера уравнений в последовательности: {missing_eq_nums}."))

    for b in blocks:
        if b["role"] == "Body text":
            empty_inline = [im["idx"] + 1 for im in b.get("inline_maths", []) if not str(im.get("latex", "")).strip()]
            if empty_inline:
                issues.append(("warning", f"Абзац #{b['id']}: не распознаны строчные формулы (№ {empty_inline}) — заполните их на вкладке 5."))

    for i, f in enumerate(figures):
        if not f.get("path") or not os.path.exists(f.get("path", "")):
            issues.append(("error", f"Figure {i + 1}: файл изображения не загружен (загрузите на вкладке 5)."))
    for i, s in enumerate(schemes):
        if not s.get("path") or not os.path.exists(s.get("path", "")):
            issues.append(("error", f"Scheme {i + 1}: файл схемы не загружен (загрузите на вкладке 5)."))

    fig_captions = {i + 1: f.get("caption", "") for i, f in enumerate(figures)}
    sch_captions = {i + 1: s.get("caption", "") for i, s in enumerate(schemes)}
    tbl_captions = {i + 1: t.get("caption", "") for i, t in enumerate(tables)}
    fig_panels_avail = {n: extract_panels_from_caption(cap) for n, cap in fig_captions.items()}
    sch_panels_avail = {n: extract_panels_from_caption(cap) for n, cap in sch_captions.items()}

    cited_figs, cited_schs, cited_tbls, cited_eqs, cited_secs = set(), set(), set(), set(), set()
    cited_sfigs, cited_sschs, cited_stbls = set(), set(), set()
    seen_refs_order, seen_refs_set = [], set()
    checked_fig_caps, checked_sch_caps, checked_tbl_caps = set(), set(), set()

    def register_refs(text_str: str):
        for m in re.finditer(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", str(text_str or "")):
            for n in expand_num_list(m.group(1)):
                if n not in seen_refs_set:
                    seen_refs_set.add(n)
                    seen_refs_order.append(n)

    def register_table_refs(tn: int):
        if tn in checked_tbl_caps or not (1 <= tn <= len(tables)):
            return
        checked_tbl_caps.add(tn)
        tbl = tables[tn - 1]
        register_refs(tbl.get("caption", ""))
        for row in (tbl.get("raw_rows") or tbl.get("rows") or []):
            for cell in row:
                register_refs(str(cell))
        register_refs(tbl.get("footnote", ""))

    for b in blocks:
        if b["role"] not in ("Body text", "H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            continue
        raw = b["raw_text"]
        register_refs(raw)

        for m in re.finditer(r"\b(?:Figures?|Figs?\.)\s+S(\d+)", raw, re.IGNORECASE):
            cited_sfigs.add(int(m.group(1)))
        for m in re.finditer(r"\b(?:Schemes?|Схем[аы]?)\s+S(\d+)", raw, re.IGNORECASE):
            cited_sschs.add(int(m.group(1)))
        for m in re.finditer(r"\bTables?\s+S(\d+)", raw, re.IGNORECASE):
            cited_stbls.add(int(m.group(1)))

        for m in re.finditer(r"\b(?:Figures?|Figs?\.)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?", raw, re.IGNORECASE):
            fn = int(m.group(1))
            cited_figs.add(fn)
            panel_spec = m.group(2) or m.group(3) or ""
            if panel_spec and fn in fig_panels_avail:
                for p in expand_letter_range(panel_spec):
                    if p not in fig_panels_avail[fn]:
                        issues.append(("warning", f"Figure {fn}: в тексте есть ссылка на панель ({p}), но в подписи она не найдена."))
            if fn not in checked_fig_caps and fn in fig_captions:
                checked_fig_caps.add(fn)
                register_refs(fig_captions[fn])

        for m in re.finditer(
            r"\bTables?\s+(\d+(?:\s*(?:[-–—,]|\band\b)\s*\d+)*)\b",
            raw,
            re.IGNORECASE,
        ):
            spec = re.sub(r"\band\b", ",", m.group(1), flags=re.IGNORECASE)
            for tn in expand_num_list(spec):
                cited_tbls.add(tn)
                register_table_refs(tn)

        for m in re.finditer(
            r"\b(?:Schemes?|Схем[аы]?)\s+(\d+(?:\s*(?:[-–—,]|\b(?:and|и)\b)\s*\d+)+)\b",
            raw,
            re.IGNORECASE,
        ):
            spec = re.sub(r"\b(?:and|и)\b", ",", m.group(1), flags=re.IGNORECASE)
            for sn in expand_num_list(spec):
                cited_schs.add(sn)
                if sn not in checked_sch_caps and sn in sch_captions:
                    checked_sch_caps.add(sn)
                    register_refs(sch_captions[sn])

        for m in re.finditer(
            r"\b(?:Schemes?|Схем[аы]?)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?",
            raw,
            re.IGNORECASE,
        ):
            sn = int(m.group(1))
            cited_schs.add(sn)
            panel_spec = m.group(2) or m.group(3) or ""
            if panel_spec and sn in sch_panels_avail:
                for p in expand_letter_range(panel_spec):
                    if p not in sch_panels_avail[sn]:
                        issues.append(("warning", f"Scheme {sn}: в тексте есть ссылка на панель ({p}), но в подписи она не найдена."))
            if sn not in checked_sch_caps and sn in sch_captions:
                checked_sch_caps.add(sn)
                register_refs(sch_captions[sn])

        for m in re.finditer(
            rf"\b(?:Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)(?:\s*[-–—,]\s*\(({EQ_NUM_TOKEN_PAT})\))?",
            raw,
            re.IGNORECASE,
        ):
            cited_eqs.add(normalize_eq_label(m.group(1)))
            if m.group(2):
                cited_eqs.add(normalize_eq_label(m.group(2)))

        for m in re.finditer(r"\bSections?\s+(\d+(?:\.\d+)*(?:(?:\s*[-–—]\s*|\s*,\s*and\s+|\s*,\s*|\s+and\s+)\d+(?:\.\d+)*)*)\b", raw, re.IGNORECASE):
            for sec_num in re.findall(r"\d+(?:\.\d+)*", m.group(1)):
                cited_secs.add(sec_num)

    for fn, cap in fig_captions.items():
        if fn not in checked_fig_caps:
            checked_fig_caps.add(fn)
            register_refs(cap)
    for sn, cap in sch_captions.items():
        if sn not in checked_sch_caps:
            checked_sch_caps.add(sn)
            register_refs(cap)
    for tn in range(1, len(tables) + 1):
        register_table_refs(tn)

    for fn in sorted(fig_captions.keys()):
        if fn not in cited_figs:
            issues.append(("warning", f"Figure {fn} добавлен, но ни разу не упомянут в тексте."))
    for fn in sorted(cited_figs):
        if fn not in fig_captions:
            issues.append(("error", f"В тексте есть ссылка на Figure {fn}, но сам рисунок не загружен."))

    for sn in sorted(sch_captions.keys()):
        if sn not in cited_schs:
            issues.append(("warning", f"Scheme {sn} добавлена, но ни разу не упомянута в тексте."))
    for sn in sorted(cited_schs):
        if sn not in sch_captions:
            issues.append(("error", f"В тексте есть ссылка на Scheme {sn}, но сама схема не загружена."))
    if cited_schs:
        missing_sch = [i for i in range(1, max(cited_schs) + 1) if i not in cited_schs]
        if missing_sch:
            issues.append(("warning", f"Пропущены упоминания схем в тексте: {[f'Scheme {i}' for i in missing_sch]}."))

    for tn in sorted(tbl_captions.keys()):
        if tn not in cited_tbls:
            issues.append(("warning", f"Table {tn} есть в документе, но не упомянута в тексте."))
    for tn in sorted(cited_tbls):
        if tn not in tbl_captions:
            issues.append(("error", f"В тексте есть ссылка на Table {tn}, но таблица отсутствует."))

    for eq_l in sorted(cited_eqs):
        if eq_labels_avail and eq_l not in eq_labels_avail:
            issues.append(("warning", f"Упомянуто Equation ({eq_l}), но уравнения с таким номером нет среди размеченных."))

    for sec_n in sorted(cited_secs):
        if valid_secs and sec_n not in valid_secs:
            issues.append(("warning", f"Упомянута Section {sec_n}, но заголовок с таким номером не найден среди размеченных."))

    if cited_sfigs:
        missing_sf = [i for i in range(1, max(cited_sfigs) + 1) if i not in cited_sfigs]
        if missing_sf:
            issues.append(("warning", f"Пропущены сопроводительные рисунки: {[f'Figure S{i}' for i in missing_sf]}."))
    if cited_sschs:
        missing_ssch = [i for i in range(1, max(cited_sschs) + 1) if i not in cited_sschs]
        if missing_ssch:
            issues.append(("warning", f"Пропущены сопроводительные схемы: {[f'Scheme S{i}' for i in missing_ssch]}."))
    if cited_stbls:
        missing_st = [i for i in range(1, max(cited_stbls) + 1) if i not in cited_stbls]
        if missing_st:
            issues.append(("warning", f"Пропущены сопроводительные таблицы: {[f'Table S{i}' for i in missing_st]}."))

    if ref_count > 0:
        missing_refs = [i for i in range(1, ref_count + 1) if i not in seen_refs_set]
        if missing_refs:
            issues.append(("warning", f"Не процитированы источники из списка References: {missing_refs}."))
        out_of_bounds = [n for n in seen_refs_set if n > ref_count]
        if out_of_bounds:
            issues.append(("error", f"Ссылки в тексте выходят за пределы списка References ({ref_count}): {sorted(out_of_bounds)}."))
        cited_sorted = sorted(seen_refs_order)
        out_of_order = [n for n, exp in zip(seen_refs_order, cited_sorted) if n != exp]
        if out_of_order:
            issues.append(("warning", f"Нарушен последовательный порядок первого упоминания ссылок (скачок на): {out_of_order}."))


    ref_blocks_diag = [b for b in blocks if b.get("role") == "References"]
    for ref_i, b in enumerate(ref_blocks_diag, start=1):
        info = b.get("cta_ref_info") or {}
        st_ref = info.get("status")
        if st_ref == "bib_pending":
            issues.append(("warning", f"Reference [{ref_i}]: найдено библиографическим поиском Crossref — требуется подтверждение или отклонение на вкладке 2."))
        elif st_ref == "incomplete":
            miss = ", ".join(info.get("missing_fields", []))
            issues.append(("warning", f"Reference [{ref_i}]: неполные метаданные ({miss}), оставлен исходный текст — проверьте вручную."))
        elif st_ref == "not_found":
            issues.append(("warning", f"Reference [{ref_i}]: DOI не найден, оставлен исходный текст — проверьте вручную."))
        if info.get("duplicate_of"):
            issues.append(("warning", f"Reference [{ref_i}]: дубликат ссылки [{info['duplicate_of']}]."))

    if not issues:
        issues.append(("success", "Проверка пройдена: все разделы, рисунки, схемы, панели, таблицы, уравнения, S-материалы и ссылки согласованы."))
    return issues


def format_author_display_name(author: dict) -> str:
    raw_name = (
        author.get("name")
        or author.get("full_name")
        or f"{author.get('first_name', '')} {author.get('middle_initial', '')} {author.get('last_name', '')}"
    )
    return re.sub(r"\s+", " ", str(raw_name)).strip()


def aggregate_credit_from_authors(authors: list[dict]) -> list[tuple[str, str]]:
    author_entries = []
    for a in authors:
        display_name = format_author_display_name(a)
        if not display_name:
            continue
        selected = set(a.get("credit_roles", []))
        ordered_roles = [r for r in CREDIT_ROLES if r in selected]
        for r in a.get("credit_roles", []):
            if r not in ordered_roles and str(r).strip():
                ordered_roles.append(str(r).strip())
        if ordered_roles:
            author_entries.append((display_name, ", ".join(ordered_roles)))
    return author_entries


def render_typst_page_setup(
    theme: dict,
    meta: dict,
    has_equations: bool = False,
    authors: list[dict] | None = None,
    front_matter: dict | None = None,
    proof_mode: bool = False,
) -> str:
    primary = theme["primary_color"]
    hdr_col = theme.get("header_text_color", primary)
    journal_line = escape_typst(f"Chimica Techno Acta {meta['year']}, vol. {meta['vol']}, No. {meta['issue']}")
    art_type = escape_typst(meta["article_type"])
    clean_doi = meta["doi"].replace("https://doi.org/", "").strip()
    doi_esc = escape_typst(clean_doi)
    mitex_import = '#import "@preview/mitex:0.2.6": *\n' if has_equations else ""
    is_two_col = theme.get("layout_mode", "2 колонки") == "2 колонки"

    doc_title = json.dumps(str(meta.get("title", "")).strip(), ensure_ascii=False)
    author_names = [format_author_display_name(a) for a in (authors or []) if format_author_display_name(a)]
    doc_authors = "(" + ", ".join(json.dumps(n, ensure_ascii=False) for n in author_names) + ("," if len(author_names) == 1 else "") + ")"
    raw_kw = str((front_matter or {}).get("keywords", ""))
    kw_items = [k.strip() for k in re.split(r"[;,]", raw_kw) if k.strip()]
    doc_keywords = "(" + ", ".join(json.dumps(k, ensure_ascii=False) for k in kw_items) + ("," if len(kw_items) == 1 else "") + ")"
    pub_date = parse_iso_date(str(meta.get("available_online") or meta.get("available_date") or ""))
    doc_meta_block = (
        f"#set document(\n"
        f"  title: {doc_title},\n"
        f"  author: {doc_authors},\n"
        f"  keywords: {doc_keywords},\n"
        f"  date: datetime(year: {pub_date.year}, month: {pub_date.month}, day: {pub_date.day}),\n"
        f")\n"
    )

    if is_two_col:
        footnote_setup = '''#set footnote.entry(
  separator: line(length: 30%, stroke: 0.5pt + black),
  clearance: 8pt,
  gap: 4pt,
  indent: 0pt,
)
#show footnote.entry: set text(size: 8pt, fill: black, hyphenate: true)
#show footnote.entry: set par(justify: true, leading: 0.45em)'''
    else:
        footnote_setup = '''#set footnote.entry(
  separator: pad(x: 2cm)[#line(length: 30%, stroke: 0.5pt + black)],
  clearance: 8pt,
  gap: 4pt,
  indent: 0pt,
)
#show footnote.entry: it => pad(x: 2cm)[
  #set text(size: 8pt, fill: black, hyphenate: true)
  #set par(justify: true, leading: 0.45em)
  #it
]'''

    bg_tint = theme.get("bg_tint_color", "#F7EFEF")
    if proof_mode:
        aq_def = '''#let aq_mark(body, comment) = body
#let aq_mark_num(n, body) = {
  box(fill: rgb("#FEF08A"), stroke: (bottom: 1.2pt + rgb("#DC2626")), inset: (x: 2pt, y: 1pt), radius: 2pt)[#body]
  super[#link(label("aq-row-" + str(n)))[#box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 2.5pt, y: 0.8pt), radius: 2pt)[#text(size: 6.5pt, fill: rgb("#DC2626"), weight: "bold")[AQ#n]]]]
  [#metadata(n) #label("aq-in-" + str(n))]
}
#let aq_auto_badge(n) = super[#link(label("aq-row-" + str(n)))[#box(fill: rgb("#FEF08A"), stroke: 0.6pt + rgb("#DC2626"), inset: (x: 2.5pt, y: 0.8pt), radius: 2pt)[#text(size: 6.5pt, fill: rgb("#DC2626"), weight: "bold")[AQ#n]]]]
#let aq_authors_badge = [ #aq_auto_badge(1)]
'''

        proof_hdr_tag = '  •  AUTHOR PROOF'
    else:
        aq_def = '#let aq_mark(body, comment) = body\n#let aq_mark_num(n, body) = body\n#let aq_auto_badge(n) = none\n#let aq_authors_badge = none\n'
        proof_hdr_tag = ''


    return f'''
{mitex_import}{doc_meta_block}{aq_def}#show link: set text(fill: rgb("{hdr_col}"))

#set page(
  paper: "a4",
  margin: (top: 2.0cm, bottom: 1.9cm, left: 1.5cm, right: 1.5cm),
  header: context {{
    if counter(page).get().first() > 1 {{
      set text(size: 8.5pt, fill: rgb("{hdr_col}"), hyphenate: false)
      grid(columns: (1fr, auto), align: (left, right), [{journal_line}{proof_hdr_tag}], [{art_type}])
    }}
  }},
  footer: context {{
    let curr = counter(page).get().first()
    let end_locs = query(<article-end>)
    let total = if end_locs.len() > 0 {{
      counter(page).at(end_locs.first().location()).first()
    }} else {{
      counter(page).final().first()
    }}
    set text(size: 8.5pt, fill: rgb("{hdr_col}"), hyphenate: false)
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
#set text(font: ("Sitka Text", "Georgia", "Liberation Serif"), size: 9.5pt, lang: "en", hyphenate: false)
#set par(justify: true, leading: 0.6em)
{footnote_setup}
#show heading.where(level: 1): it => block(above: 15pt, below: 5pt, width: 100%, sticky: true)[
  #align(left)[
    #text(size: 11pt, weight: "bold", fill: rgb("{primary}"), hyphenate: false)[#it.body]
    #v(-0.22cm)
    #line(length: 100%, stroke: 1.4pt + rgb("{primary}"))
  ]
]
#show heading.where(level: 2): it => block(above: 10pt, below: 4pt, width: 100%, sticky: true)[
  #align(left)[
    #text(size: 10pt, weight: "bold", fill: rgb("{primary}"), hyphenate: false)[#it.body]
    #v(-0.22cm)
    #line(length: 100%, stroke: 0.7pt + rgb("{primary}"))
  ]
]
#show heading.where(level: 3): it => block(above: 8pt, below: 4pt, width: 100%, sticky: true)[
  #align(left)[
    #text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"), hyphenate: false)[#it.body]
    #v(-0.22cm)
    #line(length: 100%, stroke: 0.4pt + rgb("{primary}"))
  ]
]
#show outline.entry: set text(size: 8.5pt, hyphenate: false)
#show outline.entry.where(level: 1): set text(weight: "bold")
'''


def resolve_asset(*rel_paths: str) -> str:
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


def render_typst_page1_header(theme: dict, meta: dict) -> str:
    primary = theme["primary_color"]
    accent = theme.get("accent_color", primary)
    logo_path = resolve_asset("assets/logo_cta.png", "assets/logo.png")
    logo_el = (
        f'#image("{logo_path}", height: 1.15cm)'
        if logo_path
        else f'#box(stroke: 0.5pt + rgb("{accent}"), inset: 6pt)[*Chimica Techno Acta*]'
    )
    art_type = escape_typst(meta.get("article_type", "ARTICLE").upper())
    year = escape_typst(str(meta.get("year", "2026")))
    vol = escape_typst(str(meta.get("vol") or meta.get("volume", "14(1)")))
    art_num = escape_typst(str(meta.get("issue") or meta.get("article_number", "10434")))
    doi_raw = str(meta.get("doi", "10.15826/chimtech.10434")).strip()
    doi_clean = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi_raw, flags=re.IGNORECASE).strip()

    return f'''
#set text(size: 8.5pt, fill: rgb("{accent}"), hyphenate: false)
#grid(
  columns: (auto, 1fr, auto),
  gutter: 10pt,
  align: (left + bottom, left + bottom, right + bottom),
  [{logo_el}],
  [published by Ural Federal University \\ eISSN 2411-1414 \\ #link("https://chimicatechnoacta.ru")[chimicatechnoacta.ru]],
  [{art_type} \\ {year}, vol. {vol}, No. {art_num} \\ DOI: #link("https://doi.org/{doi_clean}")[{escape_typst(doi_clean)}]]
)
#set text(size: 9.5pt, fill: black, hyphenate: false)
#v(0.25cm)
'''


def render_typst_badges_and_qr(meta: dict, qr_path: str) -> str:
    cm_url = build_crossmark_url(meta["doi"], meta["available_online"])
    oa_path = resolve_asset("assets/oa_icon.png", "assets/icons/oa.svg", "assets/oa.png")
    cm_path = resolve_asset("assets/crossmark.png", "assets/icons/crossmark.svg")

    oa_el = f'#image("{oa_path}", height: 1.2cm)' if oa_path else '#box(stroke: 0.5pt, inset: 4pt)[OA]'
    qr_el = (
        f'#image("{qr_path.replace(chr(92), "/")}", height: 1.3cm)'
        if (qr_path and os.path.exists(qr_path))
        else '#box(stroke: 0.5pt, inset: 4pt)[QR]'
    )
    cm_el = (
        f'#link("{cm_url}")[#image("{cm_path}", height: 1.2cm)]'
        if cm_path
        else f'#link("{cm_url}")[#box(stroke: 0.5pt, inset: 4pt)[Check for updates]]'
    )

    return f'''
#align(right)[
  #grid(columns: (auto, auto, auto), gutter: 8pt, align: horizon, [{oa_el}], [{qr_el}], [{cm_el}])
]
#v(0.2cm)
'''


def _format_short_author_name(author: dict) -> str:
    fn = str(author.get("first_name", "")).strip()
    mi = str(author.get("middle_initial", "")).strip()
    ln = str(author.get("last_name", "")).strip()

    if fn or ln:
        parts = []
        if fn:
            parts.append(f"{fn[0].upper()}.")
        if mi:
            parts.append(f"{mi[0].upper()}.")
        if ln:
            parts.append(ln)
        return " ".join(parts)

    raw_full = str(author.get("name") or author.get("full_name") or "").strip()
    tokens = raw_full.split()
    if len(tokens) >= 2:
        inits = " ".join(f"{t[0].upper()}." for t in tokens[:-1])
        return f"{inits} {tokens[-1]}"
    return raw_full


def render_typst_title_and_authors(theme: dict, meta: dict, authors: list[dict], affiliations: list[dict]) -> str:
    primary = theme["primary_color"]
    title = _render_rich_field_typst(meta, "title", apply_nbsp=False) or escape_typst("Title of this manuscript")

    orcid_path = resolve_asset("assets/orcid.png")
    orcid_icon = (
        f'#box(baseline: -15%)[#image("{orcid_path}", height: 0.22cm)]'
        if orcid_path
        else '#super[#text(size: 6pt, fill: rgb("#A6CE39"))[*iD*]]'
    )
    ror_path = resolve_asset("assets/ror.png")
    ror_icon = (
        f'#box(baseline: 20%)[#image("{ror_path}", height: 0.32cm)]'
        if ror_path
        else '#text(size: 7pt, fill: gray)[[ROR]]'
    )

    valid_authors = []
    for a in authors:
        raw_name = (
            a.get("name")
            or a.get("full_name")
            or f"{a.get('first_name', '')} {a.get('middle_initial', '')} {a.get('last_name', '')}"
        )
        name = escape_typst(re.sub(r"\s+", " ", raw_name).strip())
        if name:
            valid_authors.append((a, name))

    author_chunks = []
    corr_entries = []
    corr_authors_with_email = 0
    for idx, (a, name) in enumerate(valid_authors):
        aff_source = a.get("affil_letters") if "affil_letters" in a else a.get("affiliations", [])
        aff_letters = [str(x).strip() for x in aff_source if str(x).strip()]
        aff_joined = "".join(aff_letters)

        is_corr = bool(a.get("is_corr", a.get("is_corresponding", False)))
        if is_corr:
            sup_payload = f"{aff_joined} *" if aff_joined else "*"
            short_name = escape_typst(_format_short_author_name(a))
            author_has_email = False
            for em_key in ("email_1", "email_2", "email"):
                em = str(a.get(em_key, "")).strip()
                if em:
                    em_esc = escape_typst(em)
                    entry = f'#link("mailto:{em}")[{em_esc}] ({short_name})' if short_name else f'#link("mailto:{em}")[{em_esc}]'
                    if entry not in corr_entries:
                        corr_entries.append(entry)
                        author_has_email = True
            if author_has_email:
                corr_authors_with_email += 1
        else:
            sup_payload = aff_joined

        sup_str = f'~#super("{sup_payload}");' if sup_payload else ""
        orcid_val = str(a.get("orcid", "")).strip()
        orcid_str = ""
        if orcid_val:
            orcid_clean = re.sub(r"^https?://orcid\.org/", "", orcid_val, flags=re.IGNORECASE).strip()
            orcid_str = f'~#link("https://orcid.org/{orcid_clean}")[{orcid_icon}]'

        comma = "," if idx < len(valid_authors) - 1 else ""
        author_chunks.append(f"#box[*{name}*{sup_str}{orcid_str}{comma}]")

    aff_lines = []
    for aff in affiliations:
        letter = escape_typst(str(aff.get("letter", "")).strip())
        text_aff = escape_typst(str(aff.get("text", "")).strip())
        ror_url = str(aff.get("colab_url") or aff.get("ror") or "").strip()
        ror_part = ""
        if ror_url:
            full_ror = ror_url if ror_url.startswith("http") else f"https://ror.org/{ror_url}"
            ror_part = f' #link("{full_ror}")[{ror_icon}]'
        if letter and text_aff:
            aff_lines.append(f"*{letter}:* {text_aff}{ror_part}")

    if corr_entries:
        corr_label = "Corresponding authors" if corr_authors_with_email > 1 else "Corresponding author"
        aff_lines.append(f"*\\* {corr_label}:* {', '.join(corr_entries)}")

    return f'''
#par(justify: false)[#text(size: 17pt, weight: "bold", fill: rgb("{primary}"))[{title}]]
#v(0.2cm)
#par(justify: false)[#text(size: 10pt)[{" ".join(author_chunks)}#aq_authors_badge]] <aq-authors>
#v(0.15cm)

#text(size: 8pt)[
{" \\\n".join(aff_lines)}
]
#v(0.05cm)
'''

def render_typst_page1_asymmetric_grid(theme: dict, meta: dict, front_matter: dict) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]
    ava_raw = meta.get("available_online") or meta.get("available_date")
    copyright_year = parse_iso_date(str(ava_raw)).year if ava_raw else meta.get("year", "2026")
    year = escape_typst(str(copyright_year))

    abstract_text = _render_rich_field_typst(front_matter, "abstract", apply_nbsp=True)

    raw_kf = front_matter.get("key_findings") or meta.get("key_findings", [])
    ref_kf = front_matter.get("_key_findings_raw_ref", [])
    typ_kf = front_matter.get("key_findings_typst", [])
    kf_inl = front_matter.get("key_findings_inline_maths", [])

    kf_list = []
    for idx, k in enumerate(raw_kf):
        k_str = str(k).strip()
        if not k_str:
            continue
        if idx < len(typ_kf) and idx < len(ref_kf) and ref_kf[idx] == k and typ_kf[idx]:
            item_t = typ_kf[idx]
        else:
            item_t = escape_typst(k_str)
        item_t = bind_units_nbsp(item_t)
        if kf_inl:
            item_t = _inject_inline_maths(item_t, kf_inl)
        item_t = _ensure_trailing_dot(item_t)
        kf_list.append(item_t)

    kf_bullets = "\n".join([f"- {k}" for k in kf_list]) if kf_list else "- Key finding 1."

    rec = escape_typst(format_display_date(str(meta.get("received_date") or meta.get("received", ""))))
    rev = escape_typst(format_display_date(str(meta.get("revised_date") or meta.get("revised", ""))))
    acc = escape_typst(format_display_date(str(meta.get("accepted_date") or meta.get("accepted", ""))))
    ava = escape_typst(format_display_date(str(meta.get("available_online") or meta.get("available_date", ""))))
    kw = _render_rich_field_typst(front_matter, "keywords", apply_nbsp=True)
    funding = _render_rich_field_typst(front_matter, "funding", apply_nbsp=True) or bind_units_nbsp(escape_typst(str(meta.get("funding", "None."))))

    read_path = resolve_asset("assets/read_btn.png", "assets/read.png")
    read_el = (
        f'#box(baseline: 15%)[#image("{read_path}", height: 0.22cm)]'
        if read_path
        else '#text(size: 7pt, weight: "bold", fill: rgb("#2c7aa7"))[[READ]]'
    )

    has_supp = bool(meta.get("has_supp", False))
    has_peer = bool(meta.get("has_peer_review", False))
    art_num = str(meta.get("issue") or meta.get("article_number") or "10434").strip()
    supp_files_url = f"https://chimicatechnoacta.ru/rt/suppFiles/{art_num}/0"

    supp_block = ""
    if has_supp or has_peer:
        s_lines = [f'#text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[Supplementary information]']
        if has_supp:
            s_lines.append(f'Supplementary materials: #link("{supp_files_url}")[{read_el}]')
        if has_peer:
            s_lines.append(f'Transparent peer-review: #link("{supp_files_url}")[{read_el}]')
        supp_block = "#v(0.2cm)\n" + " \\\n".join(s_lines)

    sdg_num = str(meta.get("sdg_number") or meta.get("sdg", "7")).strip()
    sdg_pad = sdg_num.zfill(2) if sdg_num.isdigit() else sdg_num
    sdg_path = resolve_asset(f"assets/sdg/sdg_{sdg_pad}.png", f"assets/sdg/sdg_{sdg_num}.png", f"assets/sdg/{sdg_num}.png")
    sdg_el = (
        f'#image("{sdg_path}", width: 2.0cm)'
        if sdg_path
        else f'#box(width: 2cm, height: 2cm, stroke: 0.7pt + rgb("{primary}"), fill: rgb("{bg_tint}"), align(center + horizon)[*SDG {escape_typst(sdg_num)}*])'
    )

    return f'''
#grid(
  columns: (68%, 30%),
  gutter: 2%,
  [
    #pad(left: -1.5cm)[
      #block(fill: rgb("{bg_tint}"), inset: (left: 1.5cm, right: 10pt, top: 10pt, bottom: 10pt), width: 100%)[
        #set par(spacing: 0.6em)
        #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Abstract]
        #v(0.6em, weak: true)
        #text(size: 9pt)[{abstract_text}]
        #v(0.8em, weak: true)
        #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Key findings]
        #v(0.6em, weak: true)
        #text(size: 8pt)[
{kf_bullets}
        ]
      ]
    ]
    #v(-0.15cm)
    #par(leading: 0.45em)[#text(size: 7.5pt, fill: rgb("{primary}"))[
      © {year}, the Authors. This article is published in open access under the terms and conditions of the Creative Commons Attribution (CC BY) license (#link("http://creativecommons.org/licenses/by/4.0/")[http://creativecommons.org/licenses/by/4.0/]), which permits unrestricted reuse of the work in any medium provided the original work is properly cited.
    ]]
  ],
  [
    #set par(spacing: 0.6em)
    #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Accompanying information]
    #v(0.6em, weak: true)
    #text(size: 7.0pt)[
      #text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[Article history] \\
      Received: {rec} \\
      Revised: {rev} \\
      Accepted: {acc} \\
      Available online: {ava}
      #v(0.2cm)
      #text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[Keywords] \\
      {kw}
      #v(0.2cm)
      #text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[Funding] \\
      {funding}
      {supp_block}
      #v(0.2cm)
      #text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[Sustainable Development Goals] \\
      {sdg_el}
    ]
  ]
)
#v(0.4cm)
'''


def render_typst_figure(
    fig: dict,
    fig_num: int,
    is_two_col: bool,
    primary: str,
    valid_ref_count: int,
    valid_figs: set[int] | None = None,
    valid_tbls: set[int] | None = None,
    valid_eqs: set[str] | None = None,
    valid_secs: set[str] | None = None,
    valid_schs: set[int] | None = None,
) -> str:
    width_cm = float(fig.get("width_cm", 8.5 if is_two_col else 14.0))
    width_val = f"{width_cm:.1f}cm"
    pos = fig.get("position", "top")
    if pos not in ("top", "bottom"):
        pos = "top"
    img_path = fig.get("path", "")
    cap_linked = _render_caption_typst(
        fig, primary, valid_figs or set(), valid_tbls or set(), valid_eqs or set(), valid_ref_count, valid_secs or set(), valid_schs or set()
    )
    has_img = bool(img_path and os.path.exists(img_path))
    img_el = (
        f'image("{img_path}", width: {width_val})'
        if has_img
        else f'box(width: {width_val}, height: 3cm, stroke: 0.5pt)[Missing image]'
    )
    cap_prefix = f'#text(fill: rgb("{primary}"), weight: "bold")[Figure {fig_num} •]'

    if fig.get("landscape", False):
        scope_arg = ', scope: "parent"' if is_two_col else ""
        land_img_expr = (
            f'''{{
              let sz = measure(image("{img_path}"))
              if sz.width > 0pt and sz.height > 0pt and (sz.width / sz.height) > (24.5cm / avail_h) {{
                image("{img_path}", width: 24.5cm)
              }} else {{
                image("{img_path}", height: avail_h)
              }}
            }}'''
            if has_img
            else 'box(width: 24.5cm, height: avail_h, stroke: 0.5pt)[Missing image]'
        )
        return f'''
#place(top, float: true{scope_arg})[
  #block(width: 100%, height: 25.7cm)[
    #place(top + left)[#text(size: 1pt, fill: white)[CTALANDSCAPEMARKER]]
    #align(center + horizon)[
      #rotate(-90deg, reflow: true)[
        #block(width: 24.5cm)[
          #context {{
            let cap_block = align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]
            let cap_h = measure(width: 24.5cm, cap_block).height
            let avail_h = calc.max(5cm, 17.5cm - cap_h - 0.25cm)
            stack(
              dir: ttb,
              spacing: 0.2cm,
              align(center, {land_img_expr}),
              cap_block
            )
          }}
        ] <fig-{fig_num}>
      ]
    ]
  ]
]
'''


    if is_two_col:
        scope_arg = ', scope: "parent"' if width_cm > 8.6 else ""
        return f'''
#figure(
  {img_el},
  caption: [#align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]],
  supplement: none,
  placement: {pos}{scope_arg},
  gap: 0.12cm
) <fig-{fig_num}>
'''
    return f'''
#place({pos}, float: true, clearance: 16pt)[
  #block(width: 100%)[
    #align(center)[
      #block(width: 14cm)[
        #stack(
          dir: ttb,
          spacing: 0.12cm,
          align(center)[#{img_el}],
          align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]
        )
        #v(0.1cm)
      ] <fig-{fig_num}>
    ]
  ]
]
'''


def render_typst_scheme(
    sch: dict,
    sch_num: int,
    is_two_col: bool,
    primary: str,
    valid_ref_count: int,
    valid_figs: set[int] | None = None,
    valid_tbls: set[int] | None = None,
    valid_eqs: set[str] | None = None,
    valid_secs: set[str] | None = None,
    valid_schs: set[int] | None = None,
) -> str:
    width_cm = float(sch.get("width_cm", 8.5 if is_two_col else 14.0))
    width_val = f"{width_cm:.1f}cm"
    pos = sch.get("position", "top")
    if pos not in ("top", "bottom"):
        pos = "top"
    img_path = sch.get("path", "")
    cap_linked = _render_caption_typst(
        sch, primary, valid_figs or set(), valid_tbls or set(), valid_eqs or set(), valid_ref_count, valid_secs or set(), valid_schs or set()
    )
    has_img = bool(img_path and os.path.exists(img_path))
    img_el = (
        f'image("{img_path}", width: {width_val})'
        if has_img
        else f'box(width: {width_val}, height: 3cm, stroke: 0.5pt)[Missing scheme]'
    )
    cap_prefix = f'#text(fill: rgb("{primary}"), weight: "bold")[Scheme {sch_num} •]'

    if sch.get("landscape", False):
        scope_arg = ', scope: "parent"' if is_two_col else ""
        land_img_expr = (
            f'''{{
              let sz = measure(image("{img_path}"))
              if sz.width > 0pt and sz.height > 0pt and (sz.width / sz.height) > (24.5cm / avail_h) {{
                image("{img_path}", width: 24.5cm)
              }} else {{
                image("{img_path}", height: avail_h)
              }}
            }}'''
            if has_img
            else 'box(width: 24.5cm, height: avail_h, stroke: 0.5pt)[Missing scheme]'
        )
        return f'''
#place(top, float: true{scope_arg})[
  #block(width: 100%, height: 25.7cm)[
    #place(top + left)[#text(size: 1pt, fill: white)[CTALANDSCAPEMARKER]]
    #align(center + horizon)[
      #rotate(-90deg, reflow: true)[
        #block(width: 24.5cm)[
          #context {{
            let cap_block = align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]
            let cap_h = measure(width: 24.5cm, cap_block).height
            let avail_h = calc.max(5cm, 17.5cm - cap_h - 0.25cm)
            stack(
              dir: ttb,
              spacing: 0.2cm,
              align(center, {land_img_expr}),
              cap_block
            )
          }}
        ] <sch-{sch_num}>
      ]
    ]
  ]
]
'''

    if is_two_col:
        scope_arg = ', scope: "parent"' if width_cm > 8.6 else ""
        return f'''
#figure(
  {img_el},
  caption: [#align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]],
  supplement: none,
  placement: {pos}{scope_arg},
  gap: 0.12cm
) <sch-{sch_num}>
'''
    return f'''
#place({pos}, float: true, clearance: 16pt)[
  #block(width: 100%)[
    #align(center)[
      #block(width: 14cm)[
        #stack(
          dir: ttb,
          spacing: 0.12cm,
          align(center)[#{img_el}],
          align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]
        )
        #v(0.1cm)
      ] <sch-{sch_num}>
    ]
  ]
]
'''



def _format_table_cell_breaks(typ_txt: str, is_narrow_table: bool) -> str:
    # Защищаем URL внутри #link("...") и формулы #mi("...") от вставки #sym.zws;
    stash: list[str] = []

    def _hide(m):
        idx = len(stash)
        stash.append(m.group(0))
        return f"\x00TBLSTASH{idx}\x00"

    s = re.sub(r'#link\("[^"]*"\)|#mi\("(?:\\.|[^"\\])*"\)', _hide, typ_txt)

    # Перенос после ± и ∓ в числах
    s = re.sub(r"(\d)\s*([±∓])\s*(\d)", r"\1\2#sym.zws;\3", s)
    # Мягкий перенос в длинных химических формулах после нижнего индекса перед следующей буквой элемента
    s = re.sub(r'(#sub\("[^"]*"\);)(?=[A-Za-z])', r"\1#sym.zws;", s)
    # Мягкий перенос после слэша (например, в DOI или SDC/YSZ)
    s = re.sub(r"(?<=[A-Za-z0-9])/(?=[A-Za-z0-9])", "/#sym.zws;", s)
    if is_narrow_table:
        s = re.sub(r";\(", ";#sym.zws;(", s)
        s = re.sub(r"\s+\(", " #sym.zws;(", s)

    for idx, val in enumerate(stash):
        s = s.replace(f"\x00TBLSTASH{idx}\x00", val)
    return s

def _is_long_table(tbl: dict) -> bool:
    """Определяет, превышает ли таблица высоту одного полного листа A4 (в книжной ориентации)."""
    if tbl.get("landscape", False):
        return False
    raw_rows = tbl.get("raw_rows") or tbl.get("rows") or []
    if not raw_rows:
        return False
    est_lines = 0
    for r in raw_rows:
        row_lines = max((max(1, (len(str(cell).strip()) + 28) // 29) for cell in r), default=1)
        est_lines += row_lines
    return (len(raw_rows) > 46) or (est_lines > 62)


def render_typst_table(
    theme: dict,
    tbl: dict,
    tbl_num: int,
    is_two_col: bool,
    valid_ref_count: int,
    valid_figs: set[int] | None = None,
    valid_tbls: set[int] | None = None,
    valid_eqs: set[str] | None = None,
    valid_secs: set[str] | None = None,
    valid_schs: set[int] | None = None,
) -> str:
    primary = theme["primary_color"]
    bg_tint = theme["bg_tint_color"]
    rows = tbl.get("rows", [])
    if not rows:
        return ""
    has_typst_rows = "raw_rows" in tbl
    raw_rows = tbl.get("raw_rows", rows)
    spans = tbl.get("spans", {})
    ncols = max(len(r) for r in rows)
    padded_rows = [r + [""] * (ncols - len(r)) for r in rows]
    padded_raw = [r + [""] * (ncols - len(r)) for r in raw_rows]

    header_row_count = 1
    for c_idx in range(ncols):
        sp = spans.get(f"0_{c_idx}", {})
        if not sp.get("skip"):
            header_row_count = max(header_row_count, int(sp.get("rowspan", 1)))
    header_row_count = min(header_row_count, len(padded_rows))

    custom_fs = str(tbl.get("font_size", "Авто") or "Авто").strip()

    if ncols >= 10:
        font_size = "6.5pt"
        inset_x, inset_y = "1.5pt", "2.2pt"
    elif ncols >= 7:
        font_size = "7.5pt"
        inset_x, inset_y = "2.5pt", "2.2pt"
    else:
        font_size = "8.5pt"
        inset_x, inset_y = "4pt", "3pt"

    if custom_fs != "Авто":
        font_size = custom_fs.replace(" ", "")
        fs_num = float(re.sub(r"[^0-9.]", "", font_size) or "8.0")
        if fs_num <= 6.5:
            inset_x, inset_y = "2pt", "1.8pt"
        elif fs_num <= 7.5:
            inset_x, inset_y = "3pt", "2.2pt"

    if 25 <= len(padded_rows) <= 46:
        inset_y = "1.8pt"

    is_narrow_table = ncols >= 6

    col_max_lens = []
    col_max_words = []
    for c_idx in range(ncols):
        max_l = 1
        max_w = 3
        for r_idx, r in enumerate(padded_raw):
            sp = spans.get(f"{r_idx}_{c_idx}", {})
            if sp.get("skip") or int(sp.get("colspan", 1)) > 1:
                continue
            cell_str = str(r[c_idx]).strip()
            cell_lines = [ln.strip() for ln in cell_str.splitlines() if ln.strip()]
            cell_l = max((len(ln) for ln in cell_lines), default=1)
            if cell_l > max_l:
                max_l = cell_l
            for w in re.split(r"[\s/]+", cell_str):
                if len(w) > max_w:
                    max_w = len(w)
        col_max_lens.append(max_l)
        col_max_words.append(min(16, max_w))

    if ncols >= 8:
        col_specs = [f"{max(10, round(max(col_max_words[i] * 1.4, min(36, col_max_lens[i] * 0.6))))}fr" for i in range(ncols)]
    else:
        long_cols = [i for i, l in enumerate(col_max_lens) if l > 18]
        if not long_cols:
            if ncols >= 3:
                max_i = col_max_lens.index(max(col_max_lens))
                col_specs = ["1fr" if i == max_i else "auto" for i in range(ncols)]
            else:
                col_specs = ["1fr"] * ncols
        else:
            col_specs = []
            for i in range(ncols):
                if col_max_lens[i] <= 10 and col_max_words[i] <= 8:
                    col_specs.append("auto")
                else:
                    w_val = max(col_max_words[i] * 1.45, min(42.0, col_max_lens[i] * 0.65))
                    col_specs.append(f"{max(10, round(w_val))}fr")

    header_cells_typ = []
    body_cells_typ = []
    for r_idx, row in enumerate(padded_rows):
        is_hdr = r_idx < header_row_count
        for c_idx, c in enumerate(row):
            sp = spans.get(f"{r_idx}_{c_idx}", {})
            if sp.get("skip"):
                continue

            base_txt = str(c) if has_typst_rows else escape_typst(str(c))
            txt = process_text_crossrefs(
                base_txt,
                primary,
                valid_figs or set(),
                valid_tbls or set(),
                valid_eqs or set(),
                valid_ref_count,
                valid_secs or set(),
                valid_schs or set(),
            )
            txt = _format_table_cell_breaks(txt, is_narrow_table)

            cs = int(sp.get("colspan", 1))
            rs = int(sp.get("rowspan", 1))
            cell_args = []
            if cs > 1:
                cell_args.append(f"colspan: {cs}")
            if rs > 1:
                cell_args.append(f"rowspan: {rs}")
            if is_hdr and cs > 1:
                cell_args.append("align: center + horizon")

            if is_hdr:
                inner = f"#strong[{txt}]"
                if cell_args:
                    header_cells_typ.append(f"table.cell({', '.join(cell_args)})[{inner}]")
                else:
                    header_cells_typ.append(f"[{inner}]")
            else:
                if cell_args:
                    body_cells_typ.append(f"table.cell({', '.join(cell_args)})[{txt}]")
                else:
                    body_cells_typ.append(f"[{txt}]")

    cap_linked = _render_caption_typst(
        tbl, primary, valid_figs or set(), valid_tbls or set(), valid_eqs or set(), valid_ref_count, valid_secs or set(), valid_schs or set()
    )
    fn_base = _render_rich_field_typst(tbl, "footnote", apply_nbsp=False)
    footnote = process_text_crossrefs(
        fn_base,
        primary,
        valid_figs or set(),
        valid_tbls or set(),
        valid_eqs or set(),
        valid_ref_count,
        valid_secs or set(),
        valid_schs or set(),
    )
    fn_block = (
        f'#align(left)[#par(justify: false, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8pt)[{footnote}]]]'
        if footnote
        else ""
    )
    cap_prefix = f'#text(fill: rgb("{primary}"), weight: "bold")[Table {tbl_num} •]'
    cap_cont_prefix = f'#text(fill: rgb("{primary}"), weight: "bold")[Table {tbl_num} (continued)]'

    hline_top = f'table.hline(stroke: 1.2pt + rgb("{primary}"))'
    hline_mid = f'table.hline(stroke: 0.8pt + rgb("{primary}"))'
    hline_bot = f'table.hline(stroke: 1.2pt + rgb("{primary}"))'

    if tbl.get("landscape", False):
        if custom_fs != "Авто":
            land_font = custom_fs.replace(" ", "")
        else:
            land_font = "7.5pt" if ncols >= 10 else "8pt"
        land_fs_num = float(re.sub(r"[^0-9.]", "", land_font) or "8.0")
        land_inset_x = "2.5pt" if (ncols >= 10 or land_fs_num <= 7.0) else "4pt"
        land_inset_y = "1.8pt" if land_fs_num <= 7.0 else "2.2pt"
        use_zebra_land = bool(tbl.get("zebra", False)) and (len(padded_rows) - header_row_count) > 5

        total_land_w_cm = 25.0
        col_weights = []
        for c_idx in range(ncols):
            all_words = []
            for r_i in range(len(padded_raw)):
                sp = spans.get(f"{r_i}_{c_idx}", {})
                if sp.get("skip") or int(sp.get("colspan", 1)) > 1:
                    continue
                all_words.extend(len(w) for w in re.split(r"[\s/]+", str(padded_raw[r_i][c_idx])) if w)
            max_word_len = min(18, max(all_words, default=3))
            body_lens = [
                len(str(padded_raw[r_i][c_idx]).strip())
                for r_i in range(header_row_count, len(padded_raw))
                if not spans.get(f"{r_i}_{c_idx}", {}).get("skip")
                and int(spans.get(f"{r_i}_{c_idx}", {}).get("colspan", 1)) == 1
            ]
            avg_body = (sum(body_lens) / len(body_lens)) if body_lens else 4.0
            w_score = max(float(max_word_len) * 1.25, min(32.0, avg_body * 0.75 + 4.0))
            col_weights.append(w_score)

        sum_w = sum(col_weights) or 1.0
        raw_cm = [total_land_w_cm * (w / sum_w) for w in col_weights]
        min_col_cm = min(1.1, total_land_w_cm / max(1, ncols))
        clamped_cm = [max(min_col_cm, x) for x in raw_cm]
        scale_f = total_land_w_cm / sum(clamped_cm)
        land_col_specs = [f"{(x * scale_f):.2f}cm" for x in clamped_cm]

        body_row_indices = list(range(header_row_count, len(padded_rows)))
        chars_per_cm = 6.2 * (8.0 / max(5.5, land_fs_num))
        line_h_pt = 9.2 * (land_fs_num / 8.0)
        row_heights_pt: dict[int, float] = {}
        for r_idx in body_row_indices:
            max_lines = 1
            for c_idx in range(ncols):
                sp = spans.get(f"{r_idx}_{c_idx}", {})
                if sp.get("skip"):
                    continue
                cs = max(1, int(sp.get("colspan", 1)))
                col_w_cm = sum(clamped_cm[c_idx : min(ncols, c_idx + cs)]) * scale_f
                chars_per_line = max(4, int(col_w_cm * chars_per_cm))
                cell_str = str(padded_raw[r_idx][c_idx]).strip()
                explicit_lines = cell_str.splitlines() or [""]
                lines_cnt = sum(max(1, (len(ln) + chars_per_line - 1) // chars_per_line) for ln in explicit_lines)
                if lines_cnt > max_lines:
                    max_lines = lines_cnt
            row_heights_pt[r_idx] = max_lines * line_h_pt + 4.0

        hdr_height_pt = header_row_count * 20.0 + 8.0
        cap_height_pt = max(20.0, (len(tbl.get("caption", "")) / 150.0 + 1) * 11.0 + 8.0)
        fn_height_pt = max(16.0, (len(tbl.get("footnote", "")) / 155.0 + 1) * 10.0 + 6.0) if fn_block else 0.0
        max_land_h_pt = 500.0

        chunks: list[list[int]] = []
        curr_chunk: list[int] = []
        curr_h = hdr_height_pt + cap_height_pt
        i_ptr = 0
        while i_ptr < len(body_row_indices):
            r_idx = body_row_indices[i_ptr]
            group_span = 1
            for c_idx in range(ncols):
                sp = spans.get(f"{r_idx}_{c_idx}", {})
                if not sp.get("skip"):
                    group_span = max(group_span, int(sp.get("rowspan", 1)))
            group_rows = [
                body_row_indices[k]
                for k in range(i_ptr, min(len(body_row_indices), i_ptr + group_span))
            ]
            group_h = sum(row_heights_pt[r] for r in group_rows)
            is_last_group = (i_ptr + len(group_rows)) >= len(body_row_indices)
            extra_bottom = fn_height_pt if is_last_group else 0.0

            if curr_chunk and (curr_h + group_h + extra_bottom > max_land_h_pt):
                chunks.append(curr_chunk)
                curr_chunk = list(group_rows)
                curr_h = hdr_height_pt + 22.0 + group_h
            else:
                curr_chunk.extend(group_rows)
                curr_h += group_h
            i_ptr += len(group_rows)

        if curr_chunk or not chunks:
            chunks.append(curr_chunk)

        scope_arg = ', scope: "parent"' if is_two_col else ""
        land_pages_typ = []
        for ch_idx, chunk_rows in enumerate(chunks):
            is_first_pg = (ch_idx == 0)
            is_last_pg = (ch_idx == len(chunks) - 1)
            chunk_body_cells = []
            for local_r, r_idx in enumerate(chunk_rows):
                for c_idx, c in enumerate(padded_rows[r_idx]):
                    sp = spans.get(f"{r_idx}_{c_idx}", {})
                    if sp.get("skip"):
                        continue
                    base_txt = str(c) if has_typst_rows else escape_typst(str(c))
                    txt = process_text_crossrefs(
                        base_txt,
                        primary,
                        valid_figs or set(),
                        valid_tbls or set(),
                        valid_eqs or set(),
                        valid_ref_count,
                        valid_secs or set(),
                        valid_schs or set(),
                    )
                    txt = _format_table_cell_breaks(txt, is_narrow_table=False)
                    cs = int(sp.get("colspan", 1))
                    rs = min(int(sp.get("rowspan", 1)), len(chunk_rows) - local_r)
                    cell_args = []
                    if cs > 1:
                        cell_args.append(f"colspan: {cs}")
                    if rs > 1:
                        cell_args.append(f"rowspan: {rs}")
                    if cell_args:
                        chunk_body_cells.append(f"table.cell({', '.join(cell_args)})[{txt}]")
                    else:
                        chunk_body_cells.append(f"[{txt}]")

            table_entries = [hline_top] + header_cells_typ + [hline_mid] + chunk_body_cells + [hline_bot]
            chunk_fill = (
                f'(x, y) => if y < {header_row_count} or (y >= {header_row_count} and calc.odd(y - {header_row_count})) {{ rgb("{bg_tint}") }} else {{ none }}'
                if use_zebra_land
                else f'(x, y) => if y < {header_row_count} {{ rgb("{bg_tint}") }} else {{ none }}'
            )
            cap_line = (
                f'align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]'
                if is_first_pg
                else f'align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_cont_prefix}]]]'
            )
            lbl_tag = f" <tbl-{tbl_num}>" if is_first_pg else ""
            stack_parts = [
                cap_line,
                f'''block(width: 25.0cm)[
              #set text(size: {land_font}, hyphenate: false)
              #set par(justify: false, leading: 0.42em, first-line-indent: 0cm)
              #table(
                columns: ({", ".join(land_col_specs)}),
                align: left + top,
                stroke: none,
                fill: {chunk_fill},
                inset: (x: {land_inset_x}, y: {land_inset_y}),
                {", ".join(table_entries)}
              )
            ]''',
            ]
            if is_last_pg and fn_block:
                stack_parts.append(fn_block.lstrip("#"))

            land_pages_typ.append(f'''
#place(top, float: true{scope_arg})[
  #block(width: 100%, height: 25.7cm)[
    #place(top + left)[#text(size: 1pt, fill: white)[CTALANDSCAPEMARKER]]
    #place(left + horizon)[
      #rotate(-90deg, reflow: true)[
        #block(width: 25.0cm)[
          #stack(
            dir: ttb,
            spacing: 0.14cm,
            {",\n            ".join(stack_parts)}
          )
        ]{lbl_tag}
      ]
    ]
  ]
]
''')
        return "\n".join(land_pages_typ)

    is_long_table = _is_long_table(tbl)
    use_zebra = bool(tbl.get("zebra", False)) and (len(padded_rows) - header_row_count) > 5
    span = tbl.get("span", "1 колонка")
    w = "18cm" if (span == "2 колонки (вся ширина)" or ncols >= 6) else "14cm"

    if is_long_table:
        hdr_end_y = header_row_count
        long_fill_expr = (
            f'(x, y) => if (y >= 1 and y <= {hdr_end_y}) or (y > {hdr_end_y + 1} and calc.even(y - {hdr_end_y})) {{ rgb("{bg_tint}") }} else {{ none }}'
            if use_zebra
            else f'(x, y) => if (y >= 1 and y <= {hdr_end_y}) {{ rgb("{bg_tint}") }} else {{ none }}'
        )
        cap_header_cell = f'''table.cell(colspan: {ncols}, stroke: none, fill: none, inset: (x: 0pt, top: 0pt, bottom: 4pt))[
          #context {{
            let q = query(<tbl-{tbl_num}>)
            let is_first = q.len() == 0 or here().page() == q.first().location().page()
            if is_first {{
              align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]
            }} else {{
              align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_cont_prefix}]]]
            }}
          }}
        ]'''

        long_hdr_entries = [cap_header_cell, hline_top] + header_cells_typ + [hline_mid]
        long_body_entries = body_cells_typ + [hline_bot]

        long_table_inner = f'''
#v(0.2cm)
#block(width: 100%)[
  #set text(size: {font_size}, hyphenate: false)
  #set par(justify: false, leading: 0.42em, first-line-indent: 0cm)
  #table(
    columns: ({", ".join(col_specs)}),
    align: left + top,
    stroke: none,
    fill: {long_fill_expr},
    inset: (x: {inset_x}, y: {inset_y}),
    table.header(
      repeat: true,
      {", ".join(long_hdr_entries)}
    ),
    {", ".join(long_body_entries)}
  ) <tbl-{tbl_num}>
  {f"#v(0.12cm)\n  {fn_block}" if fn_block else ""}
]
#v(0.2cm)
'''
        if is_two_col:
            return long_table_inner
        return f'''
#align(center)[
  #block(width: {w})[{long_table_inner}]
]
'''

    hdr_end_y = header_row_count
    short_fill_expr = (
        f'(x, y) => if y < {hdr_end_y} or (y > {hdr_end_y} and calc.odd(y - {hdr_end_y})) {{ rgb("{bg_tint}") }} else {{ none }}'
        if use_zebra
        else f'(x, y) => if y < {hdr_end_y} {{ rgb("{bg_tint}") }} else {{ none }}'
    )
    short_entries = [hline_top] + header_cells_typ + [hline_mid] + body_cells_typ + [hline_bot]
    stack_items = [
        f'align(left)[#par(justify: true, leading: 0.42em, first-line-indent: 0cm)[#text(size: 8.5pt)[{cap_prefix} {cap_linked}]]]',
        f'''block(width: 100%)[
      #set text(size: {font_size}, hyphenate: false)
      #set par(justify: false, leading: 0.42em, first-line-indent: 0cm)
      #table(
        columns: ({", ".join(col_specs)}),
        align: left + top,
        stroke: none,
        fill: {short_fill_expr},
        inset: (x: {inset_x}, y: {inset_y}),
        {", ".join(short_entries)}
      )
    ]''',
    ]
    if fn_block:
        stack_items.append(fn_block.lstrip("#"))

    table_core = f'''
#block(width: 100%)[
  #stack(
    dir: ttb,
    spacing: 0.12cm,
    {",\n    ".join(stack_items)}
  )
] <tbl-{tbl_num}>
'''
    pos = tbl.get("position", "top")
    if pos not in ("top", "bottom"):
        pos = "top"

    if is_two_col:
        scope_arg = ', scope: "parent"' if (span == "2 колонки (вся ширина)" or ncols >= 6) else ""
        return f'#place({pos}, float: true, clearance: 14pt{scope_arg})[{table_core}]'
    return f'''
#place({pos}, float: true, clearance: 14pt)[
  #block(width: 100%)[
    #align(center)[
      #block(width: {w})[{table_core}]
    ]
  ]
]
'''

def _inject_inline_maths(txt: str, inline_maths: list[dict]) -> str:
    for im in inline_maths:
        ph = f"@@INLINEMATH_{im['idx']}@@"
        raw_ltx = clean_mathtype_latex(im.get("latex", ""))
        if raw_ltx:
            raw_ltx = raw_ltx.replace(r"\rightleftharpoons", "⇌")
            ltx_esc = raw_ltx.replace("\\", "\\\\").replace('"', '\\"')
            txt = txt.replace(ph, f'#mi("{ltx_esc}");')
        else:
            txt = txt.replace(ph, '#text(fill: red, weight: "bold")[[MATH]]')
    return txt


def _inject_footnotes(
    txt: str,
    footnotes: list[dict],
    primary: str,
    valid_figs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    valid_ref_count: int,
    valid_secs: set[str],
    valid_schs: set[int],
) -> str:
    for fn in footnotes:
        ph = f"@@FOOTNOTE_{fn['idx']}@@"
        fn_txt = process_text_crossrefs(
            fn.get("typst_text", ""),
            primary,
            valid_figs,
            valid_tbls,
            valid_eqs,
            valid_ref_count,
            valid_secs,
            valid_schs,
        )
        txt = txt.replace(ph, f"#footnote[{fn_txt}]")
    return txt


def render_typst_body_and_headings(
    theme: dict,
    blocks: list[dict],
    figures: list[dict],
    tables: list[dict],
    include_toc: bool = False,
    schemes: list[dict] | None = None,
    extra_tail: str = "",
) -> str:
    schemes = schemes or []
    primary = theme["primary_color"]
    is_two_col = theme.get("layout_mode", "2 колонки") == "2 колонки"

    valid_figs = set(range(1, len(figures) + 1))
    valid_schs = set(range(1, len(schemes) + 1))
    valid_tbls = set(range(1, len(tables) + 1))
    valid_eqs = {normalize_eq_label(b.get("eq_label", i + 1)) for i, b in enumerate([x for x in blocks if x["role"] == "Equation"])}
    valid_ref_count = len([b for b in blocks if b["role"] == "References"])
    valid_secs = collect_valid_sections(blocks)

    placed_figs, placed_schs, placed_tbls = set(), set(), set()
    out = [
        "#set text(hyphenate: true)",
        "#set par(justify: true, leading: 0.6em, first-line-indent: 0cm)",
    ]
    eq_counter = 1
    h1_num, h2_num, h3_num = 0, 0, 0

    def wrap_w(content: str, sticky: bool = False, above: str | None = None, below: str | None = None) -> str:
        if is_two_col:
            return content
        extra = ""
        if sticky:
            extra += ", sticky: true"
        if above is not None:
            extra += f", above: {above}"
        if below is not None:
            extra += f", below: {below}"
        return f"#block(width: 100%{extra})[#align(center)[#block(width: 14cm)[#align(left)[{content}]]]]"

    list_marker_re = re.compile(r"^(?:\d+[.)]|\(\d+\)|[a-zA-Z]\)|\([a-zA-Z]\)|[•●▪◦\-–—*])\s+")
    is_list_flags = [False] * len(blocks)
    prev_body_raw = ""
    for bi, blk in enumerate(blocks):
        if blk.get("role") == "Body text":
            r_txt = blk.get("raw_text", "").strip()
            has_marker = bool(list_marker_re.match(r_txt))
            after_colon_or_semi = prev_body_raw.endswith(":") or prev_body_raw.endswith(";")
            is_semi_item = after_colon_or_semi and (
                r_txt.endswith(";")
                or (r_txt[:1].islower())
                or (prev_body_raw.endswith(";") and r_txt.endswith("."))
            )
            is_list_flags[bi] = has_marker or is_semi_item
            prev_body_raw = r_txt
        elif blk.get("role") in ("H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)", "Equation"):
            prev_body_raw = ""

    fig_item_pat = (
        r"\d+(?:"
        r"\s*\([a-zA-Z](?:\s*(?:[-–—,&]|\band\b)\s*[a-zA-Z])*\)"
        r"|[a-zA-Z]\b(?:\s*[-–—]\s*[a-zA-Z]\b)?(?:\s*,\s*[a-zA-Z]\b(?:\s*[-–—]\s*[a-zA-Z]\b)?)*"
        r")?"
    )
    fig_mention_re = re.compile(
        rf"\b(?:Figures?|Figs?\.)\s+({fig_item_pat}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*[-–—]\s*){fig_item_pat})*)",
        re.IGNORECASE,
    )

    if include_toc:
        toc_block = '''
#heading(level: 1, outlined: false)[0. Contents]
#block(above: 4pt, below: 8pt, width: 100%)[
  #show outline.entry: it => {
    let is_h1 = it.level == 1
    let pad_left = (it.level - 1) * 1em
    link(it.element.location(), block(width: 100%, inset: (left: pad_left), above: if is_h1 { 6pt } else { 4pt }, below: 4pt)[
      #set text(size: 8.5pt, weight: if is_h1 { "bold" } else { "regular" }, hyphenate: false)
      #grid(
        columns: (auto, 1fr, auto),
        gutter: 4pt,
        align: (left + bottom, bottom, right + bottom),
        [#it.prefix()#if it.prefix() != none [ ]#it.body()],
        [#repeat[.]],
        [#it.page()]
      )
    ])
  }
  #outline(title: none, indent: 1em, depth: 3)
]'''
        out.append(wrap_w(toc_block))

    for b_idx, b in enumerate(blocks):
        role = b["role"]
        if role not in ("H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)", "Body text", "Equation"):
            continue
        txt = process_text_crossrefs(
            b["typst_text"], primary, valid_figs, valid_tbls, valid_eqs, valid_ref_count, valid_secs, valid_schs
        )
        if b.get("inline_maths"):
            txt = _inject_inline_maths(txt, b["inline_maths"])
        if b.get("footnotes"):
            txt = _inject_footnotes(
                txt, b["footnotes"], primary, valid_figs, valid_tbls, valid_eqs, valid_ref_count, valid_secs, valid_schs
            )

        if role in ("H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            clean_h = re.sub(r"^(?:#(?:strong|emph)\[)+\d+(?:\.\d+)*\.?\s*\]+\s*", "", txt.strip())
            clean_h = re.sub(r"^((?:#(?:strong|emph)\[)*)\d+(?:\.\d+)*\.?\s*", r"\1", clean_h).strip()
            if role == "H1 (Section)":
                h1_num += 1
                h2_num, h3_num = 0, 0
                out.append(wrap_w(f"#heading(level: 1)[{h1_num}. {clean_h}] <sec-{h1_num}>", sticky=True))
            elif role == "H2 (Subsection)":
                if h1_num == 0:
                    h1_num = 1
                h2_num += 1
                h3_num = 0
                sec_id = f"{h1_num}.{h2_num}"
                out.append(wrap_w(f"#heading(level: 2)[{sec_id}. {clean_h}] <sec-{sec_id}>", sticky=True))
            else:
                if h1_num == 0:
                    h1_num = 1
                if h2_num == 0:
                    h2_num = 1
                h3_num += 1
                sec_id = f"{h1_num}.{h2_num}.{h3_num}"
                out.append(wrap_w(f"#heading(level: 3)[{sec_id}. {clean_h}] <sec-{sec_id}>", sticky=True))
        elif role == "Body text":
            curr_raw = b.get("raw_text", "").strip()
            curr_is_list = is_list_flags[b_idx]
            prev_is_list = (b_idx > 0 and is_list_flags[b_idx - 1])
            prev_ends_colon = (
                b_idx > 0
                and blocks[b_idx - 1].get("role") == "Body text"
                and blocks[b_idx - 1].get("raw_text", "").strip().endswith(":")
            )
            next_is_list = (b_idx + 1 < len(blocks) and is_list_flags[b_idx + 1])

            tight_top = curr_is_list and (prev_is_list or prev_ends_colon)
            tight_bot = next_is_list and (curr_is_list or curr_raw.endswith(":"))

            if is_two_col:
                ab_sp = "0.6em" if tight_top else "5pt"
                bl_sp = "0.6em" if tight_bot else "5pt"
                out.append(f"#block(above: {ab_sp}, below: {bl_sp})[#h(0.5cm);{txt}]")
            else:
                outer_ab = "0.6em" if tight_top else None
                outer_bl = "0.6em" if tight_bot else None
                inner_ab = "0pt" if tight_top else "2pt"
                inner_bl = "0pt" if tight_bot else "2pt"
                out.append(
                    wrap_w(
                        f"#block(above: {inner_ab}, below: {inner_bl})[#h(0.5cm);{txt}]",
                        above=outer_ab,
                        below=outer_bl,
                    )
                )

            raw = b["raw_text"]
            long_tbls_now = []
            short_tbls_now = []
            figs_now = []
            schs_now = []

            for m in re.finditer(r"\bTables?\s+(\d+(?:\s*(?:[-–—,]|\band\b)\s*\d+)*)\b", raw, re.IGNORECASE):
                spec = re.sub(r"\band\b", ",", m.group(1), flags=re.IGNORECASE)
                for tn in expand_num_list(spec):
                    if tn in valid_tbls and tn not in placed_tbls:
                        placed_tbls.add(tn)
                        if _is_long_table(tables[tn - 1]) or tables[tn - 1].get("landscape", False):
                            long_tbls_now.append(tn)
                        else:
                            short_tbls_now.append(tn)

            for m in fig_mention_re.finditer(raw):
                spec = re.sub(r"\([^)]*\)", "", m.group(1))
                spec = re.sub(
                    r"(?<=\d)[a-zA-Z]+(?:\s*[-–—]\s*[a-zA-Z]+)?(?:\s*,\s*[a-zA-Z]+(?:\s*[-–—]\s*[a-zA-Z]+)?)*",
                    "",
                    spec,
                )
                spec = re.sub(r"\band\b", ",", spec, flags=re.IGNORECASE)
                for fn in expand_num_list(spec):
                    if fn in valid_figs and fn not in placed_figs:
                        placed_figs.add(fn)
                        figs_now.append(fn)

            for m in re.finditer(r"\b(?:Schemes?|Схем[аы]?)\s+(\d+(?:\s*(?:[-–—,]|\b(?:and|и)\b)\s*\d+)*)\b", raw, re.IGNORECASE):
                spec = re.sub(r"\b(?:and|и)\b", ",", m.group(1), flags=re.IGNORECASE)
                for sn in expand_num_list(spec):
                    if sn in valid_schs and sn not in placed_schs:
                        placed_schs.add(sn)
                        schs_now.append(sn)

            if long_tbls_now:
                has_non_land_long = False
                for tn in long_tbls_now:
                    if _is_long_table(tables[tn - 1]) and not tables[tn - 1].get("landscape", False):
                        has_non_land_long = True
                    out.append(render_typst_table(theme, tables[tn - 1], tn, is_two_col, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
                if has_non_land_long and (figs_now or schs_now or short_tbls_now):
                    out.append("#pagebreak(weak: true)")

            for fn in figs_now:
                out.append(render_typst_figure(figures[fn - 1], fn, is_two_col, primary, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
            for sn in schs_now:
                out.append(render_typst_scheme(schemes[sn - 1], sn, is_two_col, primary, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
            for tn in short_tbls_now:
                out.append(render_typst_table(theme, tables[tn - 1], tn, is_two_col, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))

        elif role == "Equation":
            eq_lbl = normalize_eq_label(b.get("eq_label", eq_counter))
            eq_id = eq_label_to_typst_id(eq_lbl)
            eq_mode = b.get("eq_mode", "latex")
            eq_full_w = bool(b.get("eq_full_width", False))
            eq_num_in_img = bool(b.get("eq_num_in_img", False))

            if eq_mode == "image":
                img_p = b.get("eq_img_path", "")
                default_eq_w = 8.0 if is_two_col else 12.0
                eq_w = float(b.get("eq_width_cm", default_eq_w))
                if img_p and os.path.exists(img_p):
                    eq_body = f'#image("{img_p}", width: {eq_w:.1f}cm)'
                else:
                    eq_body = f'#text(fill: red, weight: "bold")[[EQUATION ({escape_typst(eq_lbl)}) IMAGE MISSING]]'
            elif eq_mode == "text":
                eq_body = txt if txt.strip() else f'#text(fill: red, weight: "bold")[[EQUATION ({escape_typst(eq_lbl)}) MISSING]]'
            else:
                raw_ltx = clean_mathtype_latex(b.get("latex", ""))
                if raw_ltx:
                    raw_ltx = raw_ltx.replace(r"\rightleftharpoons", "⇌")
                    latex_src = raw_ltx.replace("\\", "\\\\").replace('"', '\\"')
                    eq_body = f'#mitex("{latex_src}")'
                else:
                    eq_body = f'#text(fill: red, weight: "bold")[[EQUATION ({escape_typst(eq_lbl)}) MISSING]]'

            if eq_mode != "image":
                eq_body_fit = f'''#layout(size => {{
      let content = [{eq_body}]
      let m = measure(content)
      if m.width > size.width and m.width > 0pt {{
        let k = (size.width / m.width) * 100%
        scale(x: k, y: k, reflow: true)[#content]
      }} else {{
        content
      }}
    }})'''
            else:
                eq_body_fit = eq_body

            lbl_tag = f" <{eq_id}>" if eq_lbl else ""
            if (eq_mode == "image" and eq_num_in_img) or not eq_lbl:
                eq_inner = f'''
#block(above: 5pt, below: 5pt, width: 100%)[
  #align(center)[{eq_body_fit}]
]{lbl_tag}'''
            else:
                eq_inner = f'''
#block(above: 5pt, below: 5pt, width: 100%)[
  #grid(
    columns: (1fr, auto),
    column-gutter: 6pt,
    align: (center + horizon, right + horizon),
    [{eq_body_fit}],
    [({escape_typst(eq_lbl)})]
  )
]{lbl_tag}'''


            if is_two_col and eq_full_w:
                out.append(f'#place(top, float: true, clearance: 10pt, scope: "parent")[{eq_inner}]')
            else:
                out.append(wrap_w(eq_inner))
            eq_counter += 1

    # Неразмещённые хвосты
    rem_tbls = sorted(valid_tbls - placed_tbls)
    rem_long_tbls = [tn for tn in rem_tbls if _is_long_table(tables[tn - 1]) or tables[tn - 1].get("landscape", False)]
    rem_short_tbls = [tn for tn in rem_tbls if not (_is_long_table(tables[tn - 1]) or tables[tn - 1].get("landscape", False))]

    has_rem_non_land_long = False
    for tn in rem_long_tbls:
        if _is_long_table(tables[tn - 1]) and not tables[tn - 1].get("landscape", False):
            has_rem_non_land_long = True
        out.append(render_typst_table(theme, tables[tn - 1], tn, is_two_col, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
    if has_rem_non_land_long and (valid_figs - placed_figs or valid_schs - placed_schs or rem_short_tbls):
        out.append("#pagebreak(weak: true)")

    for fn in sorted(valid_figs - placed_figs):
        out.append(render_typst_figure(figures[fn - 1], fn, is_two_col, primary, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
    for sn in sorted(valid_schs - placed_schs):
        out.append(render_typst_scheme(schemes[sn - 1], sn, is_two_col, primary, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))
    for tn in rem_short_tbls:
        out.append(render_typst_table(theme, tables[tn - 1], tn, is_two_col, valid_ref_count, valid_figs, valid_tbls, valid_eqs, valid_secs, valid_schs))

    if extra_tail:
        out.append(extra_tail)
    if not is_two_col:
        return "\n".join(out)

    items_array = ",\n    ".join(f"[{item}]" for item in out)
    is_hdg_array = ", ".join("true" if item.lstrip().startswith("#heading(") else "false" for item in out)
    return f'''#context {{
  let items = (
    {items_array}
  )
  let is_hdg = ({is_hdg_array})
  let n = items.len()
  let col_w = (page.width - 3cm - 14pt) / 2
  let last_targets = query(label("body-end"))

  let first_on_last = none
  let prev_spilled = false
  let split_idx = none

  if last_targets.len() > 0 {{
    let last_page = last_targets.first().location().page()
    let on_last = ()
    for i in range(n) {{
      let q_end = query(label("body-item-end-" + str(i)))
      if q_end.len() > 0 and q_end.first().location().page() == last_page {{
        on_last.push(i)
      }}
    }}
    if on_last.len() >= 1 {{
      let first_i = on_last.first()
      let q_first_start = query(label("body-item-" + str(first_i)))
      if q_first_start.len() > 0 and q_first_start.first().location().page() < last_page {{
        prev_spilled = true
      }} else {{
        first_on_last = first_i
      }}
    }}
    if prev_spilled and on_last.len() >= 2 {{
      let heights = ()
      let total_h = 0pt
      for idx in on_last {{
        let q_start = query(label("body-item-" + str(idx)))
        let q_end = query(label("body-item-end-" + str(idx)))
        let h = if q_start.len() > 0 and q_start.first().location().page() < last_page {{
          calc.max(0pt, q_end.first().location().position().y - 2.0cm)
        }} else {{
          measure(width: col_w, items.at(idx)).height + 5pt
        }}
        heights.push(h)
        total_h += h
      }}
      if total_h < 44cm {{
        let best_diff = total_h
        let acc = 0pt
        for k in range(1, on_last.len()) {{
          acc += heights.at(k - 1)
          let rem = total_h - acc
          if not is_hdg.at(on_last.at(k - 1)) and rem < 24.5cm {{
            let diff = calc.abs(total_h - 2 * acc)
            if diff < best_diff {{
              best_diff = diff
              split_idx = on_last.at(k)
            }}
          }}
        }}
      }}
    }}
  }}

  if not prev_spilled and first_on_last != none and first_on_last > 0 {{
    let prev_flow = ()
    for i in range(first_on_last) {{
      prev_flow.push([#metadata(i) #label("body-item-" + str(i)) #items.at(i) #metadata(i) #label("body-item-end-" + str(i))])
    }}
    let tail_flow = ()
    for i in range(first_on_last, n) {{
      tail_flow.push([#metadata(i) #label("body-item-" + str(i)) #items.at(i) #metadata(i) #label("body-item-end-" + str(i))])
    }}
    tail_flow.push([#metadata("end") #label("body-end")])

    let tail_h = measure(width: col_w, tail_flow.join()).height
    if tail_h < 44cm {{
      let target_h = calc.ceil(tail_h / 2 / 12pt) * 12pt + 6pt
      columns(2, gutter: 14pt, prev_flow.join())
      v(0pt, weak: true)
      block(height: target_h, width: 100%, columns(2, gutter: 14pt, tail_flow.join()))
    }} else {{
      let out_flow = prev_flow + tail_flow
      columns(2, gutter: 14pt, out_flow.join())
    }}
  }} else {{
    let out_flow = ()
    for i in range(n) {{
      if split_idx != none and i == split_idx {{
        out_flow.push(colbreak())
      }}
      out_flow.push([#metadata(i) #label("body-item-" + str(i)) #items.at(i) #metadata(i) #label("body-item-end-" + str(i))])
    }}
    out_flow.push([#metadata("end") #label("body-end")])
    columns(2, gutter: 14pt, out_flow.join())
  }}
}}'''


def render_typst_disclaimers_two_col(theme: dict, disclaimers: dict, authors: list[dict], inline_in_columns: bool = False) -> str:
    primary = theme["primary_color"]
    credit_pairs = aggregate_credit_from_authors(authors)
    credit_formatted = (
        "; ".join([f"*{escape_typst(name)}*: {escape_typst(roles_str)}" for name, roles_str in credit_pairs]) + "."
        if credit_pairs
        else "All authors contributed equally."
    )

    sections = [
        ("Supplementary materials", _render_rich_field_typst(disclaimers, "supplementary", apply_nbsp=True)),
        ("Data availability statement", _render_rich_field_typst(disclaimers, "data_availability", apply_nbsp=True)),
        ("Acknowledgments", _render_rich_field_typst(disclaimers, "acknowledgments", apply_nbsp=True)),
        ("Author contributions", credit_formatted),
        ("Conflict of interest", _render_rich_field_typst(disclaimers, "conflict_of_interest", apply_nbsp=True)),
        ("Additional information", _render_rich_field_typst(disclaimers, "additional_info", apply_nbsp=True)),
    ]

    add_photos_valid = [
        ph for ph in disclaimers.get("additional_photos", [])
        if ph.get("path") and os.path.exists(ph["path"])
    ]
    use_body_style = bool(disclaimers.get("additional_info_body_style", False))

    atoms = []
    for title, body in sections:
        is_add_info = (title == "Additional information")
        if not body.strip() and not (is_add_info and add_photos_valid):
            continue

        if is_add_info:
            joined_lines = ""
            if body.strip():
                safe_body = re.sub(r'(?:#"]"|\\\])\s*$', "", body.strip("\r\n"))
                raw_lines = safe_body.split("\\\n")
                while raw_lines and not raw_lines[0].strip():
                    raw_lines.pop(0)
                while raw_lines and not raw_lines[-1].strip():
                    raw_lines.pop()
                fmt_lines = []
                for ln in raw_lines:
                    clean_ln = re.sub(r'(?:#"]"|\\\])\s*$', "", ln.rstrip())
                    opens = len(re.findall(r"(?<!\\)\[", clean_ln))
                    closes = len(re.findall(r"(?<!\\)\]", clean_ln))
                    if closes > opens:
                        for _ in range(closes - opens):
                            clean_ln = re.sub(r"(?<!\\)\](?=[^\]]*$)", "", clean_ln, count=1)
                    elif opens > closes:
                        clean_ln += "]" * (opens - closes)

                    if not clean_ln.strip():
                        fmt_lines.append("")
                    else:
                        m_indent = re.match(r"^([ \t]+)", clean_ln)
                        if m_indent:
                            indent_str = m_indent.group(1).replace("\t", "    ")
                            indent_em = round(len(indent_str) * 0.45, 2)
                            fmt_lines.append(f"#h({indent_em}em){clean_ln.lstrip(' \t')}")
                        else:
                            fmt_lines.append(clean_ln)
                joined_lines = " \\\n".join(fmt_lines)

            txt_size = "9.5pt" if use_body_style else "7pt"
            txt_lead = "0.6em" if use_body_style else "0.5em"

            inner_parts = []
            if joined_lines:
                inner_parts.append(
                    f'#align(left)[#par(justify: true, leading: {txt_lead}, first-line-indent: 0cm)[#text(size: {txt_size}, hyphenate: true)[{joined_lines}]]]'
                )

            if add_photos_valid:
                bare_row: list[str] = []

                def _flush_bare_row():
                    if bare_row:
                        inner_parts.append(
                            f'#align(left)[#par(justify: false, leading: 0.4em)[{"#h(6pt)".join(bare_row)}]]'
                        )
                        bare_row.clear()

                for ph in add_photos_valid:
                    ph_path = ph["path"]
                    ph_w = float(ph.get("width_cm", 2.5))
                    ph_txt_raw = str(ph.get("text", "")).strip()
                    img_box = f'#box(clip: true, radius: 2pt)[#image("{ph_path}", width: {ph_w:.1f}cm)]'
                    if ph_txt_raw:
                        _flush_bare_row()
                        ph_txt_typ = " \\\n".join(
                            bind_units_nbsp(escape_typst(ln)) for ln in ph_txt_raw.splitlines()
                        )
                        inner_parts.append(
                            f'''#block(width: 100%, above: 4pt, below: 4pt, breakable: false)[
  #grid(
    columns: (auto, 1fr),
    column-gutter: 7pt,
    align: (left + top, left + top),
    [{img_box}],
    [#align(left)[#par(justify: true, leading: {txt_lead}, first-line-indent: 0cm)[#text(size: {txt_size}, hyphenate: true)[{ph_txt_typ}]]]]
  )
]'''
                        )
                    else:
                        bare_row.append(img_box)
                _flush_bare_row()

            body_block_typ = "\n  ".join(inner_parts)
        else:
            lines = [ln.strip() for ln in body.split("\\\n") if ln.strip()]
            if not lines:
                lines = [body.strip()]
            joined_lines = " \\\n".join(lines)
            body_block_typ = (
                f'#align(left)[#par(justify: true, leading: 0.5em, first-line-indent: 0cm)[#text(size: 7pt, hyphenate: true)[{joined_lines}]]]'
            )

        atoms.append(
            f'''block(width: 100%, above: 2pt, below: 10pt)[
  #set par(spacing: 5pt)
  #show heading.where(level: 1): it => align(right)[#text(size: 9.5pt, weight: "bold", fill: rgb("{primary}"), hyphenate: false)[#it.body]]
  #heading(level: 1, outlined: false, bookmarked: true)[{title}]
  {body_block_typ}
]'''
        )


    if not atoms:
        return ""

    items_array = ",\n    ".join(atoms)
    return f'''
#v(0.25cm)
#context {{
  let items = (
    {items_array}
  )
  let n = items.len()
  let col_w = (page.width - 3cm - 14pt) / 2
  let last_targets = query(label("disc-item-" + str(n - 1)))

  let split_idx = none
  if last_targets.len() > 0 {{
    let last_page = last_targets.first().location().page()
    let on_last = ()
    for i in range(n) {{
      let q = query(label("disc-item-" + str(i)))
      if q.len() > 0 and q.first().location().page() == last_page {{
        on_last.push(i)
      }}
    }}
    if on_last.len() >= 2 {{
      let heights = ()
      let total_h = 0pt
      for idx in on_last {{
        let h = measure(width: col_w, items.at(idx)).height + 12pt
        heights.push(h)
        total_h += h
      }}
      let best_diff = total_h
      let acc = 0pt
      for k in range(1, on_last.len()) {{
        acc += heights.at(k - 1)
        let diff = calc.abs(total_h - 2 * acc)
        if diff < best_diff {{
          best_diff = diff
          split_idx = on_last.at(k)
        }}
      }}
    }}
  }}

  let out_flow = ()
  for i in range(n) {{
    if split_idx != none and i == split_idx {{
      out_flow.push(colbreak())
    }}
    out_flow.push([#items.at(i) #label("disc-item-" + str(i))])
  }}
  columns(2, gutter: 14pt, out_flow.join())
}}
'''


def render_typst_references_two_col(theme: dict, blocks: list[dict]) -> str:
    primary = theme["primary_color"]
    ref_blocks = [b for b in blocks if b["role"] == "References"]
    if not ref_blocks:
        return ""
    refs = [b["typst_text"] for b in ref_blocks]

    ref_items_typst = []
    doi_tail_pattern = re.compile(
        r"""(?:\s*[.,;]\s*|\s+)"""
        r"""(?:doi\s*:\s*)?"""
        r"""(?:#link\("https?://(?:dx\.)?doi\.org/([^"]+)"\)\[[^\]]+\]|"""
        r"""(?:https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/[^\s\]]+))"""
        r"""\s*\.?\s*$""",
        re.IGNORECASE,
    )

    for idx, r in enumerate(refs, start=1):
        cleaned = re.sub(r"^\\\[\d+\\\]\s*", "", r).strip()
        cleaned = cleaned.replace("__", "").replace("**", "")
        cleaned = cleaned.replace("~", " ").replace("\u00a0", " ")
        cleaned = re.sub(r"\s+\\\s+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        m = doi_tail_pattern.search(cleaned)
        if m:
            raw_doi = (m.group(1) or m.group(2) or "").strip()
            clean_doi = raw_doi.replace("\\", "").rstrip(".").strip()
            body = cleaned[:m.start()].rstrip(" .,;")
            formatted_ref = f'{body}. #link("https://doi.org/{clean_doi}")[doi:{escape_typst(clean_doi)}]'
        else:
            body = cleaned.rstrip(" .,;")
            formatted_ref = body if body.endswith(")") else f"{body}."

        is_uncited = bool(ref_blocks[idx - 1].get("ref_uncited", False))
        uncited_style = ', fill: rgb("#FEF08A"), inset: 3pt, radius: 2pt' if is_uncited else ""
        ref_items_typst.append(
            f'[#block(width: 100%, above: 4.5pt, below: 4.5pt{uncited_style})[#grid(columns: (num_w, 1fr), column-gutter: 4pt, align: (right + top, left + top), [\\[{idx}\\]], [#par(justify: true, leading: 0.48em)[{formatted_ref}]])] <ref-{idx}>]'
        )

    items_array = ",\n    ".join(ref_items_typst)
    return f'''
#v(0.1cm)
#heading(level: 1, outlined: true, bookmarked: true)[References]
#v(0.1cm)

#context {{
  set text(size: 8pt, hyphenate: false)
  set par(justify: true, leading: 0.48em)
  let num_w = measure([\\[{len(refs)}\\]]).width
  let col_w = (page.width - 3cm - 14pt) / 2
  let items = (
    {items_array}
  )
  let n = items.len()
  let last_targets = query(label("ref-" + str(n)))

  let split_idx = none
  if last_targets.len() > 0 {{
    let last_page = last_targets.first().location().page()
    let on_last = ()
    for i in range(n) {{
      let q = query(label("ref-" + str(i + 1)))
      if q.len() > 0 and q.first().location().page() == last_page {{
        on_last.push(i)
      }}
    }}
    if on_last.len() >= 2 {{
      let q_first = query(label("ref-" + str(on_last.first() + 1)))
      let start_y = if q_first.len() > 0 {{ q_first.first().location().position().y }} else {{ 2.0cm }}
      let avail_h = page.height - 1.9cm - start_y
      let heights = ()
      let total_h = 0pt
      for idx in on_last {{
        let h = measure(width: col_w, items.at(idx)).height + 4.5pt
        heights.push(h)
        total_h += h
      }}
      if total_h <= avail_h {{
        let best_diff = total_h
        let acc = 0pt
        for k in range(1, on_last.len()) {{
          acc += heights.at(k - 1)
          let diff = calc.abs(total_h - 2 * acc)
          if diff < best_diff {{
            best_diff = diff
            split_idx = on_last.at(k)
          }}
        }}
      }}
    }}
  }}

  let out = ()
  for i in range(n) {{
    if split_idx != none and i == split_idx {{
      out.push(colbreak())
    }}
    out.push(items.at(i))
  }}
  columns(2, gutter: 14pt, out.join())
}}
'''

def render_typst_recommendations_block(
    theme: dict,
    recommendations: list[dict],
    valid_ref_count: int,
) -> str:
    """Рендерит блок CTA Recommendations в двухколоночном формате после списка литературы."""
    if not recommendations:
        return ""
    primary = theme.get("primary_color", "#6B1D1D")
    hdr_col = theme.get("header_text_color", primary)
    bg_tint = theme.get("bg_tint_color", "#F7EFEF")

    banner_path = resolve_asset("assets/Recommendations.png", "assets/recommendations.png")
    if banner_path:
        header_inner = f'#align(center)[#image("{banner_path}", width: 100%)]'
    else:
        header_inner = (
            f'#align(center)[#text(size: 10.5pt, weight: "bold", fill: rgb("{primary}"))[CTA RECOMMENDATIONS]]'
        )

    header_block = f'''#block(
  width: 100%,
  sticky: true,
  fill: rgb("{bg_tint}"),
  stroke: (top: 1.5pt + rgb("{primary}"), bottom: 1.0pt + rgb("{primary}"), rest: 0.45pt + rgb("{hdr_col}")),
  radius: 3pt,
  inset: (x: 6pt, y: 5pt),
  above: 0pt,
  below: 5pt,
)[{header_inner}]'''

    oa_icon_path = resolve_asset("assets/oa_icon.png", "assets/oa.png")
    oa_badge_typ = (
        f'#box(baseline: 15%)[#image("{oa_icon_path}", height: 0.28cm)]'
        if oa_icon_path
        else '#box(fill: rgb("#F68212"), radius: 2pt, inset: (x: 3pt, y: 1pt))[#text(size: 5.8pt, weight: "bold", fill: white)[OA]]'
    )

    cards_typ = []
    for idx, rec in enumerate(recommendations, start=1):
        title_esc = escape_typst(str(rec.get("title", "")).strip())
        authors_esc = escape_typst(str(rec.get("authors", "")).strip())
        venue_esc = escape_typst(str(rec.get("venue", "")).strip())
        publisher_esc = escape_typst(str(rec.get("publisher", "")).strip())
        doi_clean = str(rec.get("doi", "")).replace("https://doi.org/", "").strip()
        doi_esc = escape_typst(doi_clean)
        is_oa = bool(rec.get("is_oa", False))

        title_part = (
            f'#link("https://doi.org/{doi_clean}")[#text(size: 7.8pt, weight: "bold", fill: rgb("#1f2937"))[{title_esc}]]'
            if doi_clean
            else f'#text(size: 7.8pt, weight: "bold", fill: rgb("#1f2937"))[{title_esc}]'
        )
        oa_part = f" {oa_badge_typ}" if is_oa else ""

        venue_line = venue_esc
        if publisher_esc and publisher_esc.lower() not in venue_esc.lower():
            venue_line = f"{venue_esc} ({publisher_esc})" if venue_esc else publisher_esc

        doi_part = (
            f'#link("https://doi.org/{doi_clean}")[#text(size: 6.7pt, fill: rgb("{hdr_col}"))[doi:{doi_esc}]]'
            if doi_clean
            else ""
        )

        conn_nums = [n for n in (rec.get("connected_refs") or []) if isinstance(n, int)]
        if conn_nums:
            conn_links = []
            for n in conn_nums:
                if 1 <= n <= valid_ref_count:
                    conn_links.append(f'#link(<ref-{n}>)[#text(fill: rgb("{primary}"), weight: "bold")[{n}]]')
                else:
                    conn_links.append(f'#text(fill: rgb("{primary}"), weight: "bold")[{n}]')
            conn_inner = ", ".join(conn_links)
            conn_line = (
                f'#v(2.5pt)#box(fill: rgb("{bg_tint}"), stroke: 0.35pt + rgb("{hdr_col}"), radius: 2.5pt, inset: (x: 4pt, y: 1.5pt))['
                f'#text(size: 6.3pt, fill: rgb("{primary}"))[Connected via References \\[{conn_inner}\\]]]'
            )
        else:
            conn_line = ""

        cards_typ.append(
            f'''#block(
  width: 100%,
  breakable: false,
  fill: white,
  stroke: (left: 2pt + rgb("{primary}"), rest: 0.4pt + rgb("#dcdcdc")),
  radius: (right: 3pt),
  inset: (x: 5.5pt, y: 4.5pt),
  above: 3.5pt,
  below: 3.5pt,
)[
  #set par(justify: false, leading: 0.42em)
  #grid(
    columns: (auto, 1fr),
    column-gutter: 4.5pt,
    align: (left + top, left + top),
    [#box(fill: rgb("{primary}"), radius: 2pt, inset: (x: 3.5pt, y: 1.2pt))[#text(size: 6.4pt, weight: "bold", fill: white)[{idx}]]],
    [
      {title_part}{oa_part}
      {f'#v(1.5pt)#text(size: 6.9pt, fill: rgb("#4b5563"))[{authors_esc}]' if authors_esc else ''}
      {f'#v(1.5pt)#text(size: 6.7pt, fill: rgb("#374151"))[{venue_line}]' if venue_line else ''}
      {f'#v(1pt){doi_part}' if doi_part else ''}
      {conn_line}
    ]
  )
]'''
        )

    footer_block = f'''#block(
  width: 100%,
  fill: rgb("{bg_tint}"),
  stroke: 0.4pt + rgb("{hdr_col}"),
  radius: 3pt,
  inset: (x: 6pt, y: 4pt),
  above: 4pt,
  below: 0pt,
)[
  #set par(justify: false, leading: 0.4em)
  #align(center)[
    #text(size: 6.5pt, fill: rgb("{hdr_col}"))[
      Explore more connected research at #link("https://chimicatechnoacta.ru")[chimicatechnoacta.ru] • Recommendations generated automatically based on the reference list of the article
    ]
  ]
]'''

    flow_content = "\n".join([header_block] + cards_typ + [footer_block])
    return f'''
#page(
  paper: "a4",
  margin: (top: 1.8cm, bottom: 1.8cm, left: 1.5cm, right: 1.5cm),
  header: none,
  footer: context {{
    set text(size: 7.5pt, fill: rgb("{hdr_col}"), hyphenate: false)
    grid(
      columns: (1fr, auto),
      align: (left, right),
      [CTA Recommendations · Additional information],
      [#link("https://chimicatechnoacta.ru")[chimicatechnoacta.ru]]
    )
  }},
)[
  #columns(2, gutter: 14pt)[
{flow_content}
  ]
]
'''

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


_AQ_MARK_RE = re.compile(r'#aq_mark\(\[(.*?)\],\s*"((?:\\.|[^"\\])*)"\);?', re.DOTALL)


def collect_manual_aqs_from_session() -> list[dict]:
    """Собирает все ручные комментарии #aq_mark напрямую из session_state (сразу после 'Применить' на вкладке 7)."""
    sources: list[tuple[str, str]] = []
    m = st.session_state.meta
    sources.append(("Title", str(m.get("title_typst", ""))))
    fm = st.session_state.front_matter
    for k, lbl in (("abstract", "Abstract"), ("keywords", "Keywords"), ("funding", "Funding")):
        sources.append((lbl, str(fm.get(f"{k}_typst", ""))))
    for i, t in enumerate(fm.get("key_findings_typst", [])):
        sources.append((f"Key finding {i + 1}", str(t)))
    for b in st.session_state.parsed_blocks:
        sources.append((f"{b.get('role', 'Block')} #{b.get('id', '')}", str(b.get("typst_text", ""))))
    for i, f in enumerate(st.session_state.figures):
        sources.append((f"Fig. {i + 1}", str(f.get("caption_typst", ""))))
    for i, s in enumerate(st.session_state.schemes):
        sources.append((f"Scheme {i + 1}", str(s.get("caption_typst", ""))))
    for i, t in enumerate(st.session_state.tables):
        sources.append((f"Table {i + 1}", str(t.get("caption_typst", ""))))
        sources.append((f"Table {i + 1} fn", str(t.get("footnote_typst", ""))))
        for row in t.get("rows", []):
            for cell in row:
                sources.append((f"Table {i + 1}", str(cell)))
    d = st.session_state.disclaimers
    for k in ("supplementary", "data_availability", "acknowledgments", "conflict_of_interest", "additional_info"):
        sources.append((k, str(d.get(f"{k}_typst", ""))))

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
    - в конце: общие замечания без привязки к конкретному месту.
    """
    unified: list[dict] = []

    # 1. Обязательное AQ1 — прикреплено к строке авторов на стр. 1
    unified.append({
        "aq_num": 1,
        "kind": "mandatory_authors",
        "location": "Authors (p. 1)",
        "anchor": "aq-authors",
        "text": "Please carefully verify the spelling of all author names, affiliations, and ORCID iDs.",
        "snippet": "",
    })

    # 2. Собираем события с их точными координатами в article_typ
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

    # 3. Сортируем все локализованные замечания строго по порядку чтения статьи
    events.sort(key=lambda e: e["pos"])

    # Присваиваем сквозные номера AQ2, AQ3, ...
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

    # 4. Применяем вставки в article_typ с конца к началу (чтобы не сбить индексы)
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

    # 5. Добавляем нелокализованные авто-замечания и дополнительные общие заметки в конец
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

def render_typst_proof_cover_sheet(
    theme: dict,
    meta: dict,
    authors: list[dict],
    unified_aqs: list[dict],
) -> str:
    """Генерирует вводные страницы Author Proof с единой сквозной нумерацией AQ в порядке чтения."""
    primary = theme["primary_color"]
    hdr_col = theme.get("header_text_color", primary)
    bg_tint = theme["bg_tint_color"]

    logo_path = resolve_asset("assets/logo_cta.png", "assets/logo.png")
    logo_el = (
        f'#image("{logo_path}", height: 1.0cm)'
        if logo_path
        else f'#text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Chimica Techno Acta]'
    )

    title_typ = _render_rich_field_typst(meta, "title", apply_nbsp=False) or escape_typst("Title")
    author_names = ", ".join(
        escape_typst(format_author_display_name(a))
        for a in authors
        if format_author_display_name(a)
    )
    clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
    today_str = escape_typst(format_display_date(datetime.date.today().isoformat()))

    resp_box = (
        '#box(width: 100%, height: 1.35cm, stroke: 0.5pt + rgb("#CCCCCC"), radius: 3pt, inset: 4pt)['
        '#v(0.35cm)#line(length: 100%, stroke: (paint: rgb("#DDDDDD"), thickness: 0.5pt, dash: "dotted"))'
        '#v(0.35cm)#line(length: 100%, stroke: (paint: rgb("#DDDDDD"), thickness: 0.5pt, dash: "dotted"))]'
    )

    rows_typ = []
    for item in unified_aqs:
        n = item["aq_num"]
        anc = item.get("anchor", "")
        txt_esc = escape_typst(item.get("text", ""))
        snip = item.get("snippet", "")
        if snip:
            snip_esc = escape_typst(snip[:110] + ("…" if len(snip) > 110 else ""))
            details_cell = f'[{txt_esc} \\ #text(size: 7.5pt, fill: rgb("#555555"))[#emph[Context: "{snip_esc}"]]]'
        else:
            details_cell = f'[{txt_esc}]'

        if item.get("location") == "dynamic_page" and anc:
            loc_cell = (
                f'[#link(<{anc}>)[#context {{ let q = query(<{anc}>); '
                f'if q.len() > 0 {{ "p. " + str(counter(page).at(q.first().location()).first()) }} else {{ "Text" }} }}]]'
            )
        elif anc:
            loc_cell = f'[#link(<{anc}>)[{escape_typst(item.get("location", "General"))}]]'
        else:
            loc_cell = f'[{escape_typst(item.get("location", "General"))}]'

        if anc:
            id_cell = f'[#link(<{anc}>)[#text(fill: rgb("{primary}"), weight: "bold")[AQ{n}]] <aq-row-{n}>]'
        else:
            id_cell = f'[#text(fill: rgb("{primary}"), weight: "bold")[AQ{n}] <aq-row-{n}>]'

        rows_typ.append(f'{id_cell}, {loc_cell}, {details_cell}, [{resp_box}]')

    if not rows_typ:
        rows_typ.append(
            f'[—], [—], [No specific queries were raised. Please review the entire proof carefully for accuracy.], [{resp_box}]'
        )

    table_rows_str = ",\n    ".join(rows_typ)

    return f'''
#page(
  header: none,
  footer: context {{
    set text(size: 8pt, fill: rgb("{hdr_col}"))
    align(center)[Author Proof Sheet — Page #counter(page).display("i")]
  }},
)[
  #set par.line(numbering: none)
  #block(width: 100%, fill: rgb("{primary}"), inset: (x: 12pt, y: 8pt), radius: 4pt)[
    #grid(
      columns: (auto, 1fr),
      align: (left + horizon, right + horizon),
      [#box(fill: white, inset: 4pt, radius: 3pt)[{logo_el}]],
      [#text(size: 13pt, weight: "bold", fill: white)[AUTHOR PROOF · FOR REVIEW ONLY] \\ #text(size: 8pt, fill: rgb("{bg_tint}"))[Please check all queries below and return your corrections with page and line numbers.]]
    )
  ]
  #v(0.3cm)
  #block(width: 100%, fill: rgb("{bg_tint}"), stroke: (left: 3pt + rgb("{primary}")), inset: 10pt, radius: (right: 4pt))[
    #set par(justify: false, leading: 0.45em)
    #text(size: 10.5pt, weight: "bold", fill: rgb("{primary}"))[{title_typ}] \\
    #v(0.12cm)
    #text(size: 8.5pt)[*Authors:* {author_names}] \\
    #text(size: 8pt, fill: rgb("#444444"))[*DOI:* {escape_typst(clean_doi)}  •  *Proof generated:* {today_str}]
  ]
  #v(0.35cm)
  #text(size: 11pt, weight: "bold", fill: rgb("{primary}"))[Author Queries (AQ)] <aq-table>
  #v(-0.18cm)
  #line(length: 100%, stroke: 1.2pt + rgb("{primary}"))
  #v(0.15cm)
  #set text(size: 8.5pt, hyphenate: false)
  #set par(justify: false, leading: 0.45em)
  #table(
    columns: (1.25cm, 1.9cm, 1fr, 5.2cm),
    align: left + top,
    stroke: 0.5pt + rgb("#D8D8D8"),
    fill: (x, y) => if y == 0 {{ rgb("{bg_tint}") }} else {{ none }},
    inset: (x: 5pt, y: 5pt),
    table.hline(stroke: 1.2pt + rgb("{primary}")),
    [*Query*], [*Location*], [*Details*], [*Author Response*],
    table.hline(stroke: 0.8pt + rgb("{primary}")),
    {table_rows_str},
    table.hline(stroke: 1.2pt + rgb("{primary}")),
  )
]
#counter(page).update(1)
#set par.line(numbering: n => text(size: 6.5pt, fill: rgb("{hdr_col}"))[#n], number-clearance: 6pt)
'''


def build_typst_document(
    theme, meta, front_matter, authors, affiliations_df, blocks, figures, tables, disclaimers,
    schemes=None, proof_mode: bool = False, proof_auto_queries: list[str] | None = None,
    proof_general_notes: str = "", recommendations: list[dict] | None = None,
) -> str:
    qr_bytes = generate_qr_code(meta["doi"])
    os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)
    qr_path = os.path.join(TEMP_ASSETS_DIR, "qr_current.png").replace("\\", "/")
    with open(qr_path, "wb") as f:
        f.write(qr_bytes)

    has_display_eqs = any(b["role"] == "Equation" and b.get("eq_mode", "latex") == "latex" and str(b.get("latex", "")).strip() for b in blocks)
    has_inline_eqs = any(any(str(im.get("latex", "")).strip() for im in b.get("inline_maths", [])) for b in blocks)
    has_table_eqs = any("#mi(" in str(c) for t in tables for r in t.get("rows", []) for c in r)
    has_cap_eqs = any(
        any(str(im.get("latex", "")).strip() for im in item.get("inline_maths", []))
        for item in (figures + (schemes or []) + tables)
    )
    has_front_eqs = any(
        any(str(im.get("latex", "")).strip() for im in lst)
        for lst in (
            meta.get("title_inline_maths", []),
            front_matter.get("abstract_inline_maths", []),
            front_matter.get("keywords_inline_maths", []),
            front_matter.get("key_findings_inline_maths", []),
        )
    )
    has_eqs = has_display_eqs or has_inline_eqs or has_table_eqs or has_cap_eqs or has_front_eqs

    affiliations_list = affiliations_df.to_dict(orient="records") if isinstance(affiliations_df, pd.DataFrame) else affiliations_df

    article_parts = [
        render_typst_page1_header(theme, meta),
        render_typst_badges_and_qr(meta, qr_path),
        render_typst_title_and_authors(theme, meta, authors, affiliations_list),
        render_typst_page1_asymmetric_grid(theme, meta, front_matter),
        render_typst_body_and_headings(
            theme,
            blocks,
            figures,
            tables,
            include_toc=bool(meta.get("include_toc", False)),
            schemes=schemes,
        ),
        render_typst_disclaimers_two_col(theme, disclaimers, authors),
        render_typst_references_two_col(theme, blocks),
        '#metadata("article-end") <article-end>',
        (
            render_typst_recommendations_block(
                theme,
                recommendations,
                len([b for b in blocks if b["role"] == "References"]),
            )
            if (recommendations and not proof_mode)
            else ""
        ),
    ]

    parts = [
        render_typst_page_setup(
            theme, meta, has_equations=has_eqs, authors=authors, front_matter=front_matter, proof_mode=proof_mode
        )
    ]
    article_joined = "\n".join(article_parts)
    if proof_mode:
        article_joined, unified_aqs = build_unified_ordered_aqs(
            article_joined, proof_auto_queries or [], proof_general_notes
        )
        parts.append(render_typst_proof_cover_sheet(theme, meta, authors, unified_aqs))
    parts.append(article_joined)

    raw_doc = "\n".join(parts)
    raw_doc = raw_doc.replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\\\s*\n\s*(?=\n|#v\()", "\n", raw_doc)


def _balance_typst_delimiters(src: str) -> str:
    fixed_lines = []
    for line in src.splitlines():
        line = re.sub(r"\[\s*\*\*\s*\]", "[]", line)
        line = re.sub(r"#(strong|emph)\[(#(?:sub|super)\(\"[^\"]*\"\);?)", r"\2#\1[", line)
        unescaped_stars = [m.start() for m in re.finditer(r"(?<!\\)\*", line)]
        if len(unescaped_stars) % 2 == 1:
            pos = unescaped_stars[-1]
            line = line[:pos] + r"\*" + line[pos + 1 :]
        if not line.rstrip().endswith("\\"):
            opens = len(re.findall(r"(?<!\\)\[", line))
            closes = len(re.findall(r"(?<!\\)\]", line))
            if opens > closes:
                line = line + ("]" * (opens - closes))
            elif closes > opens:
                diff = closes - opens
                for _ in range(diff):
                    line = re.sub(r"(?<!\\)\](?=[^\]]*$)", "", line, count=1)
        fixed_lines.append(line)
    return "\n".join(fixed_lines)


def sanitize_typst_source(src: str) -> str:
    src = src.replace("\u200b", "").replace("\ufeff", "")
    src = re.sub(r"\\\s*\n\s*(?=\n|#v\()", "\n", src)
    src = re.sub(r'(#(?:sub|super)\("[^"]*"\))(?!;)', r'\1;', src)
    src = re.sub(r'#super\("[-–—](\d+)"\)', r'#super("−\1")', src)

    src = re.sub(r'#(strong|emph)\[(#(?:sub|super)\("[^"]*"\);?)', r'\2#\1[', src)
    src = re.sub(r'\[\s*\*\*\s*\]', '[]', src)
    src = src.replace(r"\[", '#"["').replace(r"\]", '#"]"')
    src = re.sub(r"\](?=\()", "];", src)

    # Защищаем блоки LaTeX-формул перед конвертацией оставшихся Unicode-индексов
    math_stash: list[str] = []

    def _fix_mitex_symbols(m):
        s = m.group(0)
        s = s.replace(r"\\left\\langle", "⟨").replace(r"\\right\\rangle", "⟩")
        s = s.replace(r"\\langle", "⟨").replace(r"\\rangle", "⟩")
        s = s.replace(r"\\rightleftharpoons", "⇌")
        idx = len(math_stash)
        math_stash.append(s)
        return f"\x00MITEX{idx}\x00"

    src = re.sub(r'#(?:mitex|mi)\("(?:\\.|[^"\\])*"\)', _fix_mitex_symbols, src)
    src = convert_unicode_scripts_to_typst(src)
    for idx, m_code in enumerate(math_stash):
        src = src.replace(f"\x00MITEX{idx}\x00", m_code)

    def _check_img(m):
        full_call, img_path = m.group(0), m.group(1)
        abs_p = os.path.join(BASE_DIR, img_path) if not os.path.isabs(img_path) else img_path
        if not os.path.exists(abs_p) or os.path.getsize(abs_p) == 0:
            return '#box(stroke: 0.5pt, inset: 3pt)[IMG]'
        if not abs_p.lower().endswith(".svg"):
            try:
                with Image.open(abs_p) as im:
                    im.verify()
            except Exception:
                return '#box(stroke: 0.5pt, inset: 3pt)[IMG]'
        return full_call

    return re.sub(r'#image\("([^"]+)"[^)]*\)', _check_img, src)


def compile_typst_to_pdf(typst_source: str, font_dir: str = "fonts") -> bytes:
    clean_source = sanitize_typst_source(typst_source)
    build_file = os.path.join(BASE_DIR, "_temp_build.typ")
    with open(build_file, "w", encoding="utf-8") as f:
        f.write(clean_source)
    abs_font_dir = os.path.join(BASE_DIR, font_dir)
    font_paths = [abs_font_dir] if os.path.isdir(abs_font_dir) else []
    pdf_bytes = typst.compile(build_file, root=BASE_DIR, font_paths=font_paths)
    if HAS_PYMUPDF:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        if "CTALANDSCAPEMARKER" in clean_source:
            for page in doc:
                if "CTALANDSCAPEMARKER" in page.get_text("text"):
                    page.set_rotation(90)
        pdf_bytes = doc.tobytes(garbage=4, deflate=True)
        doc.close()
    return pdf_bytes

def diagnose_typst_syntax_error(typst_source: str, raw_exc: Exception) -> str:
    """Извлекает точную строку и контекст ошибки из исключения Typst + проверяет баланс скобок."""
    err_full = str(raw_exc)
    lines = typst_source.splitlines()

    m_loc = re.search(r"_temp_build\.typ:(\d+):(\d+)", err_full)
    if m_loc:
        err_line = int(m_loc.group(1))
        err_col = int(m_loc.group(2))
        lo = max(1, err_line - 3)
        hi = min(len(lines), err_line + 3)
        snippet = "\n".join(
            f"{'>>>' if ln == err_line else '   '} {ln:4d} | {lines[ln - 1]}"
            for ln in range(lo, hi + 1)
        )
        return (
            f"Ошибка компиляции Typst в строке {err_line}, столбец {err_col}:\n"
            f"{err_full.strip()}\n\n"
            f"Контекст в сгенерированном коде Typst:\n{snippet}"
        )

    pairs = {"[": "]", "(": ")", "{": "}"}
    closing_to_open = {v: k for k, v in pairs.items()}
    stack: list[tuple[str, int, int, str]] = []
    in_string = False
    escape_next = False

    for line_no, line_txt in enumerate(lines, start=1):
        for col_no, ch in enumerate(line_txt, start=1):
            if escape_next:
                escape_next = False
                continue
            if ch == "\\":
                escape_next = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue

            if ch in pairs:
                stack.append((ch, line_no, col_no, line_txt))
            elif ch in closing_to_open:
                expected_open = closing_to_open[ch]
                # Одиночная ')' в обычном тексте (например '1)' или 'a)') внутри блока '[...]' допустима в Typst
                if ch == ")" and (not stack or stack[-1][0] != "("):
                    continue
                if not stack:
                    lo = max(1, line_no - 2)
                    hi = min(len(lines), line_no + 2)
                    snippet = "\n".join(
                        f"{'>>>' if ln == line_no else '   '} {ln:4d} | {lines[ln - 1]}"
                        for ln in range(lo, hi + 1)
                    )
                    return (
                        f"Лишняя закрывающая скобка '{ch}' в строке {line_no}, столбец {col_no}:\n\n"
                        f"{snippet}"
                    )
                top_ch, top_ln, top_col, _ = stack.pop()
                if top_ch != expected_open:
                    lo = max(1, min(top_ln, line_no) - 2)
                    hi = min(len(lines), max(top_ln, line_no) + 2)
                    snippet = "\n".join(
                        f"{'>>>' if ln in (top_ln, line_no) else '   '} {ln:4d} | {lines[ln - 1]}"
                        for ln in range(lo, hi + 1)
                    )
                    return (
                        f"Исходная ошибка Typst:\n{err_full}\n\n"
                        f"Несовпадение скобок: '{top_ch}' (строка {top_ln}, стлб. {top_col}) "
                        f"закрывается скобкой '{ch}' (строка {line_no}, стлб. {col_no}):\n\n"
                        f"{snippet}"
                    )

    if in_string:
        return f"Незакрытая кавычка '\"' в коде Typst.\nИсходная ошибка: {err_full}"

    if stack:
        unclosed_ch, u_ln, u_col, _ = stack[-1]
        lo = max(1, u_ln - 2)
        hi = min(len(lines), u_ln + 3)
        snippet = "\n".join(
            f"{'>>>' if ln == u_ln else '   '} {ln:4d} | {lines[ln - 1]}"
            for ln in range(lo, hi + 1)
        )
        return (
            f"Незакрытый разделитель '{unclosed_ch}', открытый в строке {u_ln}, столбец {u_col}:\n\n"
            f"{snippet}"
        )

    return f"Ошибка компиляции Typst:\n{err_full}"

def run_build_and_diagnostics() -> tuple[bool, str]:
    st.session_state.diagnostics = run_document_diagnostics(
        st.session_state.parsed_blocks,
        st.session_state.figures,
        st.session_state.tables,
        schemes=st.session_state.schemes,
    )
    active_recs = (
        st.session_state.get("cta_recommendations", [])
        if (
            st.session_state.get("show_recommendations", True)
            and st.session_state.get("recommendations_target", "pdf_and_ap") == "pdf_and_ap"
        )
        else None
    )
    typ_src = build_typst_document(
        st.session_state.theme,
        st.session_state.meta,
        st.session_state.front_matter,
        st.session_state.authors,
        st.session_state.affiliations_df,
        st.session_state.parsed_blocks,
        st.session_state.figures,
        st.session_state.tables,
        st.session_state.disclaimers,
        schemes=st.session_state.schemes,
        recommendations=active_recs,
    )
    clean_typ = sanitize_typst_source(typ_src)
    st.session_state.typst_source = clean_typ
    st.session_state.authors_print_pdf_bytes = None
    st.session_state.ojs_html_zip_bytes = None
    try:
        st.session_state.pdf_bytes = compile_typst_to_pdf(clean_typ)
        st.session_state.typst_compile_error = ""
        return True, "PDF успешно собран!"
    except Exception as e:
        st.session_state.pdf_bytes = None
        detailed_err = diagnose_typst_syntax_error(clean_typ, e)
        st.session_state.typst_compile_error = detailed_err
        return False, detailed_err

ddef _tint_cover_bg(bg_path: str, primary_hex: str) -> str:
    """Тонирует нейтральный фон assets/cover_bg в чистые оттенки палитры темы (через HLS)."""
    if not bg_path:
        return ""
    abs_bg = os.path.join(BASE_DIR, bg_path) if not os.path.isabs(bg_path) else bg_path
    if not os.path.exists(abs_bg):
        return ""
    try:
        import colorsys
        from PIL import ImageOps

        h_hex = primary_hex.lstrip("#")
        r, g, b = int(h_hex[0:2], 16) / 255.0, int(h_hex[2:4], 16) / 255.0, int(h_hex[4:6], 16) / 255.0
        hue, _, sat = colorsys.rgb_to_hls(r, g, b)

        # Сохраняем насыщенность цветных тем (нейтральные серые темы не подкрашиваем)
        sat_dark = sat if sat < 0.08 else min(1.0, max(sat, 0.45) * 1.15)
        sat_mid = sat if sat < 0.08 else min(1.0, max(sat, 0.40) * 1.05)
        sat_light = sat if sat < 0.08 else min(1.0, sat * 0.75)

        def _hls_to_rgb255(l_val: float, s_val: float) -> tuple[int, int, int]:
            rr, gg, bb = colorsys.hls_to_rgb(hue, l_val, s_val)
            return (int(round(rr * 255)), int(round(gg * 255)), int(round(bb * 255)))

        dark_rgb = _hls_to_rgb255(0.58, sat_dark)   # насыщенный цвет для тёмных линий/молекул
        mid_rgb = _hls_to_rgb255(0.83, sat_mid)     # мягкий тон для полутонов фона
        light_rgb = _hls_to_rgb255(0.97, sat_light) # почти белый с лёгким оттенком темы

        with Image.open(abs_bg) as im:
            gray = ImageOps.autocontrast(im.convert("L"), cutoff=1)
            tinted = ImageOps.colorize(gray, black=dark_rgb, mid=mid_rgb, white=light_rgb)
            abs_out_dir = os.path.join(BASE_DIR, TEMP_ASSETS_DIR)
            os.makedirs(abs_out_dir, exist_ok=True)
            abs_out = os.path.join(abs_out_dir, "cover_bg_tinted.png")
            tinted.save(abs_out, format="PNG", optimize=True)
            return os.path.join(TEMP_ASSETS_DIR, "cover_bg_tinted.png").replace("\\", "/")
    except Exception:
        return bg_path.replace("\\", "/")


def _build_how_to_cite_typst(meta: dict, authors: list[dict]) -> str:
    """Формирует строку How to cite в стиле CTA."""
    a_parts = []
    for a in authors:
        ln = str(a.get("last_name", "")).strip()
        fn = str(a.get("first_name", "")).strip()
        mi = str(a.get("middle_initial", "")).strip()
        inits = (fn[0].upper() if fn else "") + (mi[0].upper() if mi else "")
        if ln:
            a_parts.append(f"{ln} {inits}".strip())
        else:
            full = format_author_display_name(a)
            if full:
                a_parts.append(full)
    authors_str = escape_typst(", ".join(a_parts)) if a_parts else "Authors"
    title_typ = _render_rich_field_typst(meta, "title", apply_nbsp=False) or escape_typst("Title")
    year = escape_typst(str(meta.get("year", "2026")))
    vol = escape_typst(str(meta.get("vol", "14(1)")))
    issue = escape_typst(str(meta.get("issue", "10434")))
    clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
    doi_esc = escape_typst(clean_doi)
    return (
        f'{authors_str}. {title_typ}. #emph[Chim Techno Acta]. '
        f'{year};{vol}:{issue}. #link("https://doi.org/{clean_doi}")[doi:{doi_esc}]'
    )


def build_authors_print_cover_typst(
    theme: dict,
    meta: dict,
    authors: list[dict],
    issue_cover_path: str,
    issue_url: str,
) -> str:
    """Генерирует Typst-код отдельной Cover-страницы (нулевой страницы) для Authors' print."""
    primary = theme.get("primary_color", "#6B1D1D")
    hdr_col = theme.get("header_text_color", primary)
    bg_tint = theme.get("bg_tint_color", "#F7EFEF")

    bg_raw = resolve_asset("assets/cover_bg.png", "assets/cover_bg.jpg", "assets/cover_bg.jpeg")
    bg_tinted = _tint_cover_bg(bg_raw, primary) if bg_raw else ""
    bg_page_arg = f'background: image("{bg_tinted}", width: 100%, height: 100%, fit: "cover"),' if bg_tinted else ""

    logo_cta = resolve_asset("assets/logo_cta.png", "assets/logo.png")
    logo_urfu = resolve_asset("assets/UrFU.png", "assets/urfu.png")
    oa_icon = resolve_asset("assets/oa_icon.png", "assets/oa.png")
    scopus_icon = resolve_asset("assets/Scopus.png", "assets/scopus.png")
    sjr_icon = resolve_asset("assets/SJR.png", "assets/sjr.png")
    colab_icon = resolve_asset("assets/ror.png")

    os.makedirs(TEMP_ASSETS_DIR, exist_ok=True)
    qr_path = os.path.join(TEMP_ASSETS_DIR, "qr_cover_primary.png").replace("\\", "/")
    with open(qr_path, "wb") as f:
        f.write(generate_qr_code(meta.get("doi", ""), fill_color=primary))

    cta_inner = f'#image("{logo_cta}", height: 1.25cm)' if logo_cta else f'#text(size: 12pt, weight: "bold", fill: rgb("{primary}"))[Chimica Techno Acta]'
    cta_el = f'#link("https://chimicatechnoacta.ru")[{cta_inner}]'
    urfu_el = f'#link("https://urfu.ru/en")[#image("{logo_urfu}", height: 1.1cm)]' if logo_urfu else ''
    header_left = (
        f'#grid(columns: (auto, auto, auto), gutter: 10pt, align: horizon, [{cta_el}], [#line(angle: 90deg, length: 1.1cm, stroke: 0.7pt + rgb("{hdr_col}"))], [{urfu_el}])'
        if urfu_el else cta_el
    )

    art_type = escape_typst(str(meta.get("article_type", "ARTICLE")).upper())
    oa_badge = f'#box(baseline: 18%)[#image("{oa_icon}", height: 0.45cm)] ' if oa_icon else ""
    header_right = (
        f'#box(fill: rgb("{bg_tint}"), stroke: 0.6pt + rgb("{primary}"), radius: 4pt, inset: (x: 8pt, y: 5pt))['
        f'#text(size: 8.5pt, weight: "bold", fill: rgb("{primary}"))[{art_type} • {oa_badge}OPEN ACCESS]]'
    )

    title_typ = _render_rich_field_typst(meta, "title", apply_nbsp=False) or escape_typst("Title of this manuscript")
    author_names = [escape_typst(format_author_display_name(a)) for a in authors if format_author_display_name(a)]
    authors_line = " ".join(
        f"#box[{name}{',' if idx < len(author_names) - 1 else ''}]"
        for idx, name in enumerate(author_names)
    )

    year = escape_typst(str(meta.get("year", "2026")))
    ava_raw = meta.get("available_online") or meta.get("available_date")
    copyright_year = escape_typst(str(parse_iso_date(str(ava_raw)).year if ava_raw else meta.get("year", "2026")))
    vol = escape_typst(str(meta.get("vol", "14(1)")))
    clean_doi = str(meta.get("doi", "")).replace("https://doi.org/", "").strip()
    doi_esc = escape_typst(clean_doi)
    clean_issue_url = (issue_url or "https://chimicatechnoacta.ru").strip()

    if issue_cover_path and os.path.exists(issue_cover_path):
        cover_box = (
            f'#link("{clean_issue_url}")['
            f'#box(stroke: 0.8pt + rgb("{primary}"), inset: 2pt, fill: white)[#image("{issue_cover_path}", width: 5.2cm)]]'
        )
    else:
        cover_box = f'#box(width: 5.2cm, height: 7.2cm, stroke: 0.8pt + rgb("{primary}"), fill: white)[#align(center + horizon)[Issue Cover]]'

    cite_typ = _build_how_to_cite_typst(meta, authors)

    idx_rows = []
    scopus_url = "https://www.scopus.com/sourceid/21100978910"
    sjr_url = "https://www.scimagojr.com/journalsearch.php?q=21100978910&tip=sid&clean=0"
    colab_url = "https://colab.ws/journals/25438"

    for icon_p, url, label in [
        (scopus_icon, scopus_url, "Scopus journal page"),
        (sjr_icon, sjr_url, "Scimago Journal & Country Rank"),
        (colab_icon, colab_url, "CoLab journal page"),
    ]:
        ic_cell = f'#link("{url}")[#image("{icon_p}", height: 0.55cm)]' if icon_p else ""
        txt_cell = f'#text(size: 8.5pt)[#link("{url}")[{label}]]'
        idx_rows.append(f'[{ic_cell}], [{txt_cell}]')

    indexed_block = f'''
#v(0.5cm)
#block(fill: rgb(255, 255, 255, 225), stroke: 0.5pt + rgb("{hdr_col}"), radius: 4pt, inset: 10pt, width: 100%)[
  #text(size: 8.5pt, weight: "bold", fill: rgb("{primary}"))[Indexing & journal page information:]
  #v(0.25cm)
  #grid(
    columns: (2.2cm, 1fr),
    row-gutter: 7pt,
    column-gutter: 10pt,
    align: (left + horizon, left + horizon),
    {", ".join(idx_rows)}
  )
]'''

    return f'''
#show link: set text(fill: rgb("{hdr_col}"))
#set page(
  paper: "a4",
  margin: 0pt,
  {bg_page_arg}
)
#set text(font: ("Sitka Text", "Georgia", "Liberation Serif"), size: 10pt, lang: "en", hyphenate: false)

#place(top + left)[#rect(width: 0.45cm, height: 100%, fill: rgb("{primary}"))]

#pad(left: 1.7cm, right: 1.5cm, top: 1.6cm, bottom: 0cm)[
  #grid(
    columns: (1fr, auto),
    align: (left + horizon, right + horizon),
    [{header_left}],
    [{header_right}]
  )
  #v(0.35cm)
  #line(length: 100%, stroke: 1.2pt + rgb("{primary}"))
  #v(0.7cm)

  #text(size: 9pt, weight: "bold", fill: rgb("{hdr_col}"))[AUTHORS' PRINT]
  #v(0.2cm)
  #par(justify: false, leading: 0.55em)[#text(size: 30pt, weight: "bold", fill: rgb("{primary}"))[{title_typ}]]
  #v(0.35cm)
  #par(justify: false, leading: 0.55em)[#text(size: 10.5pt, fill: rgb("#222222"))[{authors_line}]]
  #v(0.5cm)
  #line(length: 100%, stroke: 0.6pt + rgb("{hdr_col}"))
  #v(0.6cm)

  #grid(
    columns: (5.6cm, 1fr),
    gutter: 18pt,
    align: (left + top, left + top),
    [
      {cover_box}
      #v(0.2cm)
      #text(size: 8.5pt, weight: "bold", fill: rgb("{primary}"))[Chimica Techno Acta] \\
      #text(size: 8pt, fill: rgb("#333333"))[{year}, vol. {vol}] \\
      #text(size: 8pt)[#link("{clean_issue_url}")[View issue online →]]
    ],
    [
      #block(fill: rgb(255, 255, 255, 230), stroke: (left: 3pt + rgb("{primary}"), rest: 0.4pt + rgb("{hdr_col}")), radius: (right: 4pt), inset: 11pt, width: 100%)[
        #text(size: 9pt, weight: "bold", fill: rgb("{primary}"))[How to cite this article]
        #v(0.2cm)
        #par(justify: false, leading: 0.5em)[#text(size: 8.5pt, fill: rgb("#222222"))[{cite_typ}]]
        #v(0.25cm)
        #text(size: 8.5pt)[#link("https://doi.org/{clean_doi}")[View the article online →]]
      ]
      {indexed_block}
    ]
  )
]

#place(bottom + left)[
  #block(width: 100%, fill: rgb("{bg_tint}"), stroke: (top: 1.2pt + rgb("{primary}")), inset: (left: 1.7cm, right: 1.5cm, top: 12pt, bottom: 12pt))[
    #grid(
      columns: (1fr, auto),
      gutter: 12pt,
      align: (left + horizon, right + horizon),
      [
        #par(justify: false, leading: 0.45em)[
          #text(size: 8pt, fill: rgb("{primary}"), weight: "bold")[Chimica Techno Acta] #text(size: 8pt, fill: rgb("#333333"))[• published by Ural Federal University • eISSN 2411-1414 • #link("https://chimicatechnoacta.ru")[chimicatechnoacta.ru]] \\
          #text(size: 7.5pt, fill: rgb("#444444"))[© {copyright_year}, the Authors. Published in open access under the #link("http://creativecommons.org/licenses/by/4.0/")[CC BY 4.0] license.]
        ]
      ],
      [
        #grid(
          columns: (auto, auto),
          gutter: 8pt,
          align: (right + horizon, center + horizon),
          [#text(size: 8pt, weight: "bold", fill: rgb("{primary}"))[DOI:] \\ #text(size: 8pt)[#link("https://doi.org/{clean_doi}")[{doi_esc}]]],
          [#image("{qr_path}", height: 1.65cm)]
        )
      ]
    )
  ]
]
'''


def compile_authors_print_pdf(main_pdf_bytes: bytes, issue_cover_path: str, issue_url: str) -> bytes:
    """Компилирует Cover-страницу и приклеивает её первой страницей к PDF статьи."""
    if not HAS_PYMUPDF:
        raise RuntimeError("Для склейки Authors' print требуется библиотека PyMuPDF (fitz).")

    article_pdf_bytes = main_pdf_bytes
    if (
        st.session_state.get("show_recommendations", True)
        and st.session_state.get("recommendations_target", "pdf_and_ap") == "ap_only"
        and st.session_state.get("cta_recommendations")
    ):
        ap_body_typ = build_typst_document(
            st.session_state.theme,
            st.session_state.meta,
            st.session_state.front_matter,
            st.session_state.authors,
            st.session_state.affiliations_df,
            st.session_state.parsed_blocks,
            st.session_state.figures,
            st.session_state.tables,
            st.session_state.disclaimers,
            schemes=st.session_state.schemes,
            recommendations=st.session_state.cta_recommendations,
        )
        article_pdf_bytes = compile_typst_to_pdf(ap_body_typ)

    cover_typ = build_authors_print_cover_typst(
        st.session_state.theme,
        st.session_state.meta,
        st.session_state.authors,
        issue_cover_path,
        issue_url,
    )
    cover_pdf_bytes = compile_typst_to_pdf(cover_typ)

    doc_cover = fitz.open(stream=cover_pdf_bytes, filetype="pdf")
    doc_main = fitz.open(stream=article_pdf_bytes, filetype="pdf")
    doc_cover.insert_pdf(doc_main)
    merged_bytes = doc_cover.tobytes(garbage=4, deflate=True)
    doc_cover.close()
    doc_main.close()
    return merged_bytes

def render_pdf_context_pages(pdf_bytes: bytes, search_marker: str):
    if not HAS_PYMUPDF:
        st.info("Для 3-страничного предпросмотра установите `pymupdf` (добавьте в requirements.txt).")
        return
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    target_page = None
    for i in range(len(doc)):
        if search_marker in doc[i].get_text("text"):
            target_page = i
            break
    if target_page is None:
        st.warning(f"Элемент `{search_marker}` пока не найден в собранном PDF.")
        return

    pages_to_show = [p for p in (target_page - 1, target_page, target_page + 1) if 0 <= p < len(doc)]
    cols = st.columns(len(pages_to_show))
    for col, p_idx in zip(cols, pages_to_show):
        pix = doc[p_idx].get_pixmap(dpi=130)
        label = f"Стр. {p_idx + 1}" + (" (текущая)" if p_idx == target_page else "")
        col.image(pix.tobytes("png"), caption=label, use_container_width=True)


def render_full_pdf_viewer(pdf_bytes: bytes):
    if not HAS_PYMUPDF:
        st.info("Для встроенного просмотра PDF установите `pymupdf` (добавьте в requirements.txt).")
        return
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)
    if total_pages == 0:
        return

    st.subheader(f"Предпросмотр PDF ({total_pages} стр.)")
    c_mode, c_opt = st.columns([1.5, 2.5])
    view_mode = c_mode.radio("Режим просмотра", ["Постранично", "Сетка всех страниц"], horizontal=True, key="pdf_view_mode")

    if view_mode == "Постранично":
        if total_pages > 1:
            page_num = c_opt.slider("Страница", min_value=1, max_value=total_pages, value=1, key="pdf_view_page")
        else:
            page_num = 1
        pix = doc[page_num - 1].get_pixmap(dpi=150)
        st.image(pix.tobytes("png"), caption=f"Страница {page_num} из {total_pages}", use_container_width=True)
    else:
        grid_cols = c_opt.radio("Колонок в сетке", [2, 3], horizontal=True, key="pdf_grid_cols")
        for start_i in range(0, total_pages, grid_cols):
            cols = st.columns(grid_cols)
            for offset, col in enumerate(cols):
                p_idx = start_i + offset
                if p_idx < total_pages:
                    pix = doc[p_idx].get_pixmap(dpi=110)
                    col.image(pix.tobytes("png"), caption=f"Стр. {p_idx + 1}", use_container_width=True)

@st.cache_data(show_spinner=False)
def get_lowres_preview_bytes(img_path: str, max_width: int = 420, quality: int = 55) -> bytes | None:
    """Генерирует облегчённую миниатюру JPEG только для вкладки Proof View."""
    if not img_path or not os.path.exists(img_path):
        return None
    if img_path.lower().endswith(".svg"):
        with open(img_path, "rb") as f:
            return f.read()
    try:
        with Image.open(img_path) as img:
            w, h = img.size
            if w > max_width:
                new_h = max(1, round(h * (max_width / w)))
                img = img.resize((max_width, new_h), Image.Resampling.BILINEAR)
            if img.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                conv = img.convert("RGBA")
                bg.paste(conv, mask=conv.split()[-1])
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue()
    except Exception:
        return None


def typst_to_proof_markup(typst_text: str) -> str:
    """Переводит внутренний Typst-текст в удобную разметку корректора."""
    if not typst_text:
        return ""
    s = str(typst_text)
    s = re.sub(r"@@INLINEMATH_(\d+)@@", lambda m: f"[[MATH_{int(m.group(1)) + 1}]]", s)
    s = re.sub(r"@@FOOTNOTE_(\d+)@@", lambda m: f"[[FN_{int(m.group(1)) + 1}]]", s)
    s = re.sub(
        r'#aq_mark\(\[([^\[\]]*)\],\s*"((?:\\.|[^"\\])*)"\);?',
        lambda m: f"[[AQ: {typst_to_proof_markup(m.group(1))} | {m.group(2).replace(chr(92) + chr(34), chr(34))}]]",
        s,
    )
    s = re.sub(r'#sub\("([^"]*)"\);?', r"_{\1}", s)
    s = re.sub(r'#super\("([^"]*)"\);?', r"^{\1}", s)
    s = re.sub(r"#strong\[([^\[\]]*)\]", r"**\1**", s)
    s = re.sub(r"#emph\[([^\[\]]*)\]", r"*\1*", s)
    s = re.sub(r"#underline\[([^\[\]]*)\]", r"__\1__", s)
    s = re.sub(r"#strike\[([^\[\]]*)\]", r"~~\1~~", s)
    s = re.sub(r"#box\[([^\[\]]*)\];?", r"{{\1}}", s)
    s = s.replace("\u2060", "")
    s = re.sub(r'#link\("([^"]+)"\)\[([^\[\]]*)\]', lambda m: f"[{re.sub(r'\\([_#\$*~])', r'\1', m.group(2))}]({m.group(1)})", s)
    s = re.sub(
        r'#pad\(left:\s*0\.5cm\)\[#grid\(columns:\s*\(1\.6em,\s*1fr\),\s*gutter:\s*4pt,\s*\[([^\[\]]*)\],\s*\[([^\[\]]*)\]\)\]',
        r"\1 \2",
        s,
    )
    s = re.sub(r"\s*\\\s*\n", "\n", s)
    s = re.sub(r"\\([#\$*_`<>@\[\]~{}\\\-])", r"\1", s)
    return s

def auto_format_chem_markup(text: str) -> str:
    if not text:
        return ""
    stash: list[str] = []

    def _hide(m):
        idx = len(stash)
        stash.append(m.group(0))
        return f"\x00CHEM{idx}\x00"

    s = re.sub(
        r"\[\[MATH_\d+\]\]|\[\[FN_\d+\]\]|\[[^\[\]\n]+\]\([^()\s\n]+\)|https?://\S+|_\{[^{}]+\}|\^\{[^{}]+\}",
        _hide,
        str(text),
    )
    # Ионы с зарядом > 1: Fe3+, Cu2+, O2-
    s = re.sub(r"\b([A-Z][a-z]?)(\d+[+-])(?=$|[\s,.;:\)\]])", r"\1^{\2}", s)
    # Одиночные ионы: Na+, Cl-, OH-
    s = re.sub(r"([A-Z][a-z]?|\))([+-])(?=$|[\s,.;:\)\]])", r"\1^{\2}", s)
    # Стехиометрические индексы: H2O, CO2, Ca(OH)2, La0.8Sr0.2MnO3
    s = re.sub(r"([A-Z][a-z]?|\))(\d+(?:\.\d+)?)(?=[A-Z\(\)\s,.;:\]\^]|$)", r"\1_{\2}", s)

    for idx, val in enumerate(stash):
        s = s.replace(f"\x00CHEM{idx}\x00", val)
    return s


def proof_markup_to_typst(markup_text: str, _allow_lists: bool = True) -> str:
    """Конвертирует разметку корректора (**жирный**, *курсив*, __подч__, ~~зач~~, _{sub}, ^{sup}, {{связка}}, [текст](url)) в Typst."""
    if not markup_text:
        return ""
    tokens: list[str] = []

    def _stash(typ_code: str) -> str:
        idx = len(tokens)
        tokens.append(typ_code)
        return f"\x00TOK{idx}\x00"

    s = str(markup_text)
    s = re.sub(r"\[\[MATH_(\d+)\]\]", lambda m: _stash(f"@@INLINEMATH_{int(m.group(1)) - 1}@@"), s)
    s = re.sub(r"\[\[FN_(\d+)\]\]", lambda m: _stash(f"@@FOOTNOTE_{int(m.group(1)) - 1}@@"), s)

    def _repl_aq(m):
        snip_typ = proof_markup_to_typst(m.group(1).strip(), _allow_lists=False)
        comm_esc = m.group(2).strip().replace("\\", "\\\\").replace('"', '\\"')
        return _stash(f'#aq_mark([{snip_typ}], "{comm_esc}");')

    s = re.sub(r"\[\[AQ:\s*(.*?)\s*\|\s*(.*?)\s*\]\]", _repl_aq, s)


    def _repl_box(m):
        inner_typ = proof_markup_to_typst(m.group(1), _allow_lists=False)
        inner_nb = re.sub(r"\s+", "~", inner_typ)
        inner_nb = re.sub(r"([·/\-–—])", "\\1\u2060", inner_nb)
        return _stash(inner_nb)

    s = re.sub(r"\{\{((?:[^{}]|\{[^{}]*\})+)\}\}", _repl_box, s)

    def _repl_link(m):
        inner_typ = proof_markup_to_typst(m.group(1), _allow_lists=False)
        url_raw = m.group(2).strip().replace('"', '\\"')
        return _stash(f'#link("{url_raw}")[{inner_typ}]')

    s = re.sub(r"\[([^\[\]\n]+)\]\(([^()\s\n]+)\)", _repl_link, s)
    s = re.sub(r"_\{([^{}]+)\}", lambda m: _stash(f'#sub("{m.group(1).replace(chr(34), chr(92) + chr(34))}");'), s)
    s = re.sub(r"\^\{([^{}]+)\}", lambda m: _stash(f'#super("{m.group(1).replace(chr(34), chr(92) + chr(34))}");'), s)

    s = escape_typst(s)

    # Восстанавливаем маркеры форматирования поверх экранированного текста
    s = re.sub(r"\\\*\\\*(.+?)\\\*\\\*", r"#strong[\1]", s)
    s = re.sub(r"\\_\\_(.+?)\\_\\_", r"#underline[\1]", s)
    s = re.sub(r"\\~\\~(.+?)\\~\\~", r"#strike[\1]", s)
    s = re.sub(r"\\\*(.+?)\\\*", r"#emph[\1]", s)

    for idx, code in enumerate(tokens):
        s = s.replace(f"\x00TOK{idx}\x00", code)

    if not _allow_lists:
        return s

    list_item_re = re.compile(
        r"^[ \t]*((?:\d+[.)]|\d+|(?:\([a-zA-Z0-9]+\)|[a-zA-Z0-9]+\))|[•●▪◦\-–—]))[ \t]+(.+)$"
    )
    out_lines = []
    for raw_ln in s.splitlines():
        m_li = list_item_re.match(raw_ln)
        if m_li:
            marker_typ = m_li.group(1)
            body_typ = m_li.group(2)
            out_lines.append(
                f'#pad(left: 0.5cm)[#grid(columns: (1.6em, 1fr), gutter: 4pt, [{marker_typ}], [{body_typ}])]'
            )
        else:
            out_lines.append(raw_ln)

    # Соединяем строки: после grid-блока перенос в Typst уже есть, между обычными строками ставим " \\\n"
    result_parts = []
    for i, ln in enumerate(out_lines):
        result_parts.append(ln)
        if i < len(out_lines) - 1:
            is_curr_grid = ln.startswith("#pad(left: 0.5cm)[#grid(")
            is_next_grid = out_lines[i + 1].startswith("#pad(left: 0.5cm)[#grid(")
            if is_curr_grid or is_next_grid:
                result_parts.append("\n")
            else:
                result_parts.append(" \\\n")
    return "".join(result_parts)

def proof_markup_to_raw(markup_text: str) -> str:
    """Очищает разметку корректора до обычного текста (для raw_text и диагностики)."""
    s = str(markup_text or "")
    s = re.sub(r"\[\[AQ:\s*(.*?)\s*\|\s*.*?\s*\]\]", r"\1", s)
    s = re.sub(r"\[\[MATH_\d+\]\]|\[\[FN_\d+\]\]", "", s)
    s = re.sub(r"\{\{((?:[^{}]|\{[^{}]*\})+)\}\}", r"\1", s)
    s = re.sub(r"\[([^\[\]\n]+)\]\([^()\s\n]+\)", r"\1", s)
    s = re.sub(r"_\{([^{}]+)\}|\^\{([^{}]+)\}", lambda m: m.group(1) or m.group(2) or "", s)
    s = re.sub(r"\*\*(.+?)\*\*|__(.+?)__|~~(.+?)~~|\*(.+?)\*", lambda m: next(g for g in m.groups() if g is not None), s)
    lines = [
        (re.match(r"^[ \t]*", ln).group(0) + re.sub(r"[ \t]+", " ", ln.lstrip(" \t")).rstrip())
        for ln in s.splitlines()
    ]
    return "\n".join(lines).strip("\r\n")


def proof_markup_to_html(markup_text: str) -> str:
    """Рендерит разметку корректора в безопасный HTML для отображения в потоке Proof View."""
    import html as _html
    s = _html.escape(str(markup_text or ""))
    s = re.sub(r"\[\[MATH_(\d+)\]\]", r"<span style='background:#eef;padding:0 4px;border-radius:3px;font-family:monospace;font-size:0.85em;'>[Math \1]</span>", s)
    s = re.sub(r"\[\[FN_(\d+)\]\]", r"<sup style='color:#6B1D1D;'>[fn \1]</sup>", s)
    s = re.sub(
        r"\[\[AQ:\s*(.*?)\s*\|\s*(.*?)\s*\]\]",
        r"<span style='background:#fef08a;padding:1px 4px;border-radius:3px;border-bottom:2px solid #b45309;' title='Author Query: \2'>\1<sup style='color:#9a3412;font-weight:700;margin-left:2px;'>[AQ]</sup></span>",
        s,
    )
    s = re.sub(
        r"\[([^\[\]\n]+)\]\(([^()\s\n]+)\)",
        r"<a href='\2' target='_blank' style='color:#8C4A4A;text-decoration:underline;'>\1</a>",
        s,
    )
    s = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"__(.+?)__", r"<u>\1</u>", s)
    s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
    s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
    s = re.sub(
        r"\{\{((?:[^{}]|\{[^{}]*\})+)\}\}",
        r"<span style='white-space:nowrap;border-bottom:1px dashed #6B1D1D;' title='Неразрывная связка'>\1</span>",
        s,
    )
    list_html_re = re.compile(
        r"^[ \t]*((?:\d+[.)]|\d+|(?:\([a-zA-Z0-9]+\)|[a-zA-Z0-9]+\))|[•●▪◦\-–—]))[ \t]+(.+)$"
    )
    html_lines = []
    for ln in s.splitlines():
        m_li = list_html_re.match(ln)
        if m_li:
            html_lines.append(
                f"<div style='display:flex;padding-left:1.4em;margin:1px 0;'>"
                f"<span style='min-width:1.8em;display:inline-block;'>{m_li.group(1)}</span>"
                f"<span style='flex:1;'>{m_li.group(2)}</span></div>"
            )
        else:
            ln_sp = re.sub(r"^( +)", lambda m: "&nbsp;" * len(m.group(1)), ln)
            html_lines.append(ln_sp)

    out_html = []
    for i, item in enumerate(html_lines):
        out_html.append(item)
        if i < len(html_lines) - 1 and not item.startswith("<div "):
            out_html.append("<br>")
    return "".join(out_html)


def _get_proof_original_markup(target_id: str) -> str:
    """Возвращает текущее (применённое) значение целевого поля в синтаксисе корректора."""
    parts = target_id.split(":")
    kind = parts[0]

    if kind == "meta" and parts[1] == "title":
        m = st.session_state.meta
        return typst_to_proof_markup(m.get("title_typst") or escape_typst(m.get("title", "")))

    if kind == "fm":
        fm = st.session_state.front_matter
        field = parts[1]
        if field == "kf":
            idx = int(parts[2])
            kfs_t = fm.get("key_findings_typst", [])
            kfs_r = fm.get("key_findings", [])
            val = kfs_t[idx] if idx < len(kfs_t) and kfs_t[idx] else escape_typst(kfs_r[idx] if idx < len(kfs_r) else "")
            return typst_to_proof_markup(val)
        return typst_to_proof_markup(fm.get(f"{field}_typst") or escape_typst(fm.get(field, "")))

    if kind == "blk":
        bid = int(parts[1])
        blk = next((b for b in st.session_state.parsed_blocks if b["id"] == bid), None)
        if not blk:
            return ""
        if blk["role"] == "Equation":
            return str(blk.get("latex", ""))
        return typst_to_proof_markup(blk.get("typst_text") or escape_typst(blk.get("raw_text", "")))

    if kind in ("fig", "sch"):
        lst = st.session_state.figures if kind == "fig" else st.session_state.schemes
        idx = int(parts[1])
        if idx < len(lst):
            item = lst[idx]
            return typst_to_proof_markup(item.get("caption_typst") or escape_typst(item.get("caption", "")))

    if kind == "tbl":
        idx = int(parts[1])
        if idx < len(st.session_state.tables):
            tbl = st.session_state.tables[idx]
            sub = parts[2]
            if sub == "caption":
                return typst_to_proof_markup(tbl.get("caption_typst") or escape_typst(tbl.get("caption", "")))
            if sub == "footnote":
                return typst_to_proof_markup(tbl.get("footnote_typst") or escape_typst(tbl.get("footnote", "")))
            if sub == "cell":
                r_i, c_i = int(parts[3]), int(parts[4])
                rows = tbl.get("rows", [])
                if r_i < len(rows) and c_i < len(rows[r_i]):
                    return typst_to_proof_markup(rows[r_i][c_i])

    if kind == "disc":
        d = st.session_state.disclaimers
        key = parts[1]
        return typst_to_proof_markup(d.get(f"{key}_typst") or escape_typst(d.get(key, "")))

    return ""


def _get_proof_effective_markup(target_id: str) -> str:
    """Возвращает черновую версию (если есть в proof_changes), иначе оригинал."""
    if target_id in st.session_state.proof_changes:
        return st.session_state.proof_changes[target_id]["new_markup"]
    return _get_proof_original_markup(target_id)

def _commit_proof_changes_to_session():
    """Записывает все накопленные правки из proof_changes в рабочее состояние для финального PDF."""
    for target_id, rec in st.session_state.proof_changes.items():
        new_m = rec["new_markup"]
        new_raw = proof_markup_to_raw(new_m)
        new_typ = proof_markup_to_typst(new_m)
        parts = target_id.split(":")
        kind = parts[0]

        if kind == "meta" and parts[1] == "title":
            st.session_state.meta["title"] = new_raw
            st.session_state.meta["_title_raw_ref"] = new_raw
            st.session_state.meta["title_typst"] = new_typ

        elif kind == "fm":
            fm = st.session_state.front_matter
            field = parts[1]
            if field == "kf":
                idx = int(parts[2])
                kfs = list(fm.get("key_findings", ["", "", "", "", ""]))
                kfs_t = list(fm.get("key_findings_typst", [""] * len(kfs)))
                while len(kfs) <= idx:
                    kfs.append("")
                while len(kfs_t) <= idx:
                    kfs_t.append("")
                kfs[idx] = new_raw
                kfs_t[idx] = new_typ
                fm["key_findings"] = kfs
                fm["_key_findings_raw_ref"] = list(kfs)
                fm["key_findings_typst"] = kfs_t
            else:
                fm[field] = new_raw
                fm[f"_{field}_raw_ref"] = new_raw
                fm[f"{field}_typst"] = new_typ

        elif kind == "blk":
            bid = int(parts[1])
            blk = next((b for b in st.session_state.parsed_blocks if b["id"] == bid), None)
            if blk:
                if blk["role"] == "Equation":
                    clean_ltx = clean_mathtype_latex(new_m)
                    blk["latex"] = clean_ltx
                    blk["typst_text"] = clean_ltx
                    blk["raw_text"] = f"[Equation ({blk.get('eq_label', '?')})]: {clean_ltx}"
                    blk["math_failed"] = not bool(clean_ltx)
                else:
                    blk["raw_text"] = new_raw
                    blk["typst_text"] = new_typ

        elif kind in ("fig", "sch"):
            lst = st.session_state.figures if kind == "fig" else st.session_state.schemes
            idx = int(parts[1])
            if idx < len(lst):
                lst[idx]["caption"] = new_raw
                lst[idx]["_caption_raw_ref"] = new_raw
                lst[idx]["caption_typst"] = new_typ

        elif kind == "tbl":
            idx = int(parts[1])
            if idx < len(st.session_state.tables):
                tbl = st.session_state.tables[idx]
                sub = parts[2]
                if sub == "caption":
                    tbl["caption"] = new_raw
                    tbl["_caption_raw_ref"] = new_raw
                    tbl["caption_typst"] = new_typ
                elif sub == "footnote":
                    tbl["footnote"] = new_raw
                    tbl["_footnote_raw_ref"] = new_raw
                    tbl["footnote_typst"] = new_typ
                elif sub == "cell":
                    r_i, c_i = int(parts[3]), int(parts[4])
                    if r_i < len(tbl.get("rows", [])) and c_i < len(tbl["rows"][r_i]):
                        tbl["rows"][r_i][c_i] = new_typ
                    if r_i < len(tbl.get("raw_rows", [])) and c_i < len(tbl["raw_rows"][r_i]):
                        tbl["raw_rows"][r_i][c_i] = new_raw

        elif kind == "disc":
            key = parts[1]
            st.session_state.disclaimers[key] = new_raw
            st.session_state.disclaimers[f"_{key}_raw_ref"] = new_raw
            st.session_state.disclaimers[f"{key}_typst"] = new_typ

    st.session_state.proof_changes = {}
    st.session_state.proof_editing_id = None
    _bump_ui_generations(meta=True, fm=True, disc=True, media=True)

def build_themed_instruction_html(theme: dict) -> bytes | None:
    """Читает instruction.html, подставляет 3 цвета текущей темы и логотип (base64)."""
    instr_path = os.path.join(BASE_DIR, "instruction.html")
    if not os.path.exists(instr_path):
        return None

    with open(instr_path, "r", encoding="utf-8") as f:
        html_src = f.read()

    primary = theme.get("primary_color", "#6B1D1D")
    hdr_col = theme.get("header_text_color", "#8C4A4A")
    bg_tint = theme.get("bg_tint_color", "#F7EFEF")

    logo_rel = theme.get("logo_path", "")
    logo_candidates = [logo_rel] if logo_rel else []
    logo_candidates.extend(["assets/logo_cta.png", "assets/logo.png"])
    logo_found = resolve_asset(*logo_candidates)

    logo_html = '<span style="font-size: 46px;">📘</span>'
    if logo_found:
        abs_logo = os.path.join(BASE_DIR, logo_found) if not os.path.isabs(logo_found) else logo_found
        try:
            with open(abs_logo, "rb") as lf:
                b64 = base64.b64encode(lf.read()).decode("ascii")
            ext = os.path.splitext(abs_logo)[1].lower().lstrip(".")
            mime = "image/svg+xml" if ext == "svg" else f"image/{'jpeg' if ext in ('jpg', 'jpeg') else 'png'}"
            logo_html = f'<img src="data:{mime};base64,{b64}" alt="Chimica Techno Acta Logo">'
        except Exception:
            pass

    html_out = (
        html_src
        .replace("{primary_color}", primary)
        .replace("{header_text_color}", hdr_col)
        .replace("{bg_tint_color}", bg_tint)
        .replace("{logo_html}", logo_html)
    )
    return html_out.encode("utf-8")


def render_sidebar():
    with st.sidebar:
        instr_bytes = build_themed_instruction_html(st.session_state.theme)
        if instr_bytes:
            st.download_button(
                "📖 Инструкция (HTML)",
                data=instr_bytes,
                file_name="CTA_Typesetter_Instruction.html",
                mime="text/html",
                use_container_width=True,
                key="sidebar_download_instruction",
                help="Скачать интерактивное руководство пользователя в цветах текущей темы.",
            )
        else:
            st.warning("Файл instruction.html не найден рядом с app.py.")

        st.divider()
        st.header("Проект и статус")

        st.download_button(
            "💾 Сохранить проект (.zip)",
            data=export_project_zip(),
            file_name=get_project_zip_filename(),
            mime="application/zip",
            use_container_width=True,
            help="Сохраняет все вкладки 1–6, рисунки, схемы и исходный .docx в один архив.",
        )

        st.divider()
        st.subheader("Готовность статьи")

        blocks = st.session_state.parsed_blocks
        if blocks:
            doc_info = f" ({st.session_state.source_docx_name})" if st.session_state.source_docx_name else ""
            st.markdown(f"✅ Рукопись: **{len(blocks)}** абзацев{doc_info}")
        else:
            st.markdown("⬜ Рукопись не загружена")

        eq_fail = sum(
            1 for b in blocks if b["role"] == "Equation" and (
                (b.get("eq_mode", "latex") == "image" and (not b.get("eq_img_path") or not os.path.exists(b.get("eq_img_path", ""))))
                or (b.get("eq_mode", "latex") == "latex" and not str(b.get("latex", "")).strip())
                or (b.get("eq_mode", "latex") == "text" and not str(b.get("typst_text", "")).strip())
            )
        )
        inl_fail = sum(
            1 for b in blocks if b["role"] == "Body text"
            for im in b.get("inline_maths", []) if not str(im.get("latex", "")).strip()
        )
        if eq_fail or inl_fail:
            st.markdown(f"⚠️ Нераспознанных формул: **{eq_fail}** выкл., **{inl_fail}** строч.")
        elif blocks:
            st.markdown("✅ Формулы заполнены")

        missing_figs = sum(1 for f in st.session_state.figures if not f.get("path") or not os.path.exists(f.get("path", "")))
        missing_schs = sum(1 for s in st.session_state.schemes if not s.get("path") or not os.path.exists(s.get("path", "")))
        if missing_figs or missing_schs:
            st.markdown(f"⚠️ Без файла: **{missing_figs}** рис., **{missing_schs}** схем")
        elif st.session_state.figures or st.session_state.schemes:
            st.markdown(f"✅ Медиа: **{len(st.session_state.figures)}** рис., **{len(st.session_state.schemes)}** схем")

        if st.session_state.diagnostics:
            err_cnt = sum(1 for lvl, _ in st.session_state.diagnostics if lvl == "error")
            warn_cnt = sum(1 for lvl, _ in st.session_state.diagnostics if lvl == "warning")
            if err_cnt:
                st.markdown(f"❌ Диагностика: **{err_cnt}** ош., **{warn_cnt}** пред.")
            elif warn_cnt:
                st.markdown(f"⚠️ Диагностика: **{warn_cnt}** пред.")
            else:
                st.markdown("✅ Диагностика пройдена")

        st.divider()
        pending_proof = len(st.session_state.get("proof_changes", {}))
        if pending_proof > 0:
            st.warning(f"⚠️ Неприменённых правок в Proof View: **{pending_proof}**")
            if st.button("✅ Применить правки сейчас", use_container_width=True, key="sidebar_apply_proof"):
                _commit_proof_changes_to_session()
                st.rerun()

        st.divider()
        if st.button("🚀 Проверить и собрать PDF", type="primary", use_container_width=True, key="sidebar_build_pdf"):

            ok, msg = run_build_and_diagnostics()
            if ok:
                st.success(msg)
            else:
                st.error(msg)

        if st.session_state.pdf_bytes:
            st.download_button(
                "📄 Скачать PDF",
                data=st.session_state.pdf_bytes,
                file_name=get_pdf_filename(),
                mime="application/pdf",
                use_container_width=True,
                key="sidebar_download_pdf",
            )


def render_tab_theme():
    st.subheader("Восстановить работу из архива проекта (.zip)")
    zip_up = st.file_uploader(
        "Загрузить проект (.zip) — полностью перезапишет текущее состояние всех вкладок",
        type=["zip"],
        key="tab1_zip_uploader",
    )
    if zip_up is not None and st.session_state.get("last_loaded_zip_id") != zip_up.file_id:
        try:
            load_project_zip(zip_up)
            st.session_state.last_loaded_zip_id = zip_up.file_id
            st.success(f"Проект из {zip_up.name} полностью восстановлен.")
            st.rerun()
        except Exception as e:
            st.error(f"Ошибка загрузки архива проекта: {e}")

    st.divider()
    st.subheader("Настройки темы и вёрстки")

    uploaded_theme = st.file_uploader("Загрузить theme.json (свойства применятся автоматически)", type=["json"], key="theme_json_uploader")
    if uploaded_theme is not None and st.session_state.get("last_uploaded_theme_id") != uploaded_theme.file_id:
        try:
            loaded_data = json.load(uploaded_theme)
            st.session_state.theme.update(loaded_data)
            if "year" in loaded_data:
                st.session_state.meta["year"] = int(loaded_data["year"])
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
            st.session_state.meta["year"] = int(st.session_state.theme.get("year", st.session_state.meta["year"]))
            st.success(f"Загружено: {chosen}")
            st.rerun()

    with st.form("form_theme"):
        c1, c2, c3 = st.columns(3)
        year = c1.number_input("Год темы", value=int(st.session_state.theme.get("year", 2026)), step=1)
        primary = c2.color_picker("1. Тёмный (основной + ссылки/рис/табл)", st.session_state.theme.get("primary_color", "#6B1D1D"))
        hdr_col = c3.color_picker("2. Средний (колонтитулы + гиперссылки)", st.session_state.theme.get("header_text_color", "#8C4A4A"))

        c4, c5, c6 = st.columns(3)
        bg_tint = c4.color_picker("3. Светлый (подложка Abstract/таблиц)", st.session_state.theme.get("bg_tint_color", "#F7EFEF"))
        curr_layout = st.session_state.theme.get("layout_mode", "2 колонки")
        layout_mode = c5.selectbox("Верстка основного текста", LAYOUT_MODES, index=LAYOUT_MODES.index(curr_layout))
        logo_file = c6.file_uploader("Логотип журнала (PNG/SVG)", type=["png", "svg", "jpg"])

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.theme.update({
                "year": year,
                "primary_color": primary,
                "header_text_color": hdr_col,
                "bg_tint_color": bg_tint,
                "layout_mode": layout_mode,
            })
            st.session_state.meta["year"] = int(year)
            if logo_file is not None:
                st.session_state.theme["logo_path"] = save_uploaded_asset(logo_file)
            st.success("Тема и режим верстки применены.")

    st.download_button(
        "Скачать theme.json",
        data=export_theme_json(st.session_state.theme),
        file_name=f"theme_{st.session_state.theme['year']}.json",
        mime="application/json",
    )

def render_tab_parser_and_tagging():
    if not HAS_OLEFILE:
        st.info("Для автоматического декодирования формул MathType добавьте `olefile` в `requirements.txt`. Без него формулы MathType будут автоматически помечены для ручного ввода на вкладке 5.")

    up_docx = st.file_uploader("Загрузить рукопись (.docx)", type=["docx"])
    use_lo = st.checkbox(
        "Автоконвертация MathType → OMML через LibreOffice перед парсингом",
        value=bool(SOFFICE_PATH),
        disabled=not bool(SOFFICE_PATH),
        help="Требуется установленный LibreOffice (soffice). Переводит бинарные формулы MathType в стандартный Word OMML.",
    )
    if up_docx and st.button("Распарсить .docx"):
        raw_bytes = up_docx.getvalue()
        st.session_state.source_docx_bytes = raw_bytes
        st.session_state.source_docx_name = up_docx.name
        if use_lo:
            converted = convert_docx_via_libreoffice(raw_bytes)
            if converted:
                raw_bytes = converted
                st.info("Документ предварительно сконвертирован через LibreOffice.")
        blocks, parsed_tables = parse_docx(raw_bytes)
        st.session_state.parsed_blocks = blocks
        st.session_state.tables = parsed_tables
        st.session_state.figures = []
        st.session_state.schemes = []
        st.session_state.undo_stack = []
        st.session_state.cta_recommendations = []
        st.session_state.cta_recommendations_meta = {}
        auto_process_cta_references(blocks)
        cap_cnt = sync_detected_captions_from_blocks(blocks)
        sec_cnt = sync_auto_detected_roles_to_session(blocks)
        eq_cnt = len([b for b in blocks if b["role"] == "Equation"])
        eq_fail = len([b for b in blocks if b["role"] == "Equation" and not str(b.get("latex", "")).strip()])
        inline_cnt = sum(len(b.get("inline_maths", [])) for b in blocks)
        fn_cnt = sum(len(b.get("footnotes", [])) for b in blocks)
        st.success(
            f"Найдено абзацев: {len(blocks)}, таблиц: {len(parsed_tables)}, "
            f"выключных уравнений: {eq_cnt}, строчных формул: {inline_cnt}, сносок: {fn_cnt}"
            + (f", авторазделов: {sec_cnt}" if sec_cnt else "")
            + (f", автопередано подписей на вкладку 5: {cap_cnt}." if cap_cnt else ".")
        )
        if eq_fail > 0:
            st.warning(f"Не удалось автоматически распознать {eq_fail} выключных уравнений — поля для их заполнения уже созданы на вкладке 5.")

    blocks = st.session_state.parsed_blocks
    if not blocks:
        return

    if st.session_state.get("parser_last_msg"):
        st.success(st.session_state.pop("parser_last_msg"))

    col_ctrl, col_doc = st.columns([1, 2.2])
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
                        if target_role == "Equation" and "latex" not in b:
                            m_num = re.match(r"^[.,;:\s]*\((\d+[a-z]?)\)[.,;:\s]*$", b["raw_text"].strip())
                            b["eq_label"] = m_num.group(1) if m_num else str(b["id"])
                            b["latex"] = "" if m_num else b["raw_text"]
                all_role_blocks = [b for b in st.session_state.parsed_blocks if b["role"] == target_role]
                msg = apply_role_to_session(target_role, all_role_blocks)
                if target_role == "References":
                    auto_process_cta_references(st.session_state.parsed_blocks)
                if msg:
                    st.session_state.parser_last_msg = msg
                st.rerun()

        if st.button("↩️ Отменить последнее действие (Undo)", disabled=len(st.session_state.undo_stack) == 0, use_container_width=True):
            st.session_state.parsed_blocks = st.session_state.undo_stack.pop()
            st.rerun()

        st.divider()
        with st.expander("✏️ Редактировать текст абзаца", expanded=False):
            edit_id = st.number_input("Номер абзаца (#)", min_value=1, max_value=len(blocks), value=1, step=1, key="edit_block_id")
            target_blk = next((b for b in blocks if b["id"] == edit_id), None)
            if target_blk:
                st.caption(f"Текущая роль: `{target_blk['role']}`")
                new_raw = st.text_area("Текст абзаца", value=target_blk["raw_text"], height=130, key=f"edit_blk_txt_{edit_id}")
                if st.button("Сохранить правку абзаца", type="primary", use_container_width=True):
                    st.session_state.undo_stack.append(copy.deepcopy(st.session_state.parsed_blocks))
                    target_blk["raw_text"] = new_raw
                    if target_blk["role"] == "Equation":
                        target_blk["latex"] = clean_mathtype_latex(new_raw)
                        target_blk["typst_text"] = target_blk["latex"]
                    else:
                        target_blk["typst_text"] = escape_typst(new_raw)
                    st.session_state.parser_last_msg = f"Абзац #{edit_id} обновлён."
                    st.rerun()

    with col_doc:
        st.subheader("Текст документа (таблица разметки)")
        f1, f2 = st.columns([1.2, 1.8])
        role_filter = f1.selectbox("Фильтр по роли", ["Все роли"] + BLOCK_ROLES, key="parser_role_filter")
        search_q = f2.text_input("Поиск по тексту", value="", placeholder="Введите слово или фразу...", key="parser_search_q").strip().lower()

        filtered_blocks = [
            b for b in blocks
            if (role_filter == "Все роли" or b["role"] == role_filter)
            and (not search_q or search_q in b["raw_text"].lower())
        ]

        if not filtered_blocks:
            st.info("По заданному фильтру абзацы не найдены.")
        else:
            df_view = pd.DataFrame([
                {
                    "#": b["id"],
                    "Роль": b["role"],
                    "Текст": (f"[сносок: {len(b['footnotes'])}] " if b.get("footnotes") else "") + b["raw_text"],
                }
                for b in filtered_blocks
            ])

            edited_df = st.data_editor(
                df_view,
                use_container_width=True,
                height=500,
                hide_index=True,
                disabled=["#", "Текст"],
                column_config={
                    "#": st.column_config.NumberColumn("#", width=35),
                    "Роль": st.column_config.SelectboxColumn("Роль", options=BLOCK_ROLES, required=True, width=150),
                    "Текст": st.column_config.TextColumn("Текст", width="large"),
                },
                key="parser_blocks_editor",
            )

            if st.button("Применить изменения ролей из таблицы", type="primary"):
                touched_roles: set[str] = set()
                changed_any = False
                role_lookup = dict(zip(edited_df["#"].tolist(), edited_df["Роль"].tolist()))

                for b in st.session_state.parsed_blocks:
                    new_role = role_lookup.get(b["id"])
                    if new_role and new_role != b["role"]:
                        if not changed_any:
                            st.session_state.undo_stack.append(copy.deepcopy(st.session_state.parsed_blocks))
                            changed_any = True
                        old_role = b["role"]
                        b["role"] = new_role
                        if new_role == "Equation" and "latex" not in b:
                            m_num = re.match(r"^[.,;:\s]*\((\d+[a-z]?)\)[.,;:\s]*$", b["raw_text"].strip())
                            b["eq_label"] = m_num.group(1) if m_num else str(b["id"])
                            b["latex"] = "" if m_num else b["raw_text"]
                        touched_roles.add(new_role)
                        touched_roles.add(old_role)

                if changed_any:
                    msgs = []
                    for r_name in touched_roles:
                        all_r_blocks = [b for b in st.session_state.parsed_blocks if b["role"] == r_name]
                        if all_r_blocks:
                            m_txt = apply_role_to_session(r_name, all_r_blocks)
                            if m_txt:
                                msgs.append(m_txt)
                    if "References" in touched_roles:
                        auto_process_cta_references(st.session_state.parsed_blocks)
                    st.session_state.parser_last_msg = " ".join(msgs) if msgs else "Роли обновлены."
                    st.rerun()
                else:
                    st.info("Изменений в ролях не обнаружено.")

    ref_blocks = [b for b in st.session_state.parsed_blocks if b.get("role") == "References"]
    if ref_blocks:
        st.divider()
        st.subheader("CTA Recommendations (OpenAlex)")
        show_rec = st.checkbox(
            "Показывать блок «CTA Recommendations» (10 свежих статей за последние 2 года по ссылкам после Introduction)",
            value=bool(st.session_state.get("show_recommendations", True)),
            key="tab2_show_recommendations_cb",
        )
        st.session_state.show_recommendations = show_rec

        if show_rec:
            rec_target_opts = {
                "pdf_and_ap": "В конце основного PDF и Authors' Print (вне нумерации статьи)",
                "ap_only": "Только в конце Authors' Print (основной PDF без рекомендаций)",
            }
            rec_target_keys = list(rec_target_opts.keys())
            curr_target = st.session_state.get("recommendations_target", "pdf_and_ap")
            chosen_target = st.radio(
                "Где выводить блок CTA Recommendations:",
                options=rec_target_keys,
                index=rec_target_keys.index(curr_target) if curr_target in rec_target_keys else 0,
                format_func=lambda k: rec_target_opts[k],
                horizontal=True,
                key="tab2_rec_target_radio",
            )
            st.session_state.recommendations_target = chosen_target

            c_rec_btn, c_rec_info = st.columns([1.4, 2.6])
            if c_rec_btn.button(
                "✨ Подобрать 10 рекомендаций (OpenAlex)",
                type="primary",
                use_container_width=True,
                key="tab2_fetch_recommendations_btn",
            ):
                p_bar = st.progress(0.0, text="Запуск подбора CTA Recommendations...")
                try:
                    recs, rec_meta = cta_rec.generate_cta_recommendations(
                        st.session_state.parsed_blocks,
                        article_doi=st.session_state.meta.get("doi", ""),
                        top_n=10,
                        progress_callback=lambda frac, txt: p_bar.progress(min(1.0, max(0.0, frac)), text=txt),
                    )
                    p_bar.empty()
                    if rec_meta.get("error"):
                        st.warning(rec_meta["error"])
                    else:
                        st.session_state.cta_recommendations = recs
                        st.session_state.cta_recommendations_meta = rec_meta
                        st.success(f"Подобрано рекомендаций: {len(recs)} (тема: {rec_meta.get('topic_name', '')}).")
                        st.rerun()
                except Exception as e:
                    p_bar.empty()
                    st.error(f"Ошибка OpenAlex: {e}")

            cur_recs = st.session_state.get("cta_recommendations", [])
            rec_meta = st.session_state.get("cta_recommendations_meta", {})
            with c_rec_info:
                if cur_recs:
                    st.info(
                        f"Готово: **{len(cur_recs)}** статей • Тема: **{rec_meta.get('topic_name', '—')}** • "
                        f"Период: `{rec_meta.get('date_from', '')}` — `{rec_meta.get('date_to', '')}` "
                        f"(по {rec_meta.get('seed_refs_used', 0)} ссылкам после Introduction)."
                    )
                else:
                    st.caption("Нажмите кнопку слева после проверки DOI в References, чтобы сформировать блок для PDF.")

            if cur_recs:
                with st.expander(f"Предпросмотр CTA Recommendations ({len(cur_recs)})", expanded=False):
                    del_rec_idx = None
                    for r_i, rec in enumerate(cur_recs):
                        rc1, rc2 = st.columns([10, 1])
                        conn_s = ", ".join(f"[{n}]" for n in rec.get("connected_refs", []))
                        oa_tag = " 🔓 OA" if rec.get("is_oa") else ""
                        pub_s = f" ({rec['publisher']})" if rec.get("publisher") and rec["publisher"].lower() not in str(rec.get("venue", "")).lower() else ""
                        rc1.markdown(
                            f"**{r_i + 1}. {rec['title']}**{oa_tag}  \n"
                            f"*{rec.get('authors', '')}* — {rec.get('venue', '')}{pub_s} — "
                            f"`doi:{rec.get('doi', '')}`"
                            + (f" • Connected via References {conn_s}" if conn_s else "")
                        )
                        if rc2.button("🗑️", key=f"del_rec_{r_i}", help="Убрать эту рекомендацию"):
                            del_rec_idx = r_i
                    if del_rec_idx is not None:
                        st.session_state.cta_recommendations.pop(del_rec_idx)
                        st.rerun()

        st.divider()
        st.subheader("Проверка списка литературы (DOI → CTA)")

        bib_pending = [
            (idx, b) for idx, b in enumerate(ref_blocks, start=1)
            if (b.get("cta_ref_info") or {}).get("status") == "bib_pending"
        ]
        not_found = [
            (idx, b) for idx, b in enumerate(ref_blocks, start=1)
            if (b.get("cta_ref_info") or {}).get("status") == "not_found"
        ]
        incomplete = [
            (idx, b) for idx, b in enumerate(ref_blocks, start=1)
            if (b.get("cta_ref_info") or {}).get("status") == "incomplete"
        ]
        duplicates = [
            (idx, b) for idx, b in enumerate(ref_blocks, start=1)
            if (b.get("cta_ref_info") or {}).get("duplicate_of")
        ]

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Всего References", len(ref_blocks))
        m2.metric("На проверке (библ. поиск)", len(bib_pending))
        m3.metric("Не найден DOI / неполные", len(not_found) + len(incomplete))
        m4.metric("Дубликаты", len(duplicates))

        if bib_pending:
            st.warning("Ниже ссылки без явного DOI, найденные через библиографический поиск Crossref. Проверьте соответствие и примите или отклоните форматирование:")
            for ref_num, b in bib_pending:
                info = b["cta_ref_info"]
                with st.container(border=True):
                    st.markdown(f"**[{ref_num}] (абзац #{b['id']})** — найден DOI: `{info.get('doi', '')}`")
                    st.caption("Исходная ссылка:")
                    st.text(info.get("original_raw", ""))
                    st.caption("Предложенный формат CTA:")
                    st.markdown(info.get("formatted_raw", ""))
                    c_acc, c_rej, _ = st.columns([1, 1, 3])
                    if c_acc.button("✅ Принять", key=f"acc_ref_{b['id']}", use_container_width=True):
                        cta_doi.accept_bibliographic_ref(b)
                        st.rerun()
                    if c_rej.button("❌ Отклонить (вернуть оригинал)", key=f"rej_ref_{b['id']}", use_container_width=True):
                        cta_doi.reject_bibliographic_ref(b)
                        st.rerun()

        if incomplete or not_found or duplicates:
            with st.expander("Проблемные ссылки (не найден DOI, неполные метаданные, дубликаты)", expanded=True):
                for ref_num, b in incomplete:
                    info = b["cta_ref_info"]
                    miss = ", ".join(info.get("missing_fields", []))
                    with st.container(border=True):
                        st.warning(f"**[{ref_num}] (абзац #{b['id']}):** неполные метаданные ({miss}) — оставлен исходный текст. Проверьте вручную (возможна книга/тезисы).")
                        st.caption(b["raw_text"])
                        c_in, c_btn = st.columns([3, 1])
                        manual_doi = c_in.text_input(
                            "DOI (в любом формате)",
                            value=info.get("doi", ""),
                            key=f"man_doi_inc_{b['id']}",
                            label_visibility="collapsed",
                            placeholder="Вставьте DOI (10.xxx/yyy, doi:... или https://doi.org/...)",
                        )
                        if c_btn.button("🔄 Подтянуть из Crossref", key=f"btn_doi_inc_{b['id']}", use_container_width=True):
                            ok, msg = cta_doi.apply_manual_doi_to_block(b, manual_doi, st.session_state.parsed_blocks)
                            if ok:
                                st.session_state.parser_last_msg = msg
                                st.rerun()
                            else:
                                st.error(msg)

                for ref_num, b in not_found:
                    info = b["cta_ref_info"]
                    with st.container(border=True):
                        st.error(f"**[{ref_num}] (абзац #{b['id']}):** DOI не найден или Crossref не ответил — оставлен исходный текст.")
                        st.caption(b["raw_text"])
                        c_in, c_btn = st.columns([3, 1])
                        manual_doi = c_in.text_input(
                            "DOI (в любом формате)",
                            value=info.get("doi", ""),
                            key=f"man_doi_nf_{b['id']}",
                            label_visibility="collapsed",
                            placeholder="Вставьте DOI (10.xxx/yyy, doi:... или https://doi.org/...)",
                        )
                        if c_btn.button("🔄 Подтянуть из Crossref", key=f"btn_doi_nf_{b['id']}", use_container_width=True):
                            ok, msg = cta_doi.apply_manual_doi_to_block(b, manual_doi, st.session_state.parsed_blocks)
                            if ok:
                                st.session_state.parser_last_msg = msg
                                st.rerun()
                            else:
                                st.error(msg)

                for ref_num, b in duplicates:
                    orig_n = b["cta_ref_info"]["duplicate_of"]
                    st.info(f"**[{ref_num}] (абзац #{b['id']}):** возможный дубликат ссылки **[{orig_n}]**.")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

def extract_all_emails_from_blocks(blocks: list[dict]) -> list[str]:
    """Собирает все уникальные email-адреса из распарсенных блоков и сносок в порядке появления."""
    seen: set[str] = set()
    emails: list[str] = []
    for b in blocks:
        texts = [b.get("raw_text", "")]
        for fn_obj in b.get("footnotes", []):
            texts.append(fn_obj.get("typst_text", ""))
        for txt in texts:
            for m in _EMAIL_RE.findall(str(txt or "")):
                key = m.lower()
                if key not in seen:
                    seen.add(key)
                    emails.append(m)
    return emails


def render_tab_metadata():
    meta_gen = st.session_state.get("meta_gen", 0)
    with st.form(f"form_meta_{meta_gen}"):
        m = st.session_state.meta
        c1, c2, c3, c4 = st.columns(4)
        a_type = c1.selectbox("Тип статьи", ARTICLE_TYPES, index=ARTICLE_TYPES.index(m["article_type"]))
        year = c2.number_input("Год", value=int(m["year"]), step=1)
        vol = c3.text_input("Том (vol.)", value=m["vol"])
        issue = c4.text_input("Номер (No.)", value=m["issue"])

        doi = f"10.15826/chimtech.{issue.strip()}"

        c5, c6 = st.columns([3, 1])
        title = c5.text_input("Название статьи", value=m["title"], key=f"meta_title_{meta_gen}")
        sdg = c6.selectbox(
            "SDG (иконка 2×2 см)",
            options=list(range(1, 18)),
            index=int(m["sdg_number"]) - 1,
            format_func=lambda x: f"{x} — {SDG_NAMES[str(x)]}" if str(x) in SDG_NAMES else str(x),
        )

        d1, d2, d3, d4 = st.columns(4)
        rec = d1.date_input("Received", value=parse_iso_date(m["received"]))
        rev = d2.date_input("Revised", value=parse_iso_date(m["revised"]))
        acc = d3.date_input("Accepted", value=parse_iso_date(m["accepted"]))
        avl = d4.date_input("Available online (= CrossMark date)", value=parse_iso_date(m["available_online"]))
        st.caption(f"DOI: `{doi}` | CrossMark URL: `{build_crossmark_url(doi, avl.isoformat())}`")

        s1, s2, s3 = st.columns(3)
        has_supp = s1.checkbox("Показать Supplementary materials", value=bool(m.get("has_supp", False)))
        has_peer = s2.checkbox("Показать Transparent peer-review", value=bool(m.get("has_peer_review", False)))
        curr_art_type = str(m.get("article_type", "")).strip().upper()
        prev_art_type = st.session_state.get("_prev_article_type_for_toc")
        
        if prev_art_type != curr_art_type:
            m["include_toc"] = curr_art_type in ("FOCUS REVIEW", "REVIEW")
            st.session_state["include_toc_cb"] = m["include_toc"]
            st.session_state["_prev_article_type_for_toc"] = curr_art_type
        
        include_toc = s3.checkbox("Собрать оглавление (0. Contents)", key="include_toc_cb")
        m["include_toc"] = include_toc


        st.subheader("Аффилиации")
        col_aff_ed, col_aff_prev = st.columns([2.2, 1])
        with col_aff_ed:
            ed_affils = st.data_editor(
                st.session_state.affiliations_df,
                num_rows="dynamic",
                use_container_width=True,
                key=f"ed_affils_{meta_gen}",
            )
        with col_aff_prev:
            st.caption("Предпросмотр спарсенного фрагмента (Affiliations)")
            with st.container(height=210, border=True):
                if st.session_state.raw_affils_preview:
                    st.text(st.session_state.raw_affils_preview)
                else:
                    st.caption("Назначьте роль `Affiliations` на вкладке 2, чтобы увидеть здесь исходный текст.")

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
                    "has_supp": has_supp,
                    "has_peer_review": has_peer,
                    "include_toc": include_toc,
                })
                st.session_state.affiliations_df = ed_affils
                st.success("Метаданные и аффилиации сохранены.")

    st.divider()
    st.subheader("Авторы и соавторы (аффилиации, CRediT и до 2 email)")
    avail_letters = [str(x).strip() for x in st.session_state.affiliations_df["letter"].dropna().tolist() if str(x).strip()]

    col_auth_ed, col_auth_prev = st.columns([2.2, 1])
    with col_auth_prev:
        st.caption("Предпросмотр спарсенного фрагмента (Authors)")
        with st.container(height=360, border=True):
            found_emails = extract_all_emails_from_blocks(st.session_state.parsed_blocks)
            if st.session_state.raw_authors_preview:
                preview_txt = st.session_state.raw_authors_preview
                if found_emails:
                    preview_txt += "\n\n" + ", ".join(found_emails)
                st.text(preview_txt)
            elif found_emails:
                st.text(", ".join(found_emails))
            else:
                st.caption("Назначьте роль `Authors` на вкладке 2, чтобы увидеть здесь исходный текст.")


    with col_auth_ed:
        move_up_idx = None
        move_down_idx = None
        delete_idx = None
        n_authors = len(st.session_state.authors)
        a_gen = st.session_state.get("authors_gen", 0)

        for idx, auth in enumerate(st.session_state.authors):
            header_name = f"{auth.get('first_name', '')} {auth.get('last_name', '')}".strip() or "Новый автор"
            with st.expander(f"Автор {idx + 1}: {header_name}", expanded=True):
                b1, b2, b3, _ = st.columns([0.6, 0.6, 0.6, 4.2])
                if b1.button("⬆️", key=f"auth_up_{a_gen}_{idx}", disabled=(idx == 0), help="Переместить выше"):
                    move_up_idx = idx
                if b2.button("⬇️", key=f"auth_dn_{a_gen}_{idx}", disabled=(idx == n_authors - 1), help="Переместить ниже"):
                    move_down_idx = idx
                if b3.button("🗑️", key=f"auth_del_{a_gen}_{idx}", disabled=(n_authors <= 1), help="Удалить автора"):
                    delete_idx = idx

                r1c1, r1c2, r1c3, r1c4 = st.columns([2, 1, 2, 2])
                auth["first_name"] = r1c1.text_input("First Name / Initial", value=auth.get("first_name", ""), key=f"a_fn_{a_gen}_{idx}")
                auth["middle_initial"] = r1c2.text_input("Second Initial", value=auth.get("middle_initial", ""), key=f"a_mi_{a_gen}_{idx}")
                auth["last_name"] = r1c3.text_input("Family Name", value=auth.get("last_name", ""), key=f"a_ln_{a_gen}_{idx}")
                auth["orcid"] = r1c4.text_input("ORCID", value=auth.get("orcid", ""), key=f"a_orc_{a_gen}_{idx}")

                r2c1, r2c2 = st.columns(2)
                default_aff = [x for x in auth.get("affil_letters", []) if x in avail_letters]
                auth["affil_letters"] = r2c1.multiselect("Аффилиации", options=avail_letters, default=default_aff, key=f"a_aff_{a_gen}_{idx}")
                auth["credit_roles"] = r2c2.multiselect("CRediT роли", options=CREDIT_ROLES, default=auth.get("credit_roles", []), key=f"a_cred_{a_gen}_{idx}")

                r3c1, r3c2, r3c3 = st.columns([1, 2, 2])
                auth["is_corr"] = r3c1.checkbox("Corresponding", value=bool(auth.get("is_corr", False)), key=f"a_corr_{a_gen}_{idx}")
                auth["email_1"] = r3c2.text_input("Email 1", value=auth.get("email_1", ""), key=f"a_em1_{a_gen}_{idx}")
                auth["email_2"] = r3c3.text_input("Email 2 (опционально)", value=auth.get("email_2", ""), key=f"a_em2_{a_gen}_{idx}")

        if move_up_idx is not None:
            st.session_state.authors[move_up_idx - 1], st.session_state.authors[move_up_idx] = (
                st.session_state.authors[move_up_idx],
                st.session_state.authors[move_up_idx - 1],
            )
            _clear_author_widget_keys()
            st.rerun()
        if move_down_idx is not None:
            st.session_state.authors[move_down_idx + 1], st.session_state.authors[move_down_idx] = (
                st.session_state.authors[move_down_idx],
                st.session_state.authors[move_down_idx + 1],
            )
            _clear_author_widget_keys()
            st.rerun()
        if delete_idx is not None:
            st.session_state.authors.pop(delete_idx)
            _clear_author_widget_keys()
            st.rerun()

        if st.button("➕ Добавить соавтора", type="primary"):
            st.session_state.authors.append({
                "first_name": "", "middle_initial": "", "last_name": "",
                "affil_letters": [], "orcid": "", "is_corr": False,
                "email_1": "", "email_2": "", "credit_roles": [],
            })
            st.rerun()


def render_tab_front_matter():
    fm_gen = st.session_state.get("fm_gen", 0)
    with st.form(f"form_front_matter_{fm_gen}"):
        fm = st.session_state.front_matter
        abstract = st.text_area("Abstract", value=fm["abstract"], height=160, key=f"fm_abs_{fm_gen}")
        keywords = st.text_input("Keywords (через точку с запятой, не более 6)", value=fm["keywords"], key=f"fm_kw_{fm_gen}")
        funding = st.text_area("Funding (оставьте 'None.', если нет грантов)", value=fm["funding"], height=70, key=f"fm_fnd_{fm_gen}")

        st.subheader("Key findings (3–5 пунктов)")
        kfs = list(fm.get("key_findings", ["", "", "", "", ""]))
        while len(kfs) < 5:
            kfs.append("")
        new_kfs = [st.text_input(f"Key finding {i + 1}", value=kfs[i], key=f"kf_{fm_gen}_{i}") for i in range(5)]

        if st.form_submit_button("Apply", type="primary"):
            st.session_state.front_matter.update({
                "abstract": abstract,
                "keywords": keywords,
                "funding": funding,
                "key_findings": new_kfs,
            })
            st.success("Abstract, Keywords, Key findings и Funding сохранены.")
            

def _attach_uploaded_media_batch(files: list, target_list: list[dict], width_cm: float, position: str) -> tuple[int, list[str]]:
    sorted_files = sorted(files, key=lambda f: natural_sort_key(f.name))
    warnings = []
    added_count = 0

    for f in sorted_files:
        ok_dpi, dpi_val = validate_image_dpi(f.getvalue())
        if not ok_dpi and dpi_val > 0:
            warnings.append(f"{f.name}: разрешение {dpi_val} dpi (рекомендуется ≥ 300 dpi).")
        path = save_uploaded_asset(f)

        slot = next((item for item in target_list if not item.get("path")), None)
        if slot is None:
            slot = next((item for item in target_list if item.get("auto_extracted")), None)

        if slot is not None:
            slot["path"] = path
            slot["width_cm"] = round(float(width_cm), 1)
            slot["position"] = position
            slot["auto_extracted"] = False
        else:
            target_list.append({
                "path": path,
                "width_cm": round(float(width_cm), 1),
                "position": position,
                "caption": "",
                "auto_extracted": False,
            })
        added_count += 1

    return added_count, warnings


def render_tab_media_and_tables():
    is_two_col = st.session_state.theme.get("layout_mode", "2 колонки") == "2 колонки"
    span_opts = ["1 колонка", "2 колонки (вся ширина)"] if is_two_col else ["14 см", "18 см (широкий)"]
    default_fig_w = 8.5 if is_two_col else 14.0
    m_gen = st.session_state.get("media_gen", 0)

    with st.form("form_add_figure"):
        st.subheader("Добавить рисунки (поддерживается пакетная загрузка)")
        fig_files = st.file_uploader(
            "Файлы (PNG/JPG/SVG) — можно выбрать сразу несколько, они автоматически привяжутся к подписям с вкладки 2 (или заменят автоизвлечённые из .docx)",
            type=["png", "jpg", "jpeg", "svg"],
            accept_multiple_files=True,
        )
        c1, c2 = st.columns(2)
        f_width = c1.number_input("Ширина по умолчанию (см, пропорции авто)", min_value=6.0, max_value=18.0, value=default_fig_w, step=0.1, format="%.1f")
        f_pos = c2.selectbox("Позиция на странице (исключает разрыв текста)", ["top", "bottom"])

        if st.form_submit_button("Добавить рисунки", type="primary"):
            if fig_files:
                cnt, warns = _attach_uploaded_media_batch(fig_files, st.session_state.figures, f_width, f_pos)
                for w in warns:
                    st.warning(w)
                st.success(f"Загружено рисунков: {cnt}.")
                st.rerun()

    if st.session_state.figures:
        st.subheader("Настройки добавленных рисунков")
        del_idx, up_idx, dn_idx = None, None, None
        n_figs = len(st.session_state.figures)

        for idx, fig in enumerate(st.session_state.figures):
            c_thumb, c1, c2, c3, c_act = st.columns([1.0, 2.7, 1.1, 1.1, 1.2])
            with c_thumb:
                if fig.get("path") and os.path.exists(fig["path"]):
                    st.image(fig["path"], caption=f"Fig {idx + 1}", use_container_width=True)
                    px_info = _get_image_px_info(fig["path"])
                    if fig.get("auto_extracted"):
                        st.caption(f"Извлечено из .docx ({px_info}) — можно использовать")
                    elif px_info:
                        st.caption(f"Файл: {px_info}")
                    repl_up = st.file_uploader(
                        f"Заменить Fig {idx + 1}",
                        type=["png", "jpg", "jpeg", "svg"],
                        key=f"repl_fig_up_{m_gen}_{idx}",
                        label_visibility="collapsed",
                    )
                    if repl_up is not None and st.session_state.get(f"last_repl_fig_{m_gen}_{idx}") != repl_up.file_id:
                        fig["path"] = save_uploaded_asset(repl_up)
                        fig["auto_extracted"] = False
                        st.session_state[f"last_repl_fig_{m_gen}_{idx}"] = repl_up.file_id
                        st.rerun()
                else:
                    st.warning(f"Fig {idx + 1}: нет файла")
                    single_up = st.file_uploader(f"Загрузить Fig {idx + 1}", type=["png", "jpg", "jpeg", "svg"], key=f"single_fig_up_{m_gen}_{idx}", label_visibility="collapsed")
                    if single_up is not None:
                        fig["path"] = save_uploaded_asset(single_up)
                        fig["auto_extracted"] = False
                        st.rerun()

            fig["caption"] = c1.text_input(f"Подпись Figure {idx + 1}", value=fig.get("caption", ""), key=f"fc_{m_gen}_{idx}")
            fig["landscape"] = c1.checkbox(
                "Альбомный формат (отдельная стр.)",
                value=bool(fig.get("landscape", False)),
                key=f"fl_{m_gen}_{idx}",
                help="Эта опция должна быть активна только для больших и широких рисунков. Размер подбирается автоматически на весь лист.",
            )
            max_fig_w = 26.0 if fig["landscape"] else 18.0
            curr_w = min(float(fig.get("width_cm", default_fig_w)), max_fig_w)
            fig["width_cm"] = round(float(c2.number_input(
                f"Ширина Fig {idx + 1} (см)",
                min_value=6.0,
                max_value=max_fig_w,
                value=curr_w,
                step=0.1,
                format="%.1f",
                key=f"fw_{m_gen}_{idx}",
                disabled=fig["landscape"],
            )), 1)
            fig["position"] = c3.selectbox(
                f"Позиция Fig {idx + 1}",
                ["top", "bottom"],
                index=0 if fig.get("position", "top") == "top" else 1,
                key=f"fp_{m_gen}_{idx}",
                disabled=fig["landscape"],
            )

            with c_act:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                ba, bb, bc = st.columns(3)
                if ba.button("⬆️", key=f"up_fig_{m_gen}_{idx}", disabled=(idx == 0), help="Выше"):
                    up_idx = idx
                if bb.button("⬇️", key=f"dn_fig_{m_gen}_{idx}", disabled=(idx == n_figs - 1), help="Ниже"):
                    dn_idx = idx
                if bc.button("🗑️", key=f"del_fig_{m_gen}_{idx}", help=f"Удалить Figure {idx + 1}"):
                    del_idx = idx

        if up_idx is not None:
            st.session_state.figures[up_idx - 1], st.session_state.figures[up_idx] = st.session_state.figures[up_idx], st.session_state.figures[up_idx - 1]
            _bump_ui_generations(media=True)
            st.rerun()
        if dn_idx is not None:
            st.session_state.figures[dn_idx + 1], st.session_state.figures[dn_idx] = st.session_state.figures[dn_idx], st.session_state.figures[dn_idx + 1]
            _bump_ui_generations(media=True)
            st.rerun()
        if del_idx is not None:
            st.session_state.figures.pop(del_idx)
            _bump_ui_generations(media=True)
            st.rerun()

    if has_scheme_mentions(st.session_state.parsed_blocks, st.session_state.schemes):
        st.divider()
        with st.form("form_add_scheme"):
            st.subheader("Добавить схемы (обнаружены упоминания Scheme/Схема в тексте)")
            sch_files = st.file_uploader(
                "Файлы схем (PNG/JPG/SVG) — поддерживается пакетная загрузка",
                type=["png", "jpg", "jpeg", "svg"],
                accept_multiple_files=True,
            )
            c1, c2 = st.columns(2)
            s_width = c1.number_input("Ширина схемы по умолчанию (см, пропорции авто)", min_value=6.0, max_value=18.0, value=default_fig_w, step=0.1, format="%.1f")
            s_pos = c2.selectbox("Позиция схемы на странице", ["top", "bottom"])

            if st.form_submit_button("Добавить схемы", type="primary"):
                if sch_files:
                    cnt, warns = _attach_uploaded_media_batch(sch_files, st.session_state.schemes, s_width, s_pos)
                    for w in warns:
                        st.warning(w)
                    st.success(f"Загружено схем: {cnt}.")
                    st.rerun()

        if st.session_state.schemes:
            st.subheader("Настройки добавленных схем")
            del_s_idx, up_s_idx, dn_s_idx = None, None, None
            n_schs = len(st.session_state.schemes)

            for idx, sch in enumerate(st.session_state.schemes):
                c_thumb, c1, c2, c3, c_act = st.columns([1.0, 2.7, 1.1, 1.1, 1.2])
                with c_thumb:
                    if sch.get("path") and os.path.exists(sch["path"]):
                        st.image(sch["path"], caption=f"Sch {idx + 1}", use_container_width=True)
                        px_info = _get_image_px_info(sch["path"])
                        if sch.get("auto_extracted"):
                            st.caption(f"Извлечено из .docx ({px_info}) — можно использовать")
                        elif px_info:
                            st.caption(f"Файл: {px_info}")
                        repl_s_up = st.file_uploader(
                            f"Заменить Sch {idx + 1}",
                            type=["png", "jpg", "jpeg", "svg"],
                            key=f"repl_sch_up_{m_gen}_{idx}",
                            label_visibility="collapsed",
                        )
                        if repl_s_up is not None and st.session_state.get(f"last_repl_sch_{m_gen}_{idx}") != repl_s_up.file_id:
                            sch["path"] = save_uploaded_asset(repl_s_up)
                            sch["auto_extracted"] = False
                            st.session_state[f"last_repl_sch_{m_gen}_{idx}"] = repl_s_up.file_id
                            st.rerun()
                    else:
                        st.warning(f"Sch {idx + 1}: нет файла")
                        single_s_up = st.file_uploader(f"Загрузить Sch {idx + 1}", type=["png", "jpg", "jpeg", "svg"], key=f"single_sch_up_{m_gen}_{idx}", label_visibility="collapsed")
                        if single_s_up is not None:
                            sch["path"] = save_uploaded_asset(single_s_up)
                            sch["auto_extracted"] = False
                            st.rerun()

                sch["caption"] = c1.text_input(f"Подпись Scheme {idx + 1}", value=sch.get("caption", ""), key=f"sc_{m_gen}_{idx}")
                sch["landscape"] = c1.checkbox(
                    "Альбомный формат (отдельная стр.)",
                    value=bool(sch.get("landscape", False)),
                    key=f"sl_{m_gen}_{idx}",
                    help="Эта опция должна быть активна только для больших и широких схем. Размер подбирается автоматически на весь лист.",
                )
                max_sch_w = 26.0 if sch["landscape"] else 18.0
                curr_w = min(float(sch.get("width_cm", default_fig_w)), max_sch_w)
                sch["width_cm"] = round(float(c2.number_input(
                    f"Ширина Scheme {idx + 1} (см)",
                    min_value=6.0,
                    max_value=max_sch_w,
                    value=curr_w,
                    step=0.1,
                    format="%.1f",
                    key=f"sw_{m_gen}_{idx}",
                    disabled=sch["landscape"],
                )), 1)
                sch["position"] = c3.selectbox(
                    f"Позиция Scheme {idx + 1}",
                    ["top", "bottom"],
                    index=0 if sch.get("position", "top") == "top" else 1,
                    key=f"sp_{m_gen}_{idx}",
                    disabled=sch["landscape"],
                )

                with c_act:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    ba, bb, bc = st.columns(3)
                    if ba.button("⬆️", key=f"up_sch_{m_gen}_{idx}", disabled=(idx == 0), help="Выше"):
                        up_s_idx = idx
                    if bb.button("⬇️", key=f"dn_sch_{m_gen}_{idx}", disabled=(idx == n_schs - 1), help="Ниже"):
                        dn_s_idx = idx
                    if bc.button("🗑️", key=f"del_sch_{m_gen}_{idx}", help=f"Удалить Scheme {idx + 1}"):
                        del_s_idx = idx

            if up_s_idx is not None:
                st.session_state.schemes[up_s_idx - 1], st.session_state.schemes[up_s_idx] = st.session_state.schemes[up_s_idx], st.session_state.schemes[up_s_idx - 1]
                _bump_ui_generations(media=True)
                st.rerun()
            if dn_s_idx is not None:
                st.session_state.schemes[dn_s_idx + 1], st.session_state.schemes[dn_s_idx] = st.session_state.schemes[dn_s_idx], st.session_state.schemes[dn_s_idx + 1]
                _bump_ui_generations(media=True)
                st.rerun()
            if del_s_idx is not None:
                st.session_state.schemes.pop(del_s_idx)
                _bump_ui_generations(media=True)
                st.rerun()

    if st.session_state.tables:
        st.divider()
        st.subheader("Таблицы из документа")
        del_tbl_idx = None
        for idx, tbl in enumerate(st.session_state.tables):
            tc_hdr, tc_del = st.columns([6, 1])
            tc_hdr.markdown(f"**Table {idx + 1}**")
            if tc_del.button("🗑️ Удалить", key=f"del_tbl_{m_gen}_{idx}", help=f"Удалить Table {idx + 1}"):
                del_tbl_idx = idx

            tbl_rows = tbl.get("raw_rows") or tbl.get("rows") or []
            has_many_rows = len(tbl_rows) > 6
            fs_opts = ["Авто", "8.5 pt", "8.0 pt", "7.5 pt", "7.0 pt", "6.5 pt", "6.0 pt"]
            if has_many_rows:
                c1, c2, c3, c4 = st.columns([1.8, 1.4, 1.3, 1.5])
            else:
                c1, c2, c3 = st.columns([2, 1.5, 1.5])
            is_land_tbl = bool(tbl.get("landscape", False))
            s_idx = 1 if tbl.get("span") == "2 колонки (вся ширина)" else 0
            t_span = c1.selectbox(
                f"Ширина Table {idx + 1}",
                span_opts,
                index=s_idx,
                key=f"ts_{m_gen}_{idx}",
                disabled=is_land_tbl,
            )
            tbl["span"] = "2 колонки (вся ширина)" if ("2 колонки" in t_span or "18 см" in t_span) else "1 колонка"
            tbl["position"] = c2.selectbox(
                f"Позиция Table {idx + 1}",
                ["top", "bottom"],
                index=0 if tbl.get("position", "top") == "top" else 1,
                key=f"tp_{m_gen}_{idx}",
                disabled=is_land_tbl,
            )
            curr_fs = tbl.get("font_size", "Авто")
            tbl["font_size"] = c3.selectbox(
                f"Шрифт Table {idx + 1}",
                fs_opts,
                index=fs_opts.index(curr_fs) if curr_fs in fs_opts else 0,
                key=f"tfs_{m_gen}_{idx}",
            )
            if has_many_rows:
                with c4:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    tbl["zebra"] = st.checkbox(
                        "Заливка через строку",
                        value=bool(tbl.get("zebra", False)),
                        key=f"tz_{m_gen}_{idx}",
                    )
            else:
                tbl["zebra"] = False
            tbl["caption"] = st.text_input(f"Подпись Table {idx + 1}", value=tbl.get("caption", ""), key=f"tc_{m_gen}_{idx}")
            tbl["landscape"] = st.checkbox(
                "Альбомный формат (отдельная стр.)",
                value=is_land_tbl,
                key=f"tl_{m_gen}_{idx}",
                help="Для широких таблиц с большим числом колонок. Таблица разворачивается на всю ширину альбомного листа и при необходимости переносится на следующую альбомную страницу.",
            )
            tbl["footnote"] = st.text_input(f"Сноска Table {idx + 1}", value=tbl.get("footnote", ""), key=f"tf_{m_gen}_{idx}")

            with st.expander(f"✏️ Редактировать ячейки Table {idx + 1}", expanded=False):
                raw_rows = tbl.get("raw_rows") or tbl.get("rows") or []
                if raw_rows:
                    ncols = max(len(r) for r in raw_rows)
                    padded = [list(r) + [""] * (ncols - len(r)) for r in raw_rows]
                    df_tbl = pd.DataFrame(padded, columns=[f"Col {c + 1}" for c in range(ncols)])
                    ed_tbl = st.data_editor(df_tbl, num_rows="dynamic", use_container_width=True, key=f"tbl_cells_ed_{m_gen}_{idx}")
                    bc1, bc2 = st.columns([1.2, 1.4])
                    if bc1.button(f"Сохранить ячейки Table {idx + 1}", key=f"save_tbl_cells_{m_gen}_{idx}"):
                        old_raw = tbl.get("raw_rows") or []
                        old_typ = tbl.get("rows") or []
                        new_raw = [["" if pd.isna(v) else str(v).strip() for v in row] for row in ed_tbl.values.tolist()]
                        new_typ = []
                        for r_i, row in enumerate(new_raw):
                            t_row = []
                            for c_i, val in enumerate(row):
                                if (
                                    r_i < len(old_raw)
                                    and c_i < len(old_raw[r_i])
                                    and r_i < len(old_typ)
                                    and c_i < len(old_typ[r_i])
                                    and str(old_raw[r_i][c_i]).strip() == val
                                ):
                                    t_row.append(old_typ[r_i][c_i])
                                else:
                                    t_row.append(escape_typst(val))
                            new_typ.append(t_row)
                        if len(new_raw) != len(old_raw) or (new_raw and old_raw and len(new_raw[0]) != len(old_raw[0])):
                            tbl["spans"] = {}
                        tbl["raw_rows"] = new_raw
                        tbl["rows"] = new_typ
                        st.success(f"Ячейки Table {idx + 1} обновлены.")
                    if bc2.button(f"🧪 Автоиндексы (хим. формулы) в Table {idx + 1}", key=f"chem_tbl_cells_{m_gen}_{idx}"):
                        cur_rows = tbl.get("rows") or []
                        for r_i, row in enumerate(cur_rows):
                            for c_i, cell_typ in enumerate(row):
                                mk = auto_format_chem_markup(typst_to_proof_markup(cell_typ))
                                cur_rows[r_i][c_i] = proof_markup_to_typst(mk)
                        st.success(f"Химические индексы в Table {idx + 1} оформлены.")
                        st.rerun()

        if del_tbl_idx is not None:
            st.session_state.tables.pop(del_tbl_idx)
            _bump_ui_generations(media=True)
            st.rerun()

    st.divider()
    st.subheader("Редактор уравнений (MathLive + автоопределённые формулы из .docx)")
    with st.expander("Открыть визуальный редактор формул (полная панель без каскадов)", expanded=False):
        components.html(
            """
            <script defer src="https://unpkg.com/mathlive"></script>
            <style>
              .eq-wrap { font-family: sans-serif; padding: 10px; border: 1px solid #ddd; border-radius: 6px; background: #fafafa; }
              .eq-bar { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 8px; }
              .eq-btn { padding: 4px 8px; font-size: 13px; border: 1px solid #ccc; border-radius: 4px; background: #fff; cursor: pointer; }
              .eq-btn:hover { background: #f0e4e4; border-color: #6B1D1D; }
              .eq-row { margin-top: 8px; display: flex; gap: 8px; align-items: center; }
            </style>
            <div class="eq-wrap">
              <div class="eq-bar" id="toolbar"></div>
              <math-field id="mf" style="width: 100%; min-height: 54px; font-size: 22px; padding: 8px; background: #fff; border: 1px solid #ccc; border-radius: 4px;">
                I = A_1 \\cdot e^{-t/\\tau_1} + A_2 \\cdot e^{-t/\\tau_2}
              </math-field>
              <div class="eq-row">
                <input id="latex_out" type="text" readonly style="flex: 1; padding: 6px; font-family: monospace; font-size: 13px; border: 1px solid #ccc; border-radius: 4px;" />
                <button onclick="navigator.clipboard.writeText(document.getElementById('latex_out').value)" style="padding: 6px 14px; cursor: pointer; border-radius: 4px; border: 1px solid #6B1D1D; background: #6B1D1D; color: white;">
                  Копировать LaTeX
                </button>
                <button onclick="document.getElementById('mf').value=''; document.getElementById('latex_out').value='';" style="padding: 6px 10px; cursor: pointer; border-radius: 4px; border: 1px solid #999; background: #eee;">
                  Очистить
                </button>
              </div>
            </div>
            <script>
              const buttons = [
                ["a/b", "\\\\frac{#0}{#1}"], ["xⁿ", "^{#0}"], ["xₙ", "_{#0}"], ["xₙᵐ", "_{#0}^{#1}"],
                ["√", "\\\\sqrt{#0}"], ["ⁿ√", "\\\\sqrt[#0]{#1}"], ["( )", "\\\\left(#0\\\\right)"], ["[ ]", "\\\\left[#0\\\\right]"],
                ["∑", "\\\\sum_{#0}^{#1}"], ["∫", "\\\\int_{#0}^{#1}"], ["∂", "\\\\partial "], ["mathrm", "\\\\mathrm{#0}"],
                ["→", "\\\\rightarrow "], ["⇌", "\\\\rightleftharpoons "], ["→(над)", "\\\\xrightarrow{#0}"], ["°C", "^\\\\circ\\\\mathrm{C}"],
                ["±", "\\\\pm "], ["×", "\\\\times "], ["·", "\\\\cdot "], ["≈", "\\\\approx "], ["≤", "\\\\leq "], ["≥", "\\\\geq "], ["≠", "\\\\neq "], ["∞", "\\\\infty "],
                ["α", "\\\\alpha "], ["β", "\\\\beta "], ["γ", "\\\\gamma "], ["δ", "\\\\delta "], ["Δ", "\\\\Delta "], ["ε", "\\\\varepsilon "],
                ["θ", "\\\\theta "], ["λ", "\\\\lambda "], ["μ", "\\\\mu "], ["ν", "\\\\nu "], ["π", "\\\\pi "], ["ρ", "\\\\rho "],
                ["σ", "\\\\sigma "], ["τ", "\\\\tau "], ["φ", "\\\\varphi "], ["ω", "\\\\omega "], ["Ω", "\\\\Omega "]
              ];
              window.addEventListener('DOMContentLoaded', () => {
                const mf = document.getElementById('mf');
                const out = document.getElementById('latex_out');
                const bar = document.getElementById('toolbar');
                const sync = () => { out.value = mf.value; };
                buttons.forEach(([label, tpl]) => {
                  const b = document.createElement('button');
                  b.className = 'eq-btn';
                  b.type = 'button';
                  b.textContent = label;
                  b.onclick = () => { mf.focus(); mf.insert(tpl); sync(); };
                  bar.appendChild(b);
                });
                mf.addEventListener('input', sync);
                setTimeout(sync, 400);
              });
            </script>
            """,
            height=340,
        )

    eq_blocks = [b for b in st.session_state.parsed_blocks if b["role"] == "Equation"]
    if eq_blocks:
        st.markdown("#### Выключные уравнения и реакции (пронумерованные)")
        eq_modes_map = {"LaTeX": "latex", "Изображение (DrawCad / ChemDraw)": "image", "Текст": "text"}
        eq_modes_rev = {v: k for k, v in eq_modes_map.items()}
        eq_mode_labels = list(eq_modes_map.keys())
        eq_to_delete_id = None
        eq_to_fig_id = None

        for i, b in enumerate(eq_blocks):
            lbl_val = normalize_eq_label(b.get("eq_label", i + 1))
            curr_mode = b.get("eq_mode", "latex")
            with st.container(border=True):
                h1, h2, h3, h4 = st.columns([1.1, 2.0, 1.5, 1.0])
                b["eq_label"] = normalize_eq_label(
                    h1.text_input("Номер (1, 5a, 5.1, 5')", value=lbl_val, key=f"eq_lbl_{b['id']}")
                )
                chosen_mode_lbl = h2.selectbox(
                    f"Тип уравнения #{b['id']}",
                    eq_mode_labels,
                    index=eq_mode_labels.index(eq_modes_rev.get(curr_mode, "LaTeX")),
                    key=f"eq_mode_{b['id']}",
                )
                mode = eq_modes_map[chosen_mode_lbl]
                b["eq_mode"] = mode
                with h3:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    b["eq_full_width"] = st.checkbox(
                        "На всю ширину (2 кол.)",
                        value=bool(b.get("eq_full_width", False)),
                        key=f"eq_fw_{b['id']}",
                        disabled=not is_two_col,
                    )
                with h4:
                    st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                    act_cols = st.columns(2 if mode == "image" else 1)
                    if mode == "image":
                        if act_cols[0].button("🖼️", key=f"eq_to_fig_{b['id']}", help="Перенести картинку в Рисунки и убрать из уравнений"):
                            eq_to_fig_id = b["id"]
                        if act_cols[1].button("🗑️", key=f"eq_del_{b['id']}", help="Удалить из уравнений (перевести в Ignore)"):
                            eq_to_delete_id = b["id"]
                    else:
                        if act_cols[0].button("🗑️", key=f"eq_del_{b['id']}", help="Удалить из уравнений (перевести в Ignore)"):
                            eq_to_delete_id = b["id"]

                if mode == "image":
                    ic1, ic2 = st.columns([1.4, 2.6])
                    default_eq_w = 8.0 if is_two_col else 12.0
                    curr_eq_w = min(18.0, max(4.0, float(b.get("eq_width_cm", default_eq_w))))
                    b["eq_width_cm"] = round(float(ic1.number_input(
                        "Ширина схемы (см)",
                        min_value=4.0,
                        max_value=18.0,
                        value=curr_eq_w,
                        step=0.5,
                        format="%.1f",
                        key=f"eq_w_{b['id']}",
                    )), 1)
                    with ic2:
                        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                        b["eq_num_in_img"] = st.checkbox(
                            "Номер уже внутри рисунка (не дублировать справа)",
                            value=bool(b.get("eq_num_in_img", False)),
                            key=f"eq_ni_{b['id']}",
                        )
                    img_p = b.get("eq_img_path", "")
                    if img_p and os.path.exists(img_p):
                        st.image(img_p, width=420)
                    else:
                        st.warning(f"⚠️ Уравнение ({b['eq_label']}): загрузите изображение схемы/реакции (PNG/SVG/JPG).")
                    up_eq_img = st.file_uploader(
                        f"Загрузить/заменить картинку для Equation ({b['eq_label']})",
                        type=["png", "jpg", "jpeg", "svg"],
                        key=f"eq_up_{b['id']}",
                    )
                    if up_eq_img is not None and st.session_state.get(f"last_eq_up_{b['id']}") != up_eq_img.file_id:
                        b["eq_img_path"] = save_uploaded_asset(up_eq_img)
                        b["math_failed"] = False
                        st.session_state[f"last_eq_up_{b['id']}"] = up_eq_img.file_id
                        st.rerun()
                elif mode == "text":
                    new_t = st.text_input(
                        f"Текст уравнения ({b['eq_label']}) [Typst]",
                        value=str(b.get("typst_text", "")),
                        key=f"eq_txt_{b['id']}",
                    )
                    b["typst_text"] = new_t
                    b["math_failed"] = not bool(new_t.strip())
                else:
                    ltx_val = str(b.get("latex", "")).strip()
                    if not ltx_val:
                        st.warning(f"⚠️ Уравнение ({b['eq_label']}) [абзац #{b['id']}] не распознано автоматически — вставьте LaTeX ниже:")
                    if b.get("img_b64"):
                        st.caption(f"Оригинал из .docx (Equation {b['eq_label']}):")
                        st.image(base64.b64decode(b["img_b64"]))
                    raw_in = st.text_input(
                        f"LaTeX уравнения ({b['eq_label']}) [#{b['id']}]",
                        value=ltx_val,
                        key=f"eq_ltx_{b['id']}",
                    )
                    b["latex"] = clean_mathtype_latex(raw_in)
                    b["math_failed"] = not bool(b["latex"].strip())
                    if b["latex"].strip():
                        st.latex(b["latex"])

        if eq_to_fig_id is not None:
            target_b = next((x for x in st.session_state.parsed_blocks if x["id"] == eq_to_fig_id), None)
            if target_b:
                img_p = target_b.get("eq_img_path", "")
                if img_p and os.path.exists(img_p):
                    empty_slot = next((item for item in st.session_state.figures if not item.get("path")), None)
                    if empty_slot is not None:
                        empty_slot["path"] = img_p
                        empty_slot["auto_extracted"] = True
                    else:
                        st.session_state.figures.append({
                            "path": img_p,
                            "width_cm": default_fig_w,
                            "position": "top",
                            "caption": "",
                            "auto_extracted": True,
                        })
                target_b["role"] = "Ignore"
            _bump_ui_generations(media=True)
            st.rerun()

        if eq_to_delete_id is not None:
            target_b = next((x for x in st.session_state.parsed_blocks if x["id"] == eq_to_delete_id), None)
            if target_b:
                target_b["role"] = "Ignore"
            st.rerun()
    else:
        st.info("Выключные уравнения не найдены. Назначьте нужному абзацу роль `Equation` на вкладке 2 или загрузите .docx с формулами Word/MathType/DrawCad.")

    blocks_with_inline = [b for b in st.session_state.parsed_blocks if b["role"] == "Body text" and b.get("inline_maths")]
    if blocks_with_inline:
        total_inline = sum(len(b["inline_maths"]) for b in blocks_with_inline)
        failed_inline = sum(1 for b in blocks_with_inline for im in b["inline_maths"] if not str(im.get("latex", "")).strip())
        with st.expander(f"Строчные формулы в тексте (всего: {total_inline}, требуют заполнения: {failed_inline})", expanded=(failed_inline > 0)):
            with st.form("form_inline_maths"):
                for b in blocks_with_inline:
                    snippet = b["raw_text"][:140] + ("..." if len(b["raw_text"]) > 140 else "")
                    st.caption(f"**Абзац #{b['id']}:** {snippet}")
                    for im in b["inline_maths"]:
                        im_ltx = str(im.get("latex", "")).strip()
                        prefix = "⚠️ " if not im_ltx else ""
                        if im.get("img_b64"):
                            st.image(base64.b64decode(im["img_b64"]))
                        raw_inl = st.text_input(
                            f"{prefix}Строчная формула #{im['idx'] + 1} (абзац #{b['id']})",
                            value=im_ltx,
                            key=f"inl_m_{b['id']}_{im['idx']}",
                        )
                        im["latex"] = clean_mathtype_latex(raw_inl)
                if st.form_submit_button("Apply (Сохранить строчные формулы)", type="primary"):
                    for b in blocks_with_inline:
                        for im in b["inline_maths"]:
                            im["failed"] = not bool(str(im.get("latex", "")).strip())
                    st.success("Строчные формулы сохранены.")

    st.divider()
    st.subheader("Контекстный предпросмотр (3 страницы вокруг рисунка/схемы/таблицы)")
    items = (
        [f"Figure {i + 1}" for i in range(len(st.session_state.figures))]
        + [f"Scheme {i + 1}" for i in range(len(st.session_state.schemes))]
        + [f"Table {i + 1}" for i in range(len(st.session_state.tables))]
    )
    if items:
        c_sel, c_btn = st.columns([3, 1])
        chosen_item = c_sel.selectbox("Выберите элемент для проверки окрестности:", items)
        if c_btn.button("Обновить превью PDF", type="primary", use_container_width=True):
            typ_src = build_typst_document(
                st.session_state.theme, st.session_state.meta, st.session_state.front_matter,
                st.session_state.authors, st.session_state.affiliations_df,
                st.session_state.parsed_blocks, st.session_state.figures,
                st.session_state.tables, st.session_state.disclaimers,
                schemes=st.session_state.schemes,
            )
            st.session_state.typst_source = typ_src
            try:
                clean_typ = sanitize_typst_source(typ_src)
                st.session_state.typst_source = clean_typ
                st.session_state.pdf_bytes = compile_typst_to_pdf(clean_typ)
                st.success("PDF успешно собран!")
            except Exception as e:
                st.error("Ошибка компиляции Typst:")
                st.code(repr(e) + "\n\n" + str(e), language="text")

        if st.session_state.pdf_bytes:
            render_pdf_context_pages(st.session_state.pdf_bytes, f"{chosen_item} •")

def render_tab_disclaimers():
    credit_pairs = aggregate_credit_from_authors(st.session_state.authors)
    st.subheader("Автоматически собранный CRediT (из вкладки Авторы)")
    if credit_pairs:
        preview_md = "; ".join([f"**{name}**: {roles_str}" for name, roles_str in credit_pairs]) + "."
        st.markdown(preview_md)
    else:
        st.info("Выберите роли CRediT в карточках авторов на вкладке 3.")

    disc_gen = st.session_state.get("disc_gen", 0)
    with st.form(f"form_disclaimers_{disc_gen}"):
        d = st.session_state.disclaimers
        d_supp = st.text_area("Supplementary materials", value=d["supplementary"], height=70, key=f"disc_supp_{disc_gen}")
        d_data = st.text_area("Data availability statement", value=d["data_availability"], height=70, key=f"disc_data_{disc_gen}")
        d_ack = st.text_area("Acknowledgments", value=d["acknowledgments"], height=70, key=f"disc_ack_{disc_gen}")
        d_coi = st.text_area("Conflict of interest", value=d["conflict_of_interest"], height=70, key=f"disc_coi_{disc_gen}")
        d_add = st.text_area("Additional information", value=d["additional_info"], height=70, key=f"disc_add_{disc_gen}")
        d_add_body_style = st.checkbox(
            "Оформить текст Additional information стилем Body (9.5 pt)",
            value=bool(d.get("additional_info_body_style", False)),
            key=f"disc_add_body_{disc_gen}",
        )

        if st.form_submit_button("Apply", type="primary"):
            for k, val in [
                ("supplementary", d_supp),
                ("data_availability", d_data),
                ("acknowledgments", d_ack),
                ("conflict_of_interest", d_coi),
                ("additional_info", d_add),
            ]:
                st.session_state.disclaimers[k] = val
                st.session_state.disclaimers[f"_{k}_raw_ref"] = val
                st.session_state.disclaimers[f"{k}_typst"] = " \\\n".join(
                    escape_typst(ln) for ln in val.splitlines()
                )
            st.session_state.disclaimers["additional_info_body_style"] = d_add_body_style
            st.success("Дисклеймеры сохранены.")

    st.divider()
    st.subheader("Фотографии авторов в Additional information (без подрисуночных подписей)")
    add_photos = st.session_state.disclaimers.setdefault("additional_photos", [])
    up_add_photos = st.file_uploader(
        "Добавить фото авторов (PNG/JPG) — можно выбрать сразу несколько",
        type=["png", "jpg", "jpeg"],
        accept_multiple_files=True,
        key=f"add_photos_up_{disc_gen}",
    )
    if up_add_photos:
        up_sig = tuple((f.file_id, f.name) for f in up_add_photos)
        if st.session_state.get("last_add_photos_sig") != up_sig:
            for f in up_add_photos:
                saved_p = save_uploaded_asset(f)
                add_photos.append({"path": saved_p, "width_cm": 2.5, "text": ""})
            st.session_state.last_add_photos_sig = up_sig
            st.rerun()

    if add_photos:
        del_ph_idx, up_ph_idx, dn_ph_idx = None, None, None
        n_ph = len(add_photos)
        for idx, ph in enumerate(add_photos):
            c_img, c_txt, c_w, c_act = st.columns([0.9, 3.3, 1.0, 1.0])
            with c_img:
                if ph.get("path") and os.path.exists(ph["path"]):
                    st.image(ph["path"], use_container_width=True)
                else:
                    st.warning("Файл не найден")
            ph["text"] = c_txt.text_area(
                f"Описание рядом с фото #{idx + 1} (обычный текст, опционально)",
                value=ph.get("text", ""),
                height=85,
                key=f"add_ph_txt_{disc_gen}_{idx}",
                placeholder="Оставьте пустым, чтобы вывести только фото без подписи, или введите биографию/описание автора...",
            )
            ph["width_cm"] = round(float(c_w.number_input(
                f"Ширина #{idx + 1} (см)",
                min_value=1.5,
                max_value=8.0,
                value=min(8.0, max(1.5, float(ph.get("width_cm", 2.5)))),
                step=0.1,
                format="%.1f",
                key=f"add_ph_w_{disc_gen}_{idx}",
            )), 1)
            with c_act:
                st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
                b1, b2, b3 = st.columns(3)
                if b1.button("⬆️", key=f"up_add_ph_{disc_gen}_{idx}", disabled=(idx == 0)):
                    up_ph_idx = idx
                if b2.button("⬇️", key=f"dn_add_ph_{disc_gen}_{idx}", disabled=(idx == n_ph - 1)):
                    dn_ph_idx = idx
                if b3.button("🗑️", key=f"del_add_ph_{disc_gen}_{idx}"):
                    del_ph_idx = idx

        if up_ph_idx is not None:
            add_photos[up_ph_idx - 1], add_photos[up_ph_idx] = add_photos[up_ph_idx], add_photos[up_ph_idx - 1]
            _bump_ui_generations(disc=True)
            st.rerun()
        if dn_ph_idx is not None:
            add_photos[dn_ph_idx + 1], add_photos[dn_ph_idx] = add_photos[dn_ph_idx], add_photos[dn_ph_idx + 1]
            _bump_ui_generations(disc=True)
            st.rerun()
        if del_ph_idx is not None:
            add_photos.pop(del_ph_idx)
            _bump_ui_generations(disc=True)
            st.rerun()


@st.dialog("Редактирование блока", width="large")
def _render_proof_inline_editor(target_id: str, label: str, is_equation: bool = False):
    ta_key = f"proof_ta_{target_id}"
    if ta_key not in st.session_state:
        st.session_state[ta_key] = _get_proof_effective_markup(target_id)

    aria_id = f"PROOF_TA_{target_id}"

    st.caption(f"Редактирование: **{label}** — выделите фрагмент текста и нажмите нужную кнопку:")
    if not is_equation:
        components.html(
            f"""
            <style>
              body {{ margin: 0; padding: 2px 0; font-family: sans-serif; }}
              .pbar {{ display: flex; flex-wrap: wrap; gap: 6px; }}
              .pbtn {{
                padding: 5px 12px; font-size: 13px; border: 1px solid #ccc;
                border-radius: 5px; background: #fff; cursor: pointer; color: #222;
              }}
              .pbtn:hover {{ background: #f3e8e8; border-color: #6B1D1D; }}
            </style>
            <div class="pbar">
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('**', '**', 'текст')"><b>B</b> Жирный</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('*', '*', 'текст')"><i>I</i> Курсив</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('__', '__', 'текст')"><u>U</u> Подч.</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('~~', '~~', 'текст')"><s>S</s> Зач.</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('_{{', '}}', '2')">X<sub>2</sub> Нижн.</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('^{{', '}}', '2')">X<sup>2</sup> Верхн.</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapSel('{{{{', '}}}}', 'текст')">⛓️ Связать</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapLink()">🔗 Ссылка</button>
              <button class="pbtn" onmousedown="event.preventDefault(); wrapAQ()" style="border-color:#b45309;color:#9a3412;">💬 Комментарий (AQ)</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('bullet')">• Маркер</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('dash')">– Тире</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('num_plain')">1 Список</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('num_dot')">1. Список</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('num_paren')">1) Список</button>
              <button class="pbtn" onmousedown="event.preventDefault(); formatList('alpha_paren')">(a) Список</button>
            </div>
            <script>
              function _applyTaValue(ta, newVal, newPos) {{
                const nativeSetter = Object.getOwnPropertyDescriptor(
                  window.parent.HTMLTextAreaElement.prototype, 'value'
                ).set;
                nativeSetter.call(ta, newVal);
                ta.dispatchEvent(new window.parent.Event('input', {{ bubbles: true }}));
                ta.focus();
                ta.setSelectionRange(newPos, newPos);
              }}

              function wrapSel(prefix, suffix, placeholder) {{
                const pDoc = window.parent.document;
                const ta = pDoc.querySelector('textarea[aria-label="{aria_id}"]');
                if (!ta) return;
                const start = ta.selectionStart;
                const end = ta.selectionEnd;
                const val = ta.value;
                const selected = val.substring(start, end) || placeholder;
                const newVal = val.substring(0, start) + prefix + selected + suffix + val.substring(end);
                const newPos = start + prefix.length + selected.length + suffix.length;
                _applyTaValue(ta, newVal, newPos);
              }}

              function wrapLink() {{
                const pDoc = window.parent.document;
                const ta = pDoc.querySelector('textarea[aria-label="{aria_id}"]');
                if (!ta) return;
                const start = ta.selectionStart;
                const end = ta.selectionEnd;
                const val = ta.value;
                const selected = val.substring(start, end) || 'текст ссылки';
                const trimmed = selected.trim();
                let defaultUrl = 'https://';
                if (/^10\\.\\d{{4,9}}\\/\\S+$/i.test(trimmed)) {{
                  defaultUrl = 'https://doi.org/' + trimmed;
                }} else if (/^https?:\\/\\//i.test(trimmed)) {{
                  defaultUrl = trimmed;
                }}
                const url = window.parent.prompt('Введите URL гиперссылки:', defaultUrl);
                if (!url || !url.trim()) return;
                const cleanUrl = url.trim();
                const inserted = '[' + selected + '](' + cleanUrl + ')';
                const newVal = val.substring(0, start) + inserted + val.substring(end);
                const newPos = start + inserted.length;
                _applyTaValue(ta, newVal, newPos);
              }}

              function wrapAQ() {{
                const pDoc = window.parent.document;
                const ta = pDoc.querySelector('textarea[aria-label="{aria_id}"]');
                if (!ta) return;
                const start = ta.selectionStart;
                const end = ta.selectionEnd;
                const val = ta.value;
                const selected = val.substring(start, end) || 'selected text';
                const comment = window.parent.prompt('Author Query (in English):', 'Please clarify this statement.');
                if (!comment || !comment.trim()) return;
                const cleanComment = comment.trim().replace(/\|/g, '/').replace(/\]\]/g, ')');
                const inserted = '[[AQ: ' + selected + ' | ' + cleanComment + ']]';
                const newVal = val.substring(0, start) + inserted + val.substring(end);
                _applyTaValue(ta, newVal, start + inserted.length);
              }}

              function formatList(kind) {{
                const pDoc = window.parent.document;
                const ta = pDoc.querySelector('textarea[aria-label="{aria_id}"]');
                if (!ta) return;
                const val = ta.value;
                const start = ta.selectionStart;
                const end = ta.selectionEnd;

                const lineStart = val.lastIndexOf('\\n', start - 1) + 1;
                let lineEnd = val.indexOf('\\n', end);
                if (lineEnd === -1) lineEnd = val.length;

                const block = val.substring(lineStart, lineEnd);
                const lines = block.split('\\n');
                const stripRe = /^[ \\t]*(?:\\d+[.)]|\\d+|\\([a-zA-Z0-9]+\\)|[a-zA-Z0-9]+\\)|[•●▪◦\\-–—])[ \\t]+/;

                let counter = 1;
                const newLines = lines.map((ln) => {{
                  if (!ln.trim()) return ln;
                  const clean = ln.replace(stripRe, '');
                  let prefix = '• ';
                  if (kind === 'dash') prefix = '– ';
                  else if (kind === 'num_plain') prefix = counter + ' ';
                  else if (kind === 'num_dot') prefix = counter + '. ';
                  else if (kind === 'num_paren') prefix = counter + ') ';
                  else if (kind === 'alpha_paren') {{
                    const ch = String.fromCharCode(96 + ((counter - 1) % 26) + 1);
                    prefix = '(' + ch + ') ';
                  }}
                  counter += 1;
                  return prefix + clean;
                }});

                const replaced = newLines.join('\\n');
                const newVal = val.substring(0, lineStart) + replaced + val.substring(lineEnd);
                _applyTaValue(ta, newVal, lineStart + replaced.length);
              }}
            </script>
            """,
            height=78,
        )

    st.text_area(aria_id, key=ta_key, height=180, label_visibility="collapsed")
    c_ok, c_chem, c_cancel = st.columns([1.2, 1.3, 1.0])
    if c_ok.button("💾 В черновик", key=f"p_save_{target_id}", type="primary", use_container_width=True):
        orig = _get_proof_original_markup(target_id)
        new_val = st.session_state[ta_key]
        if new_val == orig:
            st.session_state.proof_changes.pop(target_id, None)
        else:
            st.session_state.proof_changes[target_id] = {
                "label": label,
                "old_markup": orig,
                "new_markup": new_val,
            }
        st.session_state.proof_editing_id = None
        st.session_state.pop(ta_key, None)
        st.rerun()
    if not is_equation:
        def _apply_chem_in_dialog():
            st.session_state[ta_key] = auto_format_chem_markup(st.session_state.get(ta_key, ""))

        c_chem.button(
            "🧪 Хим. индексы",
            key=f"p_chem_{target_id}",
            on_click=_apply_chem_in_dialog,
            use_container_width=True,
        )
    if c_cancel.button("Отмена", key=f"p_canc_{target_id}", use_container_width=True):
        st.session_state.proof_editing_id = None
        st.session_state.pop(ta_key, None)
        st.rerun()


def _render_proof_block_row(target_id: str, label: str, html_wrapper: str = "<div>{content}</div>", is_equation: bool = False):
    is_changed = target_id in st.session_state.proof_changes
    val = _get_proof_effective_markup(target_id)
    border_style = "border-left: 3px solid #d97706; padding-left: 8px; background: #fffbeb;" if is_changed else ""

    c_txt, c_btn = st.columns([11, 1])
    with c_txt:
        if is_equation:
            if val.strip():
                st.latex(val)
            else:
                st.warning(f"{label}: пустое уравнение")
        else:
            rendered = html_wrapper.format(content=proof_markup_to_html(val))
            st.markdown(f"<div style='{border_style}'>{rendered}</div>", unsafe_allow_html=True)
    with c_btn:
        if st.button("✏️", key=f"edit_{target_id}", help=f"Редактировать: {label}"):
            st.session_state.pop(f"proof_ta_{target_id}", None)
            _render_proof_inline_editor(target_id, label, is_equation=is_equation)


def render_tab_proof_view():
    primary = st.session_state.theme.get("primary_color", "#6B1D1D")
    changes = st.session_state.proof_changes

    col_flow, col_hist = st.columns([2.7, 1.1])

    # ================= ПРАВАЯ ПАНЕЛЬ: КНОПКИ И ИСТОРИЯ =================
    with col_hist:
        st.subheader(f"История правок ({len(changes)})")
        c_app, c_rev = st.columns(2)
        if c_app.button("✅ Применить", type="primary", disabled=len(changes) == 0, use_container_width=True, key="proof_apply_all"):
            _commit_proof_changes_to_session()
            st.success("Все правки записаны для финальной вёрстки.")
            st.rerun()
        if c_rev.button("↩️ Вернуть", disabled=len(changes) == 0, use_container_width=True, key="proof_revert_all"):
            st.session_state.proof_changes = {}
            st.session_state.proof_editing_id = None
            st.rerun()

        st.caption("Правки хранятся в черновике и не запускают пересборку PDF до нажатия «Применить».")
        st.divider()

        if not changes:
            st.info("Неприменённых правок нет.")
        else:
            del_target = None
            for tid, rec in changes.items():
                with st.container(border=True):
                    hc1, hc2 = st.columns([5, 1])
                    hc1.markdown(f"**{rec['label']}**")
                    if hc2.button("🗑️", key=f"del_chg_{tid}", help="Удалить правку и вернуть исходный текст"):
                        del_target = tid
                    old_s = proof_markup_to_raw(rec["old_markup"])
                    new_s = proof_markup_to_raw(rec["new_markup"])
                    st.caption(f"Было: {old_s[:60]}{'…' if len(old_s) > 60 else ''}")
                    st.caption(f"Стало: {new_s[:60]}{'…' if len(new_s) > 60 else ''}")
            if del_target is not None:
                st.session_state.proof_changes.pop(del_target, None)
                if st.session_state.proof_editing_id == del_target:
                    st.session_state.proof_editing_id = None
                st.rerun()

    # ================= ЛЕВАЯ ПАНЕЛЬ: СКВОЗНОЙ ПОТОК СТАТЬИ =================
    with col_flow:
        st.markdown(f"<h4 style='color:{primary};margin-bottom:4px;'>1. Шапка и метаданные</h4>", unsafe_allow_html=True)
        _render_proof_block_row("meta:title", "Title", html_wrapper=f"<h3 style='color:{primary};margin:0;'>{{content}}</h3>")
        _render_proof_block_row("fm:abstract", "Abstract", html_wrapper="<b>Abstract:</b> {content}")
        _render_proof_block_row("fm:keywords", "Keywords", html_wrapper="<b>Keywords:</b> {content}")
        _render_proof_block_row("fm:funding", "Funding", html_wrapper="<b>Funding:</b> {content}")

        kfs = st.session_state.front_matter.get("key_findings", [])
        for i, kf in enumerate(kfs):
            if str(kf).strip() or f"fm:kf:{i}" in changes:
                _render_proof_block_row(f"fm:kf:{i}", f"Key finding {i + 1}", html_wrapper="• {content}")

        st.divider()
        st.markdown(f"<h4 style='color:{primary};margin-bottom:4px;'>2. Основной текст, рисунки и таблицы</h4>", unsafe_allow_html=True)

        blocks = st.session_state.parsed_blocks
        figures = st.session_state.figures
        schemes = st.session_state.schemes
        tables = st.session_state.tables
        placed_figs, placed_schs, placed_tbls = set(), set(), set()

        def _render_fig_card(idx_f: int, is_scheme: bool = False):
            lst = schemes if is_scheme else figures
            prefix = "Scheme" if is_scheme else "Figure"
            tid = f"{'sch' if is_scheme else 'fig'}:{idx_f}:caption"
            item = lst[idx_f]
            with st.container(border=True):
                thumb = get_lowres_preview_bytes(item.get("path", ""), max_width=420, quality=55)
                if thumb:
                    st.image(thumb, width=360)
                else:
                    st.caption(f"[{prefix} {idx_f + 1}: изображение не загружено]")
                _render_proof_block_row(tid, f"{prefix} {idx_f + 1} caption", html_wrapper=f"<b style='color:{primary};'>{prefix} {idx_f + 1} •</b> {{content}}")

        def _render_tbl_card(idx_t: int):
            tbl = tables[idx_t]
            with st.container(border=True):
                _render_proof_block_row(f"tbl:{idx_t}:caption", f"Table {idx_t + 1} caption", html_wrapper=f"<b style='color:{primary};'>Table {idx_t + 1} •</b> {{content}}")
                rows = tbl.get("rows", [])
                if rows:
                    with st.expander(f"Ячейки Table {idx_t + 1} ({len(rows)}×{max(len(r) for r in rows)}) — нажмите для правки любой ячейки", expanded=False):
                        for r_i, row in enumerate(rows):
                            cols = st.columns(len(row))
                            for c_i in range(len(row)):
                                cell_tid = f"tbl:{idx_t}:cell:{r_i}:{c_i}"
                                cell_val = _get_proof_effective_markup(cell_tid)
                                is_chg = cell_tid in changes
                                with cols[c_i]:
                                    lbl = ("🟠 " if is_chg else "") + (proof_markup_to_raw(cell_val)[:22] or "—")
                                    if st.button(lbl, key=f"btn_{cell_tid}", use_container_width=True, help=f"Строка {r_i + 1}, столбец {c_i + 1}"):
                                        st.session_state.pop(f"proof_ta_{cell_tid}", None)
                                        _render_proof_inline_editor(cell_tid, f"Table {idx_t + 1} [стр.{r_i + 1}, стлб.{c_i + 1}]")

                _render_proof_block_row(f"tbl:{idx_t}:footnote", f"Table {idx_t + 1} footnote", html_wrapper="<small><i>Footnote:</i> {content}</small>")

        for b in blocks:
            role = b["role"]
            bid = b["id"]
            if role == "H1 (Section)":
                _render_proof_block_row(f"blk:{bid}", f"H1 #{bid}", html_wrapper=f"<h4 style='color:{primary};border-bottom:1px solid {primary};margin:6px 0;'>{{content}}</h4>")
            elif role == "H2 (Subsection)":
                _render_proof_block_row(f"blk:{bid}", f"H2 #{bid}", html_wrapper=f"<h5 style='color:{primary};margin:4px 0;'>{{content}}</h5>")
            elif role == "H3 (Sub-subsection)":
                _render_proof_block_row(f"blk:{bid}", f"H3 #{bid}", html_wrapper=f"<b style='color:{primary};'>{{content}}</b>")
            elif role == "Equation":
                _render_proof_block_row(f"blk:{bid}", f"Equation ({b.get('eq_label', '?')})", is_equation=True)
            elif role == "Body text":
                _render_proof_block_row(f"blk:{bid}", f"Абзац #{bid}", html_wrapper="<p style='text-align:justify;margin:2px 0;'>{content}</p>")
                raw = b.get("raw_text", "")
                for m in re.finditer(r"\b(?:Figures?|Figs?\.)\s+(\d+)", raw, re.IGNORECASE):
                    fn = int(m.group(1)) - 1
                    if 0 <= fn < len(figures) and fn not in placed_figs:
                        placed_figs.add(fn)
                        _render_fig_card(fn, is_scheme=False)
                for m in re.finditer(r"\b(?:Schemes?|Схем[аы]?)\s+(\d+)", raw, re.IGNORECASE):
                    sn = int(m.group(1)) - 1
                    if 0 <= sn < len(schemes) and sn not in placed_schs:
                        placed_schs.add(sn)
                        _render_fig_card(sn, is_scheme=True)
                for m in re.finditer(r"\bTables?\s+(\d+)\b", raw, re.IGNORECASE):
                    tn = int(m.group(1)) - 1
                    if 0 <= tn < len(tables) and tn not in placed_tbls:
                        placed_tbls.add(tn)
                        _render_tbl_card(tn)

        for fn in range(len(figures)):
            if fn not in placed_figs:
                _render_fig_card(fn, is_scheme=False)
        for sn in range(len(schemes)):
            if sn not in placed_schs:
                _render_fig_card(sn, is_scheme=True)
        for tn in range(len(tables)):
            if tn not in placed_tbls:
                _render_tbl_card(tn)

        st.divider()
        st.markdown(f"<h4 style='color:{primary};margin-bottom:4px;'>3. Дисклеймеры</h4>", unsafe_allow_html=True)
        for d_key, d_title in [
            ("supplementary", "Supplementary materials"),
            ("data_availability", "Data availability statement"),
            ("acknowledgments", "Acknowledgments"),
            ("conflict_of_interest", "Conflict of interest"),
            ("additional_info", "Additional information"),
        ]:
            _render_proof_block_row(f"disc:{d_key}", d_title, html_wrapper=f"<b>{d_title}:</b> {{content}}")

        ref_blocks = [b for b in blocks if b["role"] == "References"]
        if ref_blocks:
            st.divider()
            st.markdown(f"<h4 style='color:{primary};margin-bottom:4px;'>4. References ({len(ref_blocks)})</h4>", unsafe_allow_html=True)
            for idx_r, rb in enumerate(ref_blocks, start=1):
                _render_proof_block_row(f"blk:{rb['id']}", f"Reference [{idx_r}]", html_wrapper=f"<small><b>[{idx_r}]</b> {{content}}</small>")

def render_tab_preview_and_export():
    primary = st.session_state.theme.get("primary_color", "#6B1D1D")
    accent = st.session_state.theme.get("header_text_color", "#8C4A4A")
    bg_tint = st.session_state.theme.get("bg_tint_color", "#F7EFEF")

    if "tab8_active_panel" not in st.session_state:
        st.session_state.tab8_active_panel = None

    pending_proof = len(st.session_state.get("proof_changes", {}))
    if pending_proof > 0:
        c_warn, c_apply = st.columns([3.5, 1.2])
        c_warn.warning(
            f"⚠️ В Proof View (вкладка 7) есть **{pending_proof}** неприменённых правок — "
            "они не попадут в PDF, пока вы их не примените."
        )
        if c_apply.button("✅ Применить правки", type="primary", use_container_width=True, key="tab8_apply_proof"):
            _commit_proof_changes_to_session()
            st.rerun()

    has_pdf = bool(st.session_state.get("pdf_bytes"))
    has_proof = bool(st.session_state.get("proof_pdf_bytes"))
    has_ap = bool(st.session_state.get("authors_print_pdf_bytes"))

    auto_en_list = [
        {**parse_diagnostic_for_aq(m), "raw_msg": m}
        for lvl, m in st.session_state.diagnostics
        if lvl in ("error", "warning")
    ]
    manual_aqs_list = collect_manual_aqs_from_session()
    inline_aq_cnt = len(manual_aqs_list)
    total_aq_cnt = 1 + len(auto_en_list) + inline_aq_cnt

    # Стилизация верхних карточек пульта под 3 цвета текущей темы
    st.markdown(
        f"""
        <style>
        .cta-stage-card {{
            border: 1px solid #e2e8f0;
            border-top: 4px solid {primary};
            border-radius: 10px;
            padding: 12px 14px 10px 14px;
            background: #ffffff;
            margin-bottom: 8px;
        }}
        .cta-stage-badge {{
            display: inline-block;
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: {primary};
            background: {bg_tint};
            padding: 2px 8px;
            border-radius: 12px;
            margin-bottom: 6px;
        }}
        .cta-stage-title {{
            font-size: 15.5px;
            font-weight: 700;
            color: #1e293b;
            margin: 0 0 4px 0;
        }}
        .cta-stage-desc {{
            font-size: 12.5px;
            color: {accent};
            margin: 0;
            min-height: 34px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    # ================= 1. ВЕРХНИЙ ПУЛЬТ: 4 КАРТОЧКИ В ОДНУ ЛИНИЮ =================
    col1, col2, col3, col4 = st.columns(4)

    # --- Карточка 1: Основной PDF ---
    with col1:
        st.markdown(
            f"""
            <div class="cta-stage-card">
                <div class="cta-stage-badge">Этап 1 · Сборка</div>
                <div class="cta-stage-title">📄 Основной PDF</div>
                <div class="cta-stage-desc">Проверка ссылок и компиляция макета статьи в Typst.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("🚀 Проверить и собрать", type="primary", use_container_width=True, key="tab8_build_pdf"):
            ok, msg = run_build_and_diagnostics()
            if ok:
                st.toast("Основной PDF успешно собран!", icon="✅")
            else:
                st.error(msg)
        if has_pdf:
            st.download_button(
                "📥 Скачать PDF",
                data=st.session_state.pdf_bytes,
                file_name=get_pdf_filename(),
                mime="application/pdf",
                use_container_width=True,
                key="tab8_download_pdf",
            )

    # --- Карточка 2: Author Proof (промежуточный этап) ---
    with col2:
        st.markdown(
            f"""
            <div class="cta-stage-card">
                <div class="cta-stage-badge">Этап 2 · Гранка</div>
                <div class="cta-stage-title">📋 Author Proof</div>
                <div class="cta-stage-desc">Лист замечаний AQ ({total_aq_cnt}) + нумерация строк для авторов.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        proof_open = st.session_state.tab8_active_panel == "proof"
        if st.button(
            "▲ Скрыть настройки" if proof_open else "⚙️ Настроить и собрать",
            use_container_width=True,
            disabled=not has_pdf,
            key="tab8_toggle_proof",
        ):
            st.session_state.tab8_active_panel = None if proof_open else "proof"
            st.rerun()
        if has_proof:
            base_t = sanitize_filename(st.session_state.meta.get("title", ""), fallback="article")[:50].strip(" ._")
            st.download_button(
                "📥 Скачать Proof PDF",
                data=st.session_state.proof_pdf_bytes,
                file_name=f"{base_t}_AUTHOR_PROOF.pdf",
                mime="application/pdf",
                use_container_width=True,
                key="tab8_download_proof",
            )

    # --- Карточка 3: Authors' Print (финальный этап) ---
    with col3:
        st.markdown(
            f"""
            <div class="cta-stage-card">
                <div class="cta-stage-badge">Этап 3 · Финал</div>
                <div class="cta-stage-title">✨ Authors' Print</div>
                <div class="cta-stage-desc">Обложка выпуска, How to cite, QR-код и ссылки Scopus/SJR.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        ap_open = st.session_state.tab8_active_panel == "ap"
        if st.button(
            "▲ Скрыть настройки" if ap_open else "⚙️ Настроить обложку",
            use_container_width=True,
            disabled=not has_pdf,
            key="tab8_toggle_ap",
        ):
            st.session_state.tab8_active_panel = None if ap_open else "ap"
            st.rerun()
        if has_ap:
            base_t = sanitize_filename(st.session_state.meta.get("title", ""), fallback="article")[:50].strip(" ._")
            st.download_button(
                "📥 Скачать Authors' Print",
                data=st.session_state.authors_print_pdf_bytes,
                file_name=f"{base_t}_authors_print.pdf",
                mime="application/pdf",
                use_container_width=True,
                key="tab8_download_ap",
            )

    # --- Карточка 4: HTML для OJS ---
    with col4:
        st.markdown(
            f"""
            <div class="cta-stage-card">
                <div class="cta-stage-badge">Веб · OJS</div>
                <div class="cta-stage-title">🌐 HTML для OJS</div>
                <div class="cta-stage-desc">Архив index.html + images/, KaTeX и теги Google Scholar.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if has_pdf:
            if st.session_state.get("ojs_html_zip_bytes") is None:
                st.session_state.ojs_html_zip_bytes = html_exporter.build_ojs_html_zip(
                    st.session_state.theme,
                    st.session_state.meta,
                    st.session_state.front_matter,
                    st.session_state.authors,
                    st.session_state.affiliations_df,
                    st.session_state.parsed_blocks,
                    st.session_state.figures,
                    st.session_state.tables,
                    st.session_state.disclaimers,
                    schemes=st.session_state.schemes,
                )
            ojs_zip_name = f"CTA_{st.session_state.meta.get('year', '2026')}_{st.session_state.meta.get('issue', 'article')}_OJS_HTML.zip"
            st.download_button(
                "📥 Скачать OJS (.zip)",
                data=st.session_state.ojs_html_zip_bytes,
                file_name=ojs_zip_name,
                mime="application/zip",
                type="primary",
                use_container_width=True,
                key="tab8_download_ojs_html",
            )
        else:
            st.button(
                "📥 Скачать OJS (.zip)",
                disabled=True,
                use_container_width=True,
                key="tab8_download_ojs_disabled",
                help="Сначала соберите основной PDF (Этап 1).",
            )

    # ================= 2. КОНТЕКСТНАЯ ПАНЕЛЬ НАСТРОЕК (ПОД КАРТОЧКАМИ) =================
    if st.session_state.tab8_active_panel == "proof" and has_pdf:
        with st.container(border=True):
            st.subheader("📋 Настройки Author Proof PDF")
            aq_state = st.session_state.setdefault("proof_aq_state", {"general_notes": "", "auto_overrides": {}})
            overrides = aq_state.setdefault("auto_overrides", {})

            selected_auto_q = []
            if auto_en_list:
                st.caption("Автоматические замечания (переведены на английский — снимите галочку с лишних):")
                for idx_q, q_obj in enumerate(auto_en_list):
                    raw_key = q_obj["raw_msg"]
                    saved = overrides.get(raw_key, {})
                    c_chk, c_loc, c_txt = st.columns([0.4, 1.3, 8.3])
                    use_q = c_chk.checkbox(
                        "",
                        value=saved.get("use", True),
                        key=f"aq_auto_use_{idx_q}",
                        label_visibility="collapsed",
                    )
                    c_loc.markdown(f"`{q_obj['location']}`")
                    edited_q = c_txt.text_input(
                        f"Auto AQ {idx_q + 1}",
                        value=saved.get("text", q_obj["text"]),
                        key=f"aq_auto_txt_{idx_q}",
                        label_visibility="collapsed",
                    )
                    overrides[raw_key] = {"use": use_q, "text": edited_q}
                    if use_q and edited_q.strip():
                        q_out = dict(q_obj)
                        q_out["text"] = edited_q.strip()
                        selected_auto_q.append(q_out)

            st.info("📌 **AQ1 (обязательно, у строки авторов на стр. 1):** Please carefully verify the spelling of all author names, affiliations, and ORCID iDs.")

            if manual_aqs_list:
                st.caption(f"Ручные комментарии `[AQ]` из Proof View (вкладка 7) — найдено **{inline_aq_cnt}** (будут пронумерованы по порядку чтения статьи):")
                for idx_m, maq in enumerate(manual_aqs_list, start=1):
                    st.markdown(f"- **`{maq['location']}`**: {maq['comment']} *(«{maq['snippet'][:60]}»)*")
            else:
                st.caption("Ручных комментариев `[AQ]` из Proof View (вкладка 7): **0**.")

            general_aq = st.text_area(
                "Дополнительные общие замечания авторам (опционально, по одному на строку, на английском)",
                value=aq_state.get("general_notes", ""),
                height=70,
                key="tab8_general_aq",
            )
            aq_state["general_notes"] = general_aq

            c_pb1, c_pb2 = st.columns([2, 1])
            if c_pb1.button("📋 Собрать Author Proof PDF", type="primary", use_container_width=True, key="tab8_build_proof_btn"):
                try:
                    proof_typ = build_typst_document(
                        st.session_state.theme,
                        st.session_state.meta,
                        st.session_state.front_matter,
                        st.session_state.authors,
                        st.session_state.affiliations_df,
                        st.session_state.parsed_blocks,
                        st.session_state.figures,
                        st.session_state.tables,
                        st.session_state.disclaimers,
                        schemes=st.session_state.schemes,
                        proof_mode=True,
                        proof_auto_queries=selected_auto_q,
                        proof_general_notes=general_aq,
                    )
                    st.session_state.proof_pdf_bytes = compile_typst_to_pdf(proof_typ)
                    st.success("Author Proof PDF успешно собран! Скачайте его на карточке «Author Proof» выше.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Ошибка сборки Author Proof PDF: {e}")
            if c_pb2.button("Закрыть панель", use_container_width=True, key="tab8_close_proof"):
                st.session_state.tab8_active_panel = None
                st.rerun()

    elif st.session_state.tab8_active_panel == "ap" and has_pdf:
        with st.container(border=True):
            st.subheader("✨ Настройки Authors' Print (Cover-страница выпуска)")
            c_ap1, c_ap2 = st.columns([1.2, 1.8])
            ap_cover_file = c_ap1.file_uploader(
                "Загрузить обложку выпуска (PNG/JPG)",
                type=["png", "jpg", "jpeg"],
                key="tab8_ap_cover_up",
            )
            if ap_cover_file is not None and st.session_state.get("last_ap_cover_id") != ap_cover_file.file_id:
                st.session_state.ap_cover_path = save_uploaded_asset(ap_cover_file)
                st.session_state.last_ap_cover_id = ap_cover_file.file_id

            ap_cover_ready = bool(st.session_state.ap_cover_path and os.path.exists(st.session_state.ap_cover_path))
            if ap_cover_ready:
                c_ap1.image(st.session_state.ap_cover_path, caption="Текущая обложка выпуска", width=130)

            ap_issue_url = c_ap2.text_input(
                "Ссылка на страницу выпуска (клик по обложке)",
                value=st.session_state.get("ap_issue_url", "https://chimicatechnoacta.ru"),
                key="tab8_ap_issue_url",
            )
            st.session_state.ap_issue_url = ap_issue_url

            c_ab1, c_ab2 = st.columns([2, 1])
            if c_ab1.button(
                "✨ Собрать Authors' Print (PDF)",
                type="primary",
                disabled=not ap_cover_ready,
                use_container_width=True,
                key="tab8_build_ap",
            ):
                try:
                    st.session_state.authors_print_pdf_bytes = compile_authors_print_pdf(
                        st.session_state.pdf_bytes,
                        st.session_state.ap_cover_path,
                        st.session_state.ap_issue_url,
                    )
                    st.success("Authors' Print успешно собран! Скачайте его на карточке «Authors' Print» выше.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Ошибка сборки Authors' Print: {e}")
            if c_ab2.button("Закрыть панель", use_container_width=True, key="tab8_close_ap"):
                st.session_state.tab8_active_panel = None
                st.rerun()

    # ================= 3. ДИАГНОСТИКА И АВТОПЕРЕНУМЕРАЦИЯ ССЫЛОК =================
    if st.session_state.diagnostics:
        st.divider()
        err_cnt = sum(1 for lvl, _ in st.session_state.diagnostics if lvl == "error")
        warn_cnt = sum(1 for lvl, _ in st.session_state.diagnostics if lvl == "warning")
        has_ref_order_issue = any(
            lvl == "warning" and (("Нарушен последовательный порядок" in msg) or ("Не процитированы источники" in msg))
            for lvl, msg in st.session_state.diagnostics
        )

        if err_cnt == 0 and warn_cnt == 0:
            st.success("Проверка пройдена: все разделы, рисунки, схемы, панели, таблицы, уравнения, S-материалы и ссылки согласованы.")
        else:
            with st.expander(
                f"🔍 Диагностика статьи — ошибок: {err_cnt}, предупреждений: {warn_cnt}",
                expanded=True,
            ):
                for level, msg in st.session_state.diagnostics:
                    if level == "error":
                        st.error(msg)
                    elif level == "warning":
                        st.warning(msg)
                    else:
                        st.success(msg)

                if has_ref_order_issue:
                    if st.session_state.pop("_reset_tab8_auto_renum", False):
                        st.session_state["tab8_auto_renum_refs"] = False
                    auto_renum = st.checkbox(
                        "Автоматическая перенумерация ссылок по порядку упоминания (перезапишет блоки; непроцитированные останутся на местах с жёлтой подсветкой)",
                        key="tab8_auto_renum_refs",
                    )
                    if auto_renum:
                        preview_plan = compute_cta_reference_renumber_plan(
                            st.session_state.parsed_blocks,
                            st.session_state.figures,
                            st.session_state.tables,
                            schemes=st.session_state.schemes,
                        )
                        st.info(
                            f"Будет перенумеровано ссылок: **{preview_plan['moved_count']}**. "
                            + (
                                f"Непроцитированные (останутся на своих номерах с подсветкой в PDF): **{preview_plan['uncited']}**."
                                if preview_plan["uncited"]
                                else "Непроцитированных ссылок нет."
                            )
                        )
                        if st.button("🔄 Применить перенумерацию и пересобрать PDF", type="primary", key="tab8_apply_renum_btn"):
                            st.session_state.undo_stack.append(copy.deepcopy(st.session_state.parsed_blocks))
                            apply_cta_reference_renumbering(
                                st.session_state.parsed_blocks,
                                st.session_state.figures,
                                st.session_state.tables,
                                schemes=st.session_state.schemes,
                            )
                            _bump_ui_generations(media=True)
                            st.session_state.proof_changes = {}
                            ok, msg = run_build_and_diagnostics()
                            st.session_state["_reset_tab8_auto_renum"] = True
                            if ok:
                                st.success("Ссылки перенумерованы, PDF пересобран.")
                            else:
                                st.error(msg)
                            st.rerun()

    if st.session_state.get("typst_compile_error"):
        st.subheader("Диагностика ошибки компиляции Typst")
        st.code(st.session_state.typst_compile_error, language="text")

    # ================= 4. ВСТРОЕННЫЙ ПРОСМОТРЩИК PDF (С ПЕРЕКЛЮЧАТЕЛЕМ) =================
    available_pdfs: dict[str, bytes] = {}
    if has_pdf:
        available_pdfs["Основной PDF"] = st.session_state.pdf_bytes
    if has_proof:
        available_pdfs["Author Proof PDF"] = st.session_state.proof_pdf_bytes
    if has_ap:
        available_pdfs["Authors' Print PDF"] = st.session_state.authors_print_pdf_bytes

    if available_pdfs:
        st.divider()
        if len(available_pdfs) > 1:
            chosen_pdf_label = st.radio(
                "Что показывать в предпросмотре:",
                list(available_pdfs.keys()),
                horizontal=True,
                key="tab8_preview_selector",
            )
        else:
            chosen_pdf_label = next(iter(available_pdfs.keys()))
        render_full_pdf_viewer(available_pdfs[chosen_pdf_label])

    # ================= 5. СЛУЖЕБНЫЙ БЛОК: ZIP-ПРОЕКТ И КОД TYPST =================
    st.divider()
    with st.expander("💾 Управление проектом (.zip) и исходный код Typst", expanded=False):
        zc1, zc2 = st.columns(2)
        with zc1:
            proj_up = st.file_uploader(
                "Загрузить проект (.zip) — перезапишет текущее состояние",
                type=["zip"],
                key="tab8_zip_uploader",
            )
            if proj_up is not None and st.session_state.get("last_loaded_zip_id_tab8") != proj_up.file_id:
                try:
                    load_project_zip(proj_up)
                    st.session_state.last_loaded_zip_id_tab8 = proj_up.file_id
                    st.success(f"Проект из {proj_up.name} загружен.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Ошибка загрузки архива: {e}")
        with zc2:
            st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
            st.download_button(
                "💾 Сохранить проект (.zip)",
                data=export_project_zip(),
                file_name=get_project_zip_filename(),
                mime="application/zip",
                use_container_width=True,
                key="tab8_download_zip",
            )

        if st.session_state.typst_source:
            st.code(st.session_state.typst_source, language="typst")


def main():
    init_session_state()
    render_sidebar()
    st.title("Chimica Techno Acta — Typesetter")
    tabs = st.tabs([
        "1. Тема и верстка (JSON / ZIP)",
        "2. Парсер и Разметка",
        "3. Метаданные и Авторы",
        "4. Abstract и Key findings",
        "5. Рисунки, Таблицы, Уравнения и Превью",
        "6. Дисклеймеры и CRediT",
        "7. Сквозная корректура (Proof View)",
        "8. Диагностика и PDF",
    ])
    with tabs[0]:
        render_tab_theme()
    with tabs[1]:
        render_tab_parser_and_tagging()
    with tabs[2]:
        render_tab_metadata()
    with tabs[3]:
        render_tab_front_matter()
    with tabs[4]:
        render_tab_media_and_tables()
    with tabs[5]:
        render_tab_disclaimers()
    with tabs[6]:
        render_tab_proof_view()
    with tabs[7]:
        render_tab_preview_and_export()


if __name__ == "__main__":
    main()
