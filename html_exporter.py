import base64
import datetime
import html as _html
import io
import os
import re
import zipfile
from typing import Any

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

try:
    from latex2mathml.converter import convert as _latex_to_mathml
except ImportError:
    _latex_to_mathml = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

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

UNITS_PATTERN = (
    r"(?:"
    r"°C|°F|K|"
    r"[nμµmc kMG]?[WVAFJSΩ]|eV|Hz|kHz|MHz|GHz|"
    r"[nμµmc kM]?m|[nμµm k]?g|[nμµm]?L|mol|mmol|μmol|"
    r"ms|μs|ns|min|h|s|Pa|kPa|MPa|GPa|bar|mbar|atm|rpm|"
    r"wt\.?%|at\.?%|vol\.?%|%"
    r")"
)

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

_UNICODE_SUB_RE = re.compile(r"[₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥᵦᵧᵨᵩᵪ]+(?:[.,][₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥᵦᵧᵨᵩᵪ]+)*")
_UNICODE_SUP_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]+(?:[.,][⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻ]+)*")

EQ_NUM_TOKEN_PAT = r"\d+(?:[a-zа-яё]|\.\d+|'{1,3}|′{1,3}|″)?"
_CYR_TO_LAT_EQ = str.maketrans({
    "а": "a", "б": "b", "в": "b", "с": "c", "д": "d", "е": "e",
    "А": "a", "Б": "b", "В": "b", "С": "c", "Д": "d", "Е": "e",
})

_AUTO_ITALIC_LATIN_RE = re.compile(
    r"\b("
    r"in\s+situ|ex\s+situ|operando|in\s+vitro|in\s+vivo|in\s+vacuo|"
    r"ab\s+initio|de\s+novo|ad\s+hoc|a\s+priori|"
    r"vice\s+versa|per\s+se|inter\s+alia|sensu\s+lato|sensu\s+stricto|"
    r"et\s+al\.|cf\.|ibid\."
    r")(?!\w)",
    re.IGNORECASE,
)

_AUTO_ITALIC_IUPAC_RE = re.compile(
    r"(?<![A-Za-z0-9\-])("
    r"cis|trans|tert|sec|ortho|meta|para|syn|anti|endo|exo|"
    r"fac|mer|meso|rac|erythro|threo|closo|nido|arachno|hypho|catena|"
    r"N,N'|N,N|N,O|O,O"
    r")(?=-\s*[A-Za-z])"
)

_AUTO_ITALIC_SINGLE_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9\-])([ompn])(?=-[a-z]{2,})")

_HTML_PROTECT_BLOCKS_RE = re.compile(
    r"<math\b[^>]*>.*?</math>"
    r"|<a\b[^>]*>.*?</a>"
    r"|<em\b[^>]*>.*?</em>"
    r"|<code\b[^>]*>.*?</code>"
    r"|<[^>]+>"
    r"|https?://\S+",
    re.DOTALL | re.IGNORECASE,
)

_HTML_PROTECT_XREF_RE = re.compile(
    r"<math\b[^>]*>.*?</math>"
    r"|<a\b[^>]*>.*?</a>"
    r"|<[^>]+>",
    re.DOTALL | re.IGNORECASE,
)


# ============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================================

def _normalize_eq_label(raw_lbl: str) -> str:
    s = str(raw_lbl or "").strip()
    return s.replace("″", "''").replace("′", "'").translate(_CYR_TO_LAT_EQ)


def _norm_eq_id(raw_lbl: str) -> str:
    norm = _normalize_eq_label(raw_lbl)
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", norm.replace("'", "p"))
    return f"eq-{safe}"


def _sec_id(sec_num: str) -> str:
    return "sec-" + str(sec_num).strip().replace(".", "-")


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
    tokens = _author_display_name(a).split()
    if len(tokens) >= 2:
        inits = " ".join(f"{t[0].upper()}." for t in tokens[:-1])
        return f"{inits} {tokens[-1]}"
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


def _collect_valid_sections(blocks: list[dict]) -> set[str]:
    valid_secs: set[str] = set()
    h1 = h2 = h3 = 0
    for b in blocks:
        role = b.get("role")
        if role == "H1 (Section)":
            h1 += 1
            h2 = h3 = 0
            valid_secs.add(f"{h1}")
        elif role == "H2 (Subsection)":
            h1 = max(1, h1)
            h2 += 1
            h3 = 0
            valid_secs.add(f"{h1}.{h2}")
        elif role == "H3 (Sub-subsection)":
            h1 = max(1, h1)
            h2 = max(1, h2)
            h3 += 1
            valid_secs.add(f"{h1}.{h2}.{h3}")
    return valid_secs


def _resolve_asset(*rel_paths: str) -> str:
    for rel in rel_paths:
        if not rel:
            continue
        abs_p = os.path.join(BASE_DIR, rel) if not os.path.isabs(rel) else rel
        if os.path.exists(abs_p) and os.path.getsize(abs_p) > 0:
            return abs_p
    return ""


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


def _strip_aq_marks_typst(text: str) -> str:
    if not text or "#aq_mark([" not in text:
        return text
    parts: list[str] = []
    last = 0
    for start, end, body, _ in _iter_aq_marks(text):
        parts.append(text[last:start])
        parts.append(body)
        last = end
    parts.append(text[last:])
    return "".join(parts)


# ============================================================================
# ФОРМУЛЫ (MathML) И ЗАЩИТА EMAIL (PNG)
# ============================================================================

def _prepare_latex_for_mathml(latex_str: str) -> str:
    ltx = str(latex_str or "").strip()
    ltx = re.sub(r"\\,\s*\^", r"\\,{}^", ltx)
    ltx = re.sub(r"(?<=\\)\s+\^", r"{}^", ltx)
    ltx = re.sub(r"(^|[\{\s])(?:\{\})?\^", r"\1{}^", ltx)
    ltx = ltx.replace("⇌", r"\rightleftharpoons ")
    ltx = ltx.replace(r"\text{}", "{}")
    return ltx


def _render_math_html(latex_str: str, display: bool = False) -> str:
    """Конвертирует LaTeX в нативный MathML без CDN/JS с мягкой предобработкой команд."""
    ltx = _prepare_latex_for_mathml(latex_str)
    if not ltx:
        return ""
    if _latex_to_mathml is not None:
        mode = "block" if display else "inline"
        try:
            return _latex_to_mathml(ltx, display=mode)
        except Exception:
            # Резервная нормализация команд, на которых latex2mathml иногда спотыкается
            alt = re.sub(r"\\xrightarrow\{([^{}]*)\}", r"\\overset{\1}{\\rightarrow}", ltx)
            alt = re.sub(r"\\xleftarrow\{([^{}]*)\}", r"\\overset{\1}{\\leftarrow}", alt)
            alt = alt.replace(r"\rightleftharpoons", r"\leftrightarrow")
            alt = alt.replace(r"\degree", r"^\circ ")
            try:
                return _latex_to_mathml(alt, display=mode)
            except Exception:
                pass
    delim = "$$" if display else "$"
    return f'<span class="math-fallback">{delim}{_html.escape(ltx)}{delim}</span>'


def _load_email_font(size: int = 24):
    candidates: list[str] = []
    fonts_dir = os.path.join(BASE_DIR, "fonts")
    if os.path.isdir(fonts_dir):
        for fname in sorted(os.listdir(fonts_dir)):
            if fname.lower().endswith((".ttf", ".otf")):
                candidates.append(os.path.join(fonts_dir, fname))
    candidates.extend([
        "arial.ttf",
        "DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    ])
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _email_to_img_html(email: str, color: str = "#5b6472") -> str:
    """Рендерит email в прозрачный PNG (Base64) для защиты от парсеров и спам-ботов."""
    em = str(email or "").strip()
    if not em:
        return ""
    try:
        font = _load_email_font(24)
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
        return (
            f'<img class="email-img" src="data:image/png;base64,{b64}" '
            f'alt="email" draggable="false" '
            f'style="height:1.05em;vertical-align:-0.2em;user-select:none;-webkit-user-select:none;pointer-events:none;">'
        )
    except Exception:
        rev = _html.escape(em[::-1])
        return f'<span style="unicode-bidi:bidi-override;direction:rtl;user-select:none;-webkit-user-select:none;">{rev}</span>'


# ============================================================================
# КОНВЕРТАЦИЯ TYPST -> HTML, ТИПОГРАФИКА И ПЕРЕКРЁСТНЫЕ ССЫЛКИ
# ============================================================================

def _convert_unicode_scripts_html(text: str) -> str:
    if not text:
        return text
    text = _UNICODE_SUB_RE.sub(lambda m: f"<sub>{_html.escape(m.group(0).translate(UNICODE_SUB_MAP))}</sub>", text)
    text = _UNICODE_SUP_RE.sub(lambda m: f"<sup>{_html.escape(m.group(0).translate(UNICODE_SUP_MAP))}</sup>", text)
    return text


def _apply_typography_html(html_str: str) -> str:
    """Применяет неразрывные пробелы для единиц измерения и автокурсив для латинизмов/IUPAC."""
    if not html_str:
        return html_str

    stash: list[str] = []

    def _hide(m):
        idx = len(stash)
        stash.append(m.group(0))
        return f"\x00TYPO{idx}\x00"

    s = _HTML_PROTECT_BLOCKS_RE.sub(_hide, html_str)

    # Unicode-индексы в тексте -> <sub>/<sup>
    s = _convert_unicode_scripts_html(s)

    # Неразрывные пробелы у единиц измерения (аналог bind_units_nbsp в app.py)
    unit_atom = rf"(?:mol|mmol|μmol|{UNITS_PATTERN})(?![A-Za-z])"

    def _repl_unit(m):
        num = m.group(1)
        unit_chain = re.sub(r"\s+", "&nbsp;", m.group(2).strip())
        if any(ch in unit_chain for ch in ("/", "-", "–", "—", "·")):
            return f'{num}&nbsp;<span class="nowrap">{unit_chain}</span>'
        return f"{num}&nbsp;{unit_chain}"

    s = re.sub(
        rf"(\d)\s+({unit_atom}(?:(?:[/·\-–—]|\s+)(?:{unit_atom}|-?\d+))*)",
        _repl_unit,
        s,
    )
    s = re.sub(r"([±×=]|&lt;|&gt;)\s+(\d)", r"\1&nbsp;\2", s)

    # Автокурсив латинизмов и IUPAC-префиксов
    s = _AUTO_ITALIC_LATIN_RE.sub(r"<em>\1</em>", s)
    s = _AUTO_ITALIC_IUPAC_RE.sub(r"<em>\1</em>", s)
    s = _AUTO_ITALIC_SINGLE_PREFIX_RE.sub(r"<em>\1</em>", s)

    for idx, val in enumerate(stash):
        s = s.replace(f"\x00TYPO{idx}\x00", val)
    return s


def _typst_inline_to_html(
    typ_text: str,
    inline_maths: list[dict] | None = None,
    footnotes: list[dict] | None = None,
    fn_collector: list[str] | None = None,
    apply_typography: bool = False,
) -> str:
    """Конвертирует внутренний Typst-текст в безопасный HTML с MathML, списками и сносками."""
    if not typ_text:
        return ""
    s = str(typ_text).replace("\u200b", "").replace("\ufeff", "")
    s = _strip_aq_marks_typst(s)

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
            fn_html = _typst_inline_to_html(fn.get("typst_text", ""), apply_typography=True)
            fn_collector.append(fn_html)
            s = s.replace(ph, _put(f'<sup><a class="fn-ref" href="#fn-{fn_num}">[{fn_num}]</a></sup>'))

    # 3. Элементы списков из Proof View (#pad(left: 0.5cm)[#grid(...)])
    def _repl_grid_list(m):
        marker_h = _typst_inline_to_html(m.group(1), apply_typography=False)
        body_h = _typst_inline_to_html(m.group(2), apply_typography=apply_typography)
        return _put(
            f'<div class="proof-list-item">'
            f'<span class="proof-list-marker">{marker_h}</span>'
            f'<span class="proof-list-body">{body_h}</span></div>'
        )

    s = re.sub(
        r"#pad\(left:\s*0\.5cm\)\[#grid\(columns:\s*\(1\.6em,\s*1fr\),\s*gutter:\s*4pt,\s*\[([^\[\]]*)\],\s*\[([^\[\]]*)\]\)\]",
        _repl_grid_list,
        s,
    )

    # 4. Встроенные формулы #mi("...")
    def _repl_mi(m):
        raw_ltx = m.group(1).replace(r"\\", "\\").replace(r'\"', '"')
        return _put(f'<span class="math-inline">{_render_math_html(raw_ltx, display=False)}</span>')

    s = re.sub(r'#mi\("((?:\\.|[^"\\])*)"\);?', _repl_mi, s)

    # 5. Гиперссылки #link("url")[text]
    def _repl_link(m):
        url = _html.escape(m.group(1), quote=True)
        inner = _typst_inline_to_html(m.group(2), apply_typography=False)
        return _put(f'<a href="{url}" target="_blank" rel="noopener">{inner}</a>')

    s = re.sub(r'#link\("([^"]+)"\)\[([^\[\]]*)\]', _repl_link, s)

    # 6. Индексы #sub("...") и #super("...")
    s = re.sub(
        r'#sub\("([^"]*)"\);?',
        lambda m: _put(f"<sub>{_html.escape(m.group(1).replace(chr(92) + chr(34), chr(34)))}</sub>"),
        s,
    )
    s = re.sub(
        r'#super\("([^"]*)"\);?',
        lambda m: _put(f"<sup>{_html.escape(m.group(1).replace(chr(92) + chr(34), chr(34)))}</sup>"),
        s,
    )

    # 7. Форматирование #strong, #emph, #underline, #strike, #box
    for _ in range(4):
        s = re.sub(r"#strong\[([^\[\]]*)\]", lambda m: _put(f"<strong>{_typst_inline_to_html(m.group(1))}</strong>"), s)
        s = re.sub(r"#emph\[([^\[\]]*)\]", lambda m: _put(f"<em>{_typst_inline_to_html(m.group(1))}</em>"), s)
        s = re.sub(r"#underline\[([^\[\]]*)\]", lambda m: _put(f"<u>{_typst_inline_to_html(m.group(1))}</u>"), s)
        s = re.sub(r"#strike\[([^\[\]]*)\]", lambda m: _put(f"<s>{_typst_inline_to_html(m.group(1))}</s>"), s)
        s = re.sub(r"#box\[([^\[\]]*)\];?", lambda m: _put(f'<span class="nowrap">{_typst_inline_to_html(m.group(1))}</span>'), s)

    # 8. Переносы строк и экранированные символы Typst
    s = re.sub(r"\s*\\\s*\n", "\x00BR\x00", s)
    s = s.replace(r"\/\/", "//")
    s = re.sub(r"\\([#\$*_`<>@\[\]~{}\\\-])", r"\1", s)
    s = s.replace("~", "\u00a0")
    s = _html.escape(s)
    s = s.replace("\x00BR\x00", "<br>")

    for idx, frag in enumerate(stash):
        s = s.replace(f"\x00H{idx}\x00", frag)

    if apply_typography:
        s = _apply_typography_html(s)
    return s


def _xref_html(label: str, anchor: str = "") -> str:
    if anchor:
        return f'<a class="xref" href="#{anchor}">{label}</a>'
    return f'<span class="xref">{label}</span>'


def _linkify_crossrefs_html(
    html_str: str,
    valid_figs: set[int],
    valid_schs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    ref_tooltips: dict[int, str],
    valid_secs: set[str] | None = None,
) -> str:
    """
    Превращает все ссылки (Figure/Table/Scheme/Equation/Section, S-материалы и [1–3])
    в кликабельные якоря с тем же покрытием, что и в PDF.
    """
    valid_secs = valid_secs or set()
    tag_stash: list[str] = []

    def _hide_tag(m):
        idx = len(tag_stash)
        tag_stash.append(m.group(0))
        return f"\x00TAG{idx}\x00"

    s = _HTML_PROTECT_XREF_RE.sub(_hide_tag, html_str)

    # --- Supplementary Figures / Tables / Schemes ---
    def _r_sfig_pair(m):
        n1, l1, conj, n2, l2 = m.group(2), m.group(3) or "", m.group(4), m.group(5), m.group(6) or ""
        left = _xref_html(f"Figures&nbsp;S{n1}{l1.replace(' ', '')}")
        right = _xref_html(f"S{n2}{l2.replace(' ', '')}")
        return f"{left}{conj}{right}"

    s = re.sub(
        r"\b(Figures?|Figs?\.)\s+S(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?(\s+and\s+)S(\d+)([a-z](?:\s*[-–,]\s*[a-z])*)?\b",
        _r_sfig_pair,
        s,
        flags=re.IGNORECASE,
    )

    def _r_sfig(m):
        n = m.group(2)
        l = (m.group(3) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        return _xref_html(f"Figure&nbsp;S{n}{l}")

    s = re.sub(
        r"\b(Figures?|Figs?\.)\s+S(\d+)(?:\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)\)?)?\b",
        _r_sfig,
        s,
        flags=re.IGNORECASE,
    )

    s = re.sub(
        r"\b(Tables?)\s+S(\d+)\b",
        lambda m: _xref_html(f"Table&nbsp;S{m.group(2)}"),
        s,
        flags=re.IGNORECASE,
    )

    # --- Main Figures ---
    def _r_fig_pair(m):
        n1 = int(m.group(2))
        l1 = (m.group(3) or "").replace(" ", "").replace("-", "–")
        conj = m.group(4)
        n2 = int(m.group(5))
        l2 = (m.group(6) or "").replace(" ", "").replace("-", "–")
        left = _xref_html(f"Figures&nbsp;{n1}{l1}", f"fig-{n1}" if n1 in valid_figs else "")
        right = _xref_html(f"{n2}{l2}", f"fig-{n2}" if n2 in valid_figs else "")
        return f"{left}{conj}{right}"

    s = re.sub(
        r"\b(Figures?|Figs?\.)\s+(\d+)\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)?\)?(\s+and\s+)(\d+)\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)?\)?\b",
        _r_fig_pair,
        s,
        flags=re.IGNORECASE,
    )

    def _r_fig_single(m):
        n = int(m.group(2))
        l = (m.group(3) or m.group(4) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        return _xref_html(f"Figure&nbsp;{n}{l}", f"fig-{n}" if n in valid_figs else "")

    s = re.sub(
        r"\b(Figures?|Figs?\.)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?\b",
        _r_fig_single,
        s,
        flags=re.IGNORECASE,
    )

    # --- Tables ---
    def _r_tbl_range(m):
        n1, n2 = int(m.group(2)), int(m.group(3))
        p1 = _xref_html(f"Tables&nbsp;{n1}", f"tbl-{n1}" if n1 in valid_tbls else "")
        p2 = _xref_html(str(n2), f"tbl-{n2}" if n2 in valid_tbls else "")
        return f"{p1}{_xref_html('–')}{p2}"

    s = re.sub(r"\b(Tables?)\s+(\d+)\s*[-–—]\s*(\d+)\b", _r_tbl_range, s, flags=re.IGNORECASE)

    def _r_tbl_list(m):
        tokens = re.split(r"(\s*,\s*and\s+|\s*,\s*|\s+and\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if tok.isdigit():
                n = int(tok)
                anc = f"tbl-{n}" if n in valid_tbls else ""
                if first:
                    out_parts.append(_xref_html(f"Tables&nbsp;{n}", anc))
                    first = False
                else:
                    out_parts.append(_xref_html(str(n), anc))
            else:
                out_parts.append(_xref_html(tok) if tok.strip() == "," else tok)
        return "".join(out_parts)

    s = re.sub(
        r"\b(Tables?)\s+(\d+(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)\d+)+)\b",
        _r_tbl_list,
        s,
        flags=re.IGNORECASE,
    )

    s = re.sub(
        r"\b(Tables?)\s+(\d+)\b",
        lambda m: _xref_html(f"Table&nbsp;{int(m.group(2))}", f"tbl-{int(m.group(2))}" if int(m.group(2)) in valid_tbls else ""),
        s,
        flags=re.IGNORECASE,
    )

    # --- Schemes ---
    def _sch_word(raw_w: str, plural: bool) -> str:
        if raw_w.lower().startswith("схем"):
            return "Схемы" if plural else "Схема"
        return "Schemes" if plural else "Scheme"

    s = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+S(\d+)(?:\s*\(?([a-z](?:\s*[-–,]\s*[a-z])*)\)?)?\b",
        lambda m: _xref_html(
            f"{_sch_word(m.group(1), False)}&nbsp;S{m.group(2)}"
            + (m.group(3) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        ),
        s,
        flags=re.IGNORECASE,
    )

    def _r_sch_range(m):
        w, n1, n2 = m.group(1), int(m.group(2)), int(m.group(3))
        p1 = _xref_html(f"{_sch_word(w, True)}&nbsp;{n1}", f"sch-{n1}" if n1 in valid_schs else "")
        p2 = _xref_html(str(n2), f"sch-{n2}" if n2 in valid_schs else "")
        return f"{p1}{_xref_html('–')}{p2}"

    s = re.sub(r"\b(Schemes?|Схем[аы]?)\s+(\d+)\s*[-–—]\s*(\d+)\b", _r_sch_range, s, flags=re.IGNORECASE)

    def _r_sch_list(m):
        w = m.group(1)
        tokens = re.split(r"(\s*,\s*(?:and|и)\s+|\s*,\s*|\s+(?:and|и)\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if tok.isdigit():
                n = int(tok)
                anc = f"sch-{n}" if n in valid_schs else ""
                if first:
                    out_parts.append(_xref_html(f"{_sch_word(w, True)}&nbsp;{n}", anc))
                    first = False
                else:
                    out_parts.append(_xref_html(str(n), anc))
            else:
                out_parts.append(tok)
        return "".join(out_parts)

    s = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+(\d+(?:(?:\s*,\s*(?:and|и)\s+|\s*,\s*|\s+(?:and|и)\s+)\d+)+)\b",
        _r_sch_list,
        s,
        flags=re.IGNORECASE,
    )

    def _r_sch_single(m):
        w, n = m.group(1), int(m.group(2))
        l = (m.group(3) or m.group(4) or "").replace(" ", "").replace("(", "").replace(")", "").replace("-", "–")
        return _xref_html(f"{_sch_word(w, False)}&nbsp;{n}{l}", f"sch-{n}" if n in valid_schs else "")

    s = re.sub(
        r"\b(Schemes?|Схем[аы]?)\s+(\d+)(?:\s*\(([a-z](?:\s*[-–,]\s*[a-z])*)\)|([a-z](?:\s*[-–,]\s*[a-z])*))?\b",
        _r_sch_single,
        s,
        flags=re.IGNORECASE,
    )

    # --- Equations ---
    def _eq_anc(raw_n: str) -> str:
        eid = _norm_eq_id(raw_n)
        return eid if eid in valid_eqs else ""

    def _r_eq_range(m):
        n1, n2 = _normalize_eq_label(m.group(2)), _normalize_eq_label(m.group(3))
        p1 = _xref_html(f"Equations&nbsp;({_html.escape(n1)})", _eq_anc(n1))
        p2 = _xref_html(f"({_html.escape(n2)})", _eq_anc(n2))
        return f"{p1}{_xref_html('–')}{p2}"

    s = re.sub(
        rf"\b(Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)\s*[-–—]\s*\(({EQ_NUM_TOKEN_PAT})\)",
        _r_eq_range,
        s,
        flags=re.IGNORECASE,
    )

    def _r_eq_pair(m):
        n1, n2 = _normalize_eq_label(m.group(2)), _normalize_eq_label(m.group(3))
        p1 = _xref_html(f"Equations&nbsp;({_html.escape(n1)})", _eq_anc(n1))
        p2 = _xref_html(f"({_html.escape(n2)})", _eq_anc(n2))
        return f"{p1}{_xref_html(',')}{p2}"

    s = re.sub(
        rf"\b(Equations?|Eqs?\.)\s*\(({EQ_NUM_TOKEN_PAT})\)\s*,\s*\(({EQ_NUM_TOKEN_PAT})\)",
        _r_eq_pair,
        s,
        flags=re.IGNORECASE,
    )

    def _r_eq_single(m):
        n = _normalize_eq_label(m.group(2))
        return _xref_html(f"Equation&nbsp;({_html.escape(n)})", _eq_anc(n))

    s = re.sub(
        rf"\b(Equation|Eq\.)\s*\(({EQ_NUM_TOKEN_PAT})\)",
        _r_eq_single,
        s,
        flags=re.IGNORECASE,
    )

    # --- Sections ---
    def _r_sec_range(m):
        s1, s2 = m.group(2), m.group(3)
        p1 = _xref_html(f"Sections&nbsp;{s1}", _sec_id(s1) if s1 in valid_secs else "")
        p2 = _xref_html(s2, _sec_id(s2) if s2 in valid_secs else "")
        return f"{p1}{_xref_html('–')}{p2}"

    s = re.sub(r"\b(Sections?)\s+(\d+(?:\.\d+)*)\s*[-–—]\s*(\d+(?:\.\d+)*)\b", _r_sec_range, s, flags=re.IGNORECASE)

    def _r_sec_list(m):
        tokens = re.split(r"(\s*,\s*and\s+|\s*,\s*|\s+and\s+)", m.group(2))
        out_parts = []
        first = True
        for tok in tokens:
            if re.fullmatch(r"\d+(?:\.\d+)*", tok):
                anc = _sec_id(tok) if tok in valid_secs else ""
                if first:
                    out_parts.append(_xref_html(f"Sections&nbsp;{tok}", anc))
                    first = False
                else:
                    out_parts.append(_xref_html(tok, anc))
            else:
                out_parts.append(tok)
        return "".join(out_parts)

    s = re.sub(
        r"\b(Sections?)\s+(\d+(?:\.\d+)*(?:(?:\s*,\s*and\s+|\s*,\s*|\s+and\s+)\d+(?:\.\d+)*)+)\b",
        _r_sec_list,
        s,
        flags=re.IGNORECASE,
    )

    s = re.sub(
        r"\b(Section)\s+(\d+(?:\.\d+)*)\b",
        lambda m: _xref_html(f"Section&nbsp;{m.group(2)}", _sec_id(m.group(2)) if m.group(2) in valid_secs else ""),
        s,
        flags=re.IGNORECASE,
    )

    # --- Citations [1–3, 5] ---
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


def _rich_field_html(container: dict, key: str, apply_typography: bool = False) -> str:
    raw = str(container.get(key, ""))
    ref = container.get(f"_{key}_raw_ref")
    typ = container.get(f"{key}_typst", "")
    inl = container.get(f"{key}_inline_maths", [])
    if typ and ref == raw:
        return _typst_inline_to_html(typ, inline_maths=inl, apply_typography=apply_typography)
    res = _html.escape(raw).replace("\n", "<br>")
    return _apply_typography_html(res) if apply_typography else res


def _ensure_trailing_dot_html(html_str: str) -> str:
    s = html_str.rstrip()
    if not s:
        return s
    plain_tail = re.sub(r"<[^>]+>$", "", s)
    if plain_tail and plain_tail[-1] in ".!?…:":
        return s
    return s + "."


# ============================================================================
# РЕНДЕР ТАБЛИЦ И РЕКОМЕНДАЦИЙ
# ============================================================================

def _render_html_table(
    tbl: dict,
    tbl_num: int,
    valid_figs: set[int],
    valid_schs: set[int],
    valid_tbls: set[int],
    valid_eqs: set[str],
    ref_tooltips: dict[int, str],
    valid_secs: set[str],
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
        _typst_inline_to_html(cap_typ, inline_maths=tbl.get("inline_maths"), apply_typography=True)
        if (cap_typ and tbl.get("_caption_raw_ref") == cap_raw)
        else _apply_typography_html(_html.escape(cap_raw))
    )
    cap_html = _linkify_crossrefs_html(cap_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs)
    cap_html = _ensure_trailing_dot_html(cap_html)

    fn_html = _rich_field_html(tbl, "footnote", apply_typography=True)
    if fn_html:
        fn_html = _linkify_crossrefs_html(fn_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs)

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
            c_html = _typst_inline_to_html(str(cell_val), apply_typography=True)
            c_html = _linkify_crossrefs_html(c_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs)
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


def _render_recommendations_html(recommendations: list[dict], valid_ref_count: int) -> str:
    if not recommendations:
        return ""
    cards = []
    for idx, rec in enumerate(recommendations, start=1):
        title_esc = _html.escape(str(rec.get("title", "")).strip())
        authors_esc = _html.escape(str(rec.get("authors", "")).strip())
        venue_esc = _html.escape(str(rec.get("venue", "")).strip())
        publisher_esc = _html.escape(str(rec.get("publisher", "")).strip())
        doi_clean = str(rec.get("doi", "")).replace("https://doi.org/", "").strip()
        doi_esc = _html.escape(doi_clean)
        is_oa = bool(rec.get("is_oa", False))

        title_part = (
            f'<a class="rec-title" href="https://doi.org/{doi_esc}" target="_blank" rel="noopener">{title_esc}</a>'
            if doi_clean
            else f'<span class="rec-title">{title_esc}</span>'
        )
        oa_badge = ' <span class="oa-pill">OA</span>' if is_oa else ""

        venue_line = venue_esc
        if publisher_esc and publisher_esc.lower() not in venue_esc.lower():
            venue_line = f"{venue_esc} ({publisher_esc})" if venue_esc else publisher_esc

        doi_part = (
            f'<div class="rec-doi"><a href="https://doi.org/{doi_esc}" target="_blank" rel="noopener">doi:{doi_esc}</a></div>'
            if doi_clean
            else ""
        )

        conn_nums = [n for n in (rec.get("connected_refs") or []) if isinstance(n, int)]
        conn_html = ""
        if conn_nums:
            links = [
                f'<a class="xref" href="#ref-{n}">{n}</a>' if 1 <= n <= valid_ref_count else f'<span class="xref">{n}</span>'
                for n in conn_nums
            ]
            conn_html = f'<div class="rec-conn">Connected via References [{", ".join(links)}]</div>'

        cards.append(
            f'<div class="rec-card">'
            f'<div class="rec-num">{idx}</div>'
            f'<div class="rec-body">'
            f'<div>{title_part}{oa_badge}</div>'
            f'{f"<div class=rec-authors>{authors_esc}</div>" if authors_esc else ""}'
            f'{f"<div class=rec-venue>{venue_line}</div>" if venue_line else ""}'
            f'{doi_part}{conn_html}'
            f'</div></div>'
        )

    return (
        f'<section id="sec-recommendations" class="recs-section">'
        f'<h2 class="sec-h1">CTA Recommendations</h2>'
        f'<div class="recs-grid">{"".join(cards)}</div>'
        f'<div class="recs-note">Recommendations generated automatically based on the reference list of the article.</div>'
        f'</section>'
    )


# ============================================================================
# ОСНОВНАЯ ФУНКЦИЯ ЭКСПОРТА OJS HTML (.zip)
# ============================================================================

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
    recommendations: list[dict] | None = None,
) -> bytes:
    """
    Генерирует ZIP-архив для OJS: index.html + папка images/ со всей графикой.
    Полностью повторяет функциональность PDF-вёрстки (типографика, кросс-ссылки,
    сноски, уравнения, доп. информация, SDG, рекомендации) без утечки #aq_mark.
    """
    schemes = schemes or []
    recommendations = recommendations or []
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
            for i, b in enumerate([x for x in blocks if x.get("role") == "Equation"])
        }
        valid_secs = _collect_valid_sections(blocks)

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
        corr_authors_with_email = 0
        for a in authors:
            nm = _author_display_name(a)
            if not nm:
                continue
            affs = "".join(str(x).strip() for x in a.get("affil_letters", []) if str(x).strip())
            is_corr = bool(a.get("is_corr", a.get("is_corresponding", False)))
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
                has_em = False
                for ek in ("email_1", "email_2", "email"):
                    em = str(a.get(ek, "")).strip()
                    if em:
                        em_img = _email_to_img_html(em)
                        entry = f"{em_img} ({_html.escape(short_n)})" if short_n else em_img
                        if entry not in corr_emails:
                            corr_emails.append(entry)
                            has_em = True
                if has_em:
                    corr_authors_with_email += 1

            author_spans.append(f'<span class="author-item">{_html.escape(nm)}{sup_html}{orcid_html}</span>')

        aff_lines = []
        for aff in affiliations:
            ltr = str(aff.get("letter", "")).strip()
            txt = str(aff.get("text", "")).strip()
            ror = str(aff.get("colab_url") or aff.get("ror") or "").strip()
            ror_html = (
                f' <a class="ror-badge" href="{_html.escape(ror if ror.startswith("http") else "https://ror.org/" + ror)}" target="_blank" rel="noopener">ROR</a>'
                if ror
                else ""
            )
            if ltr and txt:
                aff_lines.append(f"<li><strong>{_html.escape(ltr)}:</strong> {_html.escape(txt)}{ror_html}</li>")
        if corr_emails:
            corr_lbl = "Corresponding authors" if corr_authors_with_email > 1 else "Corresponding author"
            aff_lines.append(f'<li><strong>* {corr_lbl}:</strong> {", ".join(corr_emails)}</li>')

        # 4. Основной текст, рисунки, схемы, таблицы, уравнения
        toc_links = ['<a href="#sec-abstract" class="toc-l1">Abstract</a>']
        body_parts: list[str] = []
        fn_collector: list[str] = []
        placed_figs, placed_schs, placed_tbls = set(), set(), set()
        h1 = h2 = h3 = 0
        eq_counter = 1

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
                _typst_inline_to_html(cap_typ, inline_maths=item.get("inline_maths"), apply_typography=True)
                if (cap_typ and item.get("_caption_raw_ref") == cap_raw)
                else _apply_typography_html(_html.escape(cap_raw))
            )
            cap_h = _linkify_crossrefs_html(cap_h, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs)
            cap_h = _ensure_trailing_dot_html(cap_h)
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
                h_html = _typst_inline_to_html(
                    b.get("typst_text") or "",
                    inline_maths=b.get("inline_maths"),
                    apply_typography=True,
                )
                h_html = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", h_html).strip()
                if role == "H1 (Section)":
                    h1 += 1
                    h2 = h3 = 0
                    sec_id = _sec_id(f"{h1}")
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l1">{h1}. {h_html}</a>')
                    body_parts.append(f'<h2 id="{sec_id}" class="sec-h1">{h1}. {h_html}</h2>')
                elif role == "H2 (Subsection)":
                    h1 = max(1, h1)
                    h2 += 1
                    h3 = 0
                    sec_id = _sec_id(f"{h1}.{h2}")
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l2">{h1}.{h2}. {h_html}</a>')
                    body_parts.append(f'<h3 id="{sec_id}" class="sec-h2">{h1}.{h2}. {h_html}</h3>')
                else:
                    h1 = max(1, h1)
                    h2 = max(1, h2)
                    h3 += 1
                    sec_id = _sec_id(f"{h1}.{h2}.{h3}")
                    toc_links.append(f'<a href="#{sec_id}" class="toc-l3">{h1}.{h2}.{h3}. {h_html}</a>')
                    body_parts.append(f'<h4 id="{sec_id}" class="sec-h3">{h1}.{h2}.{h3}. {h_html}</h4>')

            elif role == "Body text":
                p_html = _typst_inline_to_html(
                    b.get("typst_text") or "",
                    inline_maths=b.get("inline_maths"),
                    footnotes=b.get("footnotes"),
                    fn_collector=fn_collector,
                    apply_typography=True,
                )
                p_html = _linkify_crossrefs_html(
                    p_html, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs
                )
                body_parts.append(f"<p>{p_html}</p>")

                raw = b.get("raw_text", "")
                for m in fig_mention_re.finditer(raw):
                    spec = re.sub(r"\([^)]*\)", "", m.group(1))
                    spec = re.sub(
                        r"(?<=\d)[a-zA-Z]+(?:\s*[-–—]\s*[a-zA-Z]+)?(?:\s*,\s*[a-zA-Z]+(?:\s*[-–—]\s*[a-zA-Z]+)?)*",
                        "",
                        spec,
                    )
                    spec = re.sub(r"\band\b", ",", spec, flags=re.IGNORECASE)
                    for fn_num in _expand_num_list(spec):
                        fn = fn_num - 1
                        if 0 <= fn < len(figures) and fn not in placed_figs:
                            placed_figs.add(fn)
                            body_parts.append(_render_media_card(fn, is_scheme=False))

                for m in re.finditer(r"\b(?:Schemes?|Схем[аы]?)\s+(\d+(?:\s*(?:[-–—,]|\b(?:and|и)\b)\s*\d+)*)\b", raw, re.IGNORECASE):
                    spec = re.sub(r"\b(?:and|и)\b", ",", m.group(1), flags=re.IGNORECASE)
                    for sn_num in _expand_num_list(spec):
                        sn = sn_num - 1
                        if 0 <= sn < len(schemes) and sn not in placed_schs:
                            placed_schs.add(sn)
                            body_parts.append(_render_media_card(sn, is_scheme=True))

                for m in re.finditer(r"\bTables?\s+(\d+(?:\s*(?:[-–—,]|\band\b)\s*\d+)*)\b", raw, re.IGNORECASE):
                    spec = re.sub(r"\band\b", ",", m.group(1), flags=re.IGNORECASE)
                    for tn_num in _expand_num_list(spec):
                        tn = tn_num - 1
                        if 0 <= tn < len(tables) and tn not in placed_tbls:
                            placed_tbls.add(tn)
                            body_parts.append(
                                _render_html_table(
                                    tables[tn], tn + 1, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs
                                )
                            )

            elif role == "Equation":
                eq_lbl = _normalize_eq_label(b.get("eq_label", eq_counter))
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
                    eq_content = _typst_inline_to_html(b.get("typst_text", ""), apply_typography=True)
                else:
                    ltx = str(b.get("latex", "")).strip()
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
                    _render_html_table(
                        tables[tn], tn + 1, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs
                    )
                )

        # 5. Сноски (с активными кросс-ссылками внутри)
        if fn_collector:
            fn_lis = "".join(
                f'<li id="fn-{i}">{_linkify_crossrefs_html(t, valid_figs, valid_schs, valid_tbls, valid_eqs, ref_tooltips, valid_secs)}</li>'
                for i, t in enumerate(fn_collector, start=1)
            )
            body_parts.append(f'<section class="footnotes-block"><h3>Footnotes</h3><ol>{fn_lis}</ol></section>')

        # 6. Дисклеймеры и CRediT
        credit_parts = []
        for a in authors:
            nm = _author_display_name(a)
            if not nm:
                continue
            sel = set(a.get("credit_roles", []))
            ordered = [r for r in CREDIT_ROLES_ORDER if r in sel]
            for r in a.get("credit_roles", []):
                if r not in ordered and str(r).strip():
                    ordered.append(str(r).strip())
            if ordered:
                credit_parts.append(f"<strong>{_html.escape(nm)}</strong>: {_html.escape(', '.join(ordered))}")
        credit_html = ("; ".join(credit_parts) + ".") if credit_parts else "All authors contributed equally."

        add_info_html = _rich_field_html(disclaimers, "additional_info", apply_typography=True)
        add_photos_html_parts = []
        for ph_i, ph in enumerate(disclaimers.get("additional_photos", []), start=1):
            rel_ph = _pack_image(ph.get("path", ""), f"add_photo_{ph_i}")
            if not rel_ph:
                continue
            ph_txt = _apply_typography_html(_html.escape(str(ph.get("text", "")).strip()).replace("\n", "<br>"))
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
            ("Supplementary materials", _rich_field_html(disclaimers, "supplementary", apply_typography=True)),
            ("Data availability statement", _rich_field_html(disclaimers, "data_availability", apply_typography=True)),
            ("Acknowledgments", _rich_field_html(disclaimers, "acknowledgments", apply_typography=True)),
            ("Author contributions", credit_html),
            ("Conflict of interest", _rich_field_html(disclaimers, "conflict_of_interest", apply_typography=True)),
        ]:
            if d_html.strip():
                disc_cards.append(f'<div class="disc-card"><h4>{d_title}</h4><p>{d_html}</p></div>')

        if add_info_html.strip() or add_photos_block:
            add_cls = " disc-card-body" if disclaimers.get("additional_info_body_style") else ""
            add_p = f"<p>{add_info_html}</p>" if add_info_html.strip() else ""
            disc_cards.append(f'<div class="disc-card{add_cls}"><h4>Additional information</h4>{add_p}{add_photos_block}</div>')

        if disc_cards:
            toc_links.append('<a href="#sec-disclaimers" class="toc-l1">Declarations</a>')

        if ref_items_html:
            toc_links.append('<a href="#sec-references" class="toc-l1">References</a>')

        recs_section_html = _render_recommendations_html(recommendations, len(ref_blocks))
        if recs_section_html:
            toc_links.append('<a href="#sec-recommendations" class="toc-l1">CTA Recommendations</a>')

        # 7. Front matter + Accompanying information (как на стр. 1 PDF)
        title_html = _rich_field_html(meta, "title", apply_typography=False) or _html.escape(title_plain)
        abs_html = _rich_field_html(front_matter, "abstract", apply_typography=True)
        kw_html = _rich_field_html(front_matter, "keywords", apply_typography=True)
        fund_html = _rich_field_html(front_matter, "funding", apply_typography=True) or "None."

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
                kf_h = _typst_inline_to_html(
                    typ_kfs[i],
                    inline_maths=front_matter.get("key_findings_inline_maths"),
                    apply_typography=True,
                )
            else:
                kf_h = _apply_typography_html(_html.escape(str(kf).strip()))
            kf_lis.append(f"<li>{_ensure_trailing_dot_html(kf_h)}</li>")

        kf_block = f'<div class="kf-box"><h3>Key findings</h3><ul>{"".join(kf_lis)}</ul></div>' if kf_lis else ""

        # Supplementary / Transparent peer-review ссылки
        art_num = str(meta.get("issue") or meta.get("article_number") or "10xyz").strip()
        supp_url = f"https://chimicatechnoacta.ru/rt/suppFiles/{_html.escape(art_num)}/0"
        supp_info_parts = []
        if meta.get("has_supp"):
            supp_info_parts.append(f'<div>Supplementary materials: <a href="{supp_url}" target="_blank" rel="noopener">Read</a></div>')
        if meta.get("has_peer_review"):
            supp_info_parts.append(f'<div>Transparent peer-review: <a href="{supp_url}" target="_blank" rel="noopener">Read</a></div>')
        supp_meta_block = (
            f'<h4>Supplementary information</h4>{"".join(supp_info_parts)}'
            if supp_info_parts
            else ""
        )

        # SDG иконка / подпись
        sdg_num = str(meta.get("sdg_number") or "").strip()
        sdg_meta_block = ""
        if sdg_num:
            sdg_pad = sdg_num.zfill(2) if sdg_num.isdigit() else sdg_num
            sdg_abs = _resolve_asset(
                f"assets/sdg/sdg_{sdg_pad}.png",
                f"assets/sdg/sdg_{sdg_num}.png",
                f"assets/sdg/{sdg_num}.png",
            )
            sdg_title = f"SDG {sdg_num} — {SDG_NAMES[sdg_num]}" if sdg_num in SDG_NAMES else f"SDG {sdg_num}"
            if sdg_abs:
                rel_sdg = _pack_image(sdg_abs, f"sdg_{sdg_pad}")
                sdg_meta_block = (
                    f'<h4>Sustainable Development Goals</h4>'
                    f'<div class="sdg-wrap"><img src="{rel_sdg}" alt="{_html.escape(sdg_title)}" title="{_html.escape(sdg_title)}"></div>'
                )
            else:
                sdg_meta_block = f'<h4>Sustainable Development Goals</h4><div>{_html.escape(sdg_title)}</div>'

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
#cta-article-layout .sdg-wrap img {{ width: 68px; height: 68px; border-radius: 4px; margin-top: 4px; }}
#cta-article-layout h2.sec-h1 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 20px; font-weight: 700; line-height: 1.3; text-transform: none; color: var(--primary); border-bottom: 2px solid var(--primary); padding-bottom: 4px; margin: 28px 0 12px; }}
#cta-article-layout h3.sec-h2 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 17px; font-weight: 700; line-height: 1.35; text-transform: none; color: var(--primary); border-bottom: 1px solid var(--accent); padding-bottom: 2px; margin: 22px 0 10px; }}
#cta-article-layout h4.sec-h3 {{ font-family: Georgia, "Liberation Serif", serif; font-size: 15px; font-weight: 700; line-height: 1.35; text-transform: none; color: var(--primary); margin: 16px 0 8px; }}
#cta-article-layout p {{ text-align: justify; -webkit-hyphens: auto; hyphens: auto; margin: 0 0 12px; }}
#cta-article-layout .proof-list-item {{ display: flex; gap: 6px; padding-left: 1.2em; margin: 3px 0; }}
#cta-article-layout .proof-list-marker {{ min-width: 1.6em; flex-shrink: 0; }}
#cta-article-layout .proof-list-body {{ flex: 1; }}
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
#cta-article-layout .disc-card.disc-card-body {{ grid-column: 1 / -1; font-size: 15px; }}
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
#cta-article-layout .recs-section {{ margin-top: 26px; }}
#cta-article-layout .recs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 12px; margin-top: 12px; }}
#cta-article-layout .rec-card {{ display: flex; gap: 10px; background: #fff; border: 1px solid #e5e7eb; border-left: 3px solid var(--primary); border-radius: 6px; padding: 10px 12px; font-family: "Segoe UI", sans-serif; }}
#cta-article-layout .rec-num {{ background: var(--primary); color: #fff; font-size: 11px; font-weight: 700; height: 20px; min-width: 20px; display: flex; align-items: center; justify-content: center; border-radius: 4px; margin-top: 2px; }}
#cta-article-layout .rec-body {{ flex: 1; font-size: 12.5px; line-height: 1.45; }}
#cta-article-layout .rec-title {{ font-weight: 700; color: #1f2937; text-decoration: none; }}
#cta-article-layout .rec-title:hover {{ color: var(--primary); text-decoration: underline; }}
#cta-article-layout .oa-pill {{ display: inline-block; background: #f68212; color: #fff; font-size: 10px; font-weight: 700; padding: 0 5px; border-radius: 3px; vertical-align: middle; margin-left: 4px; }}
#cta-article-layout .rec-authors {{ color: #4b5563; margin-top: 2px; }}
#cta-article-layout .rec-venue {{ color: #374151; margin-top: 2px; }}
#cta-article-layout .rec-doi {{ font-size: 11.5px; margin-top: 2px; }}
#cta-article-layout .rec-conn {{ display: inline-block; margin-top: 5px; background: var(--bg-tint); color: var(--primary); font-size: 11px; padding: 2px 6px; border-radius: 4px; }}
#cta-article-layout .recs-note {{ margin-top: 10px; font-size: 11.5px; color: var(--muted); font-family: "Segoe UI", sans-serif; text-align: center; }}
@media (max-width: 900px) {{
  #cta-article-layout {{ padding: 16px 12px; }}
  #cta-article-layout .article-main {{ padding: 22px 18px; }}
  #cta-article-layout .recs-grid {{ grid-template-columns: 1fr; }}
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
        {supp_meta_block}
        {sdg_meta_block}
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
    {recs_section_html}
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
