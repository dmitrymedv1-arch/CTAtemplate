import difflib
import html as _html
import re
from dataclasses import dataclass
from typing import FrozenSet, List, Tuple

StyleTag = Tuple[str, str]  # (тип_стиля, доп_значение: url для link / текст для aq)


@dataclass(frozen=True)
class StyledToken:
    text: str
    styles: FrozenSet[StyleTag]
    kind: str = "text"  # "text" | "math" | "fn" | "nl"


_INLINE_PATTERN = re.compile(
    r"(?P<math>\[\[MATH_\d+\]\])"
    r"|(?P<fn>\[\[FN_\d+\]\])"
    r"|(?P<aq>\[\[AQ:\s*(?P<aq_body>.*?)\s*\|\s*(?P<aq_comm>.*?)\s*\]\])"
    r"|(?P<nowrap>\{\{(?P<nb_body>(?:[^{}]|\{[^{}]*\})+)\}\})"
    r"|(?P<link>\[(?P<lnk_body>[^\[\]\n]+)\]\((?P<lnk_url>[^()\s\n]+)\))"
    r"|(?P<sub>_\{(?P<sub_body>[^{}]+)\})"
    r"|(?P<sup>\^\{(?P<sup_body>[^{}]+)\})"
    r"|(?P<bold>\*\*(?P<bold_body>.+?)\*\*)"
    r"|(?P<underline>__(?P<und_body>.+?)__)"
    r"|(?P<strike>~~(?P<stk_body>.+?)~~)"
    r"|(?P<italic>\*(?P<it_body>[^*\n]+?)\*)",
    re.DOTALL,
)

# Разделяем буквы, числа (включая десятичные) и спецсимволы,
# чтобы H2O -> H_{2}O или La0.8 -> La_{0.8} определялось как синее форматирование,
# а oxide -> oxides — как замена слова (красное + зелёное).
_PLAIN_TOKEN_RE = re.compile(
    r"\n|[ \t]+|[A-Za-zА-Яа-яЁё]+|\d+(?:\.\d+)?|[^\sA-Za-zА-Яа-яЁё\d]"
)

_STYLE_LABELS_RU = {
    "bold": "жирный",
    "italic": "курсив",
    "underline": "подчёркивание",
    "strike": "зачёркивание",
    "sub": "нижний индекс",
    "sup": "верхний индекс",
    "nowrap": "неразрывная связка",
    "link": "гиперссылка",
    "aq": "комментарий AQ",
}

_DEL_STYLE = (
    "background:#fee2e2;color:#b91c1c;text-decoration:line-through;"
    "padding:0 2px;border-radius:3px;"
)
_ADD_STYLE = (
    "background:#dcfce7;color:#15803d;padding:0 2px;border-radius:3px;"
    "border-bottom:1.5px solid #16a34a;"
)
_FMT_STYLE = (
    "background:#dbeafe;color:#1d4ed8;padding:0 2px;border-radius:3px;"
    "border-bottom:1.5px solid #2563eb;"
)


def _tokenize_markup(
    markup: str,
    active_styles: FrozenSet[StyleTag] = frozenset(),
) -> List[StyledToken]:
    tokens: List[StyledToken] = []
    if not markup:
        return tokens

    pos = 0
    for m in _INLINE_PATTERN.finditer(markup):
        if m.start() > pos:
            plain = markup[pos : m.start()]
            for pt in _PLAIN_TOKEN_RE.findall(plain):
                kind = "nl" if pt == "\n" else "text"
                tokens.append(StyledToken(pt, active_styles, kind))

        if m.group("math"):
            tokens.append(StyledToken(m.group("math"), active_styles, "math"))
        elif m.group("fn"):
            tokens.append(StyledToken(m.group("fn"), active_styles, "fn"))
        elif m.group("aq"):
            tokens.extend(
                _tokenize_markup(
                    m.group("aq_body"),
                    active_styles | {("aq", m.group("aq_comm").strip())},
                )
            )
        elif m.group("nowrap"):
            tokens.extend(
                _tokenize_markup(m.group("nb_body"), active_styles | {("nowrap", "")})
            )
        elif m.group("link"):
            tokens.extend(
                _tokenize_markup(
                    m.group("lnk_body"),
                    active_styles | {("link", m.group("lnk_url").strip())},
                )
            )
        elif m.group("sub"):
            tokens.extend(
                _tokenize_markup(m.group("sub_body"), active_styles | {("sub", "")})
            )
        elif m.group("sup"):
            tokens.extend(
                _tokenize_markup(m.group("sup_body"), active_styles | {("sup", "")})
            )
        elif m.group("bold"):
            tokens.extend(
                _tokenize_markup(m.group("bold_body"), active_styles | {("bold", "")})
            )
        elif m.group("underline"):
            tokens.extend(
                _tokenize_markup(m.group("und_body"), active_styles | {("underline", "")})
            )
        elif m.group("strike"):
            tokens.extend(
                _tokenize_markup(m.group("stk_body"), active_styles | {("strike", "")})
            )
        elif m.group("italic"):
            tokens.extend(
                _tokenize_markup(m.group("it_body"), active_styles | {("italic", "")})
            )

        pos = m.end()

    if pos < len(markup):
        for pt in _PLAIN_TOKEN_RE.findall(markup[pos:]):
            kind = "nl" if pt == "\n" else "text"
            tokens.append(StyledToken(pt, active_styles, kind))

    return tokens


def _render_styled_token(tok: StyledToken) -> str:
    if tok.kind == "nl":
        return "<br>"
    if tok.kind == "math":
        m = re.search(r"(\d+)", tok.text)
        num = m.group(1) if m else "?"
        inner = (
            f"<span style='background:#eef;padding:0 4px;border-radius:3px;"
            f"font-family:monospace;font-size:0.85em;'>[Math {num}]</span>"
        )
    elif tok.kind == "fn":
        m = re.search(r"(\d+)", tok.text)
        num = m.group(1) if m else "?"
        inner = f"<sup style='color:#6B1D1D;'>[fn {num}]</sup>"
    else:
        inner = _html.escape(tok.text)

    style_map = dict(tok.styles)
    if "sub" in style_map:
        inner = f"<sub>{inner}</sub>"
    if "sup" in style_map:
        inner = f"<sup>{inner}</sup>"
    if "bold" in style_map:
        inner = f"<strong>{inner}</strong>"
    if "italic" in style_map:
        inner = f"<em>{inner}</em>"
    if "underline" in style_map:
        inner = f"<u>{inner}</u>"
    if "strike" in style_map:
        inner = f"<s>{inner}</s>"
    if "nowrap" in style_map:
        inner = f"<span style='white-space:nowrap;'>{inner}</span>"
    if "link" in style_map:
        url = _html.escape(style_map["link"], quote=True)
        inner = (
            f"<a href='{url}' target='_blank' "
            f"style='color:inherit;text-decoration:underline;'>{inner}</a>"
        )
    if "aq" in style_map:
        comm = _html.escape(style_map["aq"], quote=True)
        inner = (
            f"<span style='background:#fef08a;padding:0 2px;border-radius:2px;"
            f"border-bottom:2px solid #b45309;' title='Author Query: {comm}'>"
            f"{inner}<sup style='color:#9a3412;font-weight:700;margin-left:1px;'>[AQ]</sup></span>"
        )
    return inner


def _describe_style_diff(old_s: FrozenSet[StyleTag], new_s: FrozenSet[StyleTag]) -> str:
    added = new_s - old_s
    removed = old_s - new_s
    parts: List[str] = []
    for k, v in sorted(added):
        lbl = _STYLE_LABELS_RU.get(k, k)
        if v:
            parts.append(f"+{lbl}: {v[:60]}")
        else:
            parts.append(f"+{lbl}")
    for k, v in sorted(removed):
        lbl = _STYLE_LABELS_RU.get(k, k)
        parts.append(f"−{lbl}")
    return "; ".join(parts) if parts else "изменение форматирования"


def _has_visible_content(toks: List[StyledToken]) -> bool:
    return any(t.text.strip() != "" for t in toks)


def _render_tokens_run(toks: List[StyledToken]) -> str:
    return "".join(_render_styled_token(t) for t in toks)


def build_proof_diff_html(
    old_markup: str,
    new_markup: str,
) -> Tuple[str, dict]:
    """
    Сравнивает old_markup и new_markup по видимому тексту и стилям.
    Возвращает (html_str, {"added": int, "removed": int, "formatted": int}).
    """
    old_toks = _tokenize_markup(old_markup or "")
    new_toks = _tokenize_markup(new_markup or "")

    old_keys = [(t.kind, t.text) for t in old_toks]
    new_keys = [(t.kind, t.text) for t in new_toks]

    matcher = difflib.SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    counts = {"added": 0, "removed": 0, "formatted": 0}
    out_parts: List[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            fmt_buf: List[StyledToken] = []
            fmt_tip = ""

            def _flush_fmt():
                nonlocal fmt_buf, fmt_tip
                if not fmt_buf:
                    return
                if _has_visible_content(fmt_buf):
                    counts["formatted"] += 1
                    tip_esc = _html.escape(fmt_tip, quote=True)
                    has_aq = any(any(k == "aq" for k, _ in t.styles) for t in fmt_buf)
                    span_style = (
                        "border:1px solid #2563eb;padding:0 1px;border-radius:3px;"
                        if has_aq
                        else _FMT_STYLE
                    )
                    out_parts.append(
                        f"<span style='{span_style}' title='{tip_esc}'>"
                        f"{_render_tokens_run(fmt_buf)}</span>"
                    )
                else:
                    out_parts.append(_render_tokens_run(fmt_buf))
                fmt_buf = []
                fmt_tip = ""

            for o_tok, n_tok in zip(old_toks[i1:i2], new_toks[j1:j2]):
                if o_tok.styles == n_tok.styles or n_tok.kind == "nl":
                    _flush_fmt()
                    out_parts.append(_render_styled_token(n_tok))
                else:
                    tip = _describe_style_diff(o_tok.styles, n_tok.styles)
                    if fmt_buf and tip != fmt_tip:
                        _flush_fmt()
                    fmt_tip = tip
                    fmt_buf.append(n_tok)
            _flush_fmt()

        elif tag == "delete":
            seg = old_toks[i1:i2]
            if _has_visible_content(seg):
                counts["removed"] += 1
                out_parts.append(
                    f"<span style='{_DEL_STYLE}' title='Удалено'>"
                    f"{_render_tokens_run(seg)}</span>"
                )
            else:
                out_parts.append(_render_tokens_run(seg))

        elif tag == "insert":
            seg = new_toks[j1:j2]
            if _has_visible_content(seg):
                counts["added"] += 1
                out_parts.append(
                    f"<span style='{_ADD_STYLE}' title='Добавлено'>"
                    f"{_render_tokens_run(seg)}</span>"
                )
            else:
                out_parts.append(_render_tokens_run(seg))

        elif tag == "replace":
            del_seg = old_toks[i1:i2]
            add_seg = new_toks[j1:j2]
            if _has_visible_content(del_seg):
                counts["removed"] += 1
                out_parts.append(
                    f"<span style='{_DEL_STYLE}' title='Удалено'>"
                    f"{_render_tokens_run(del_seg)}</span>"
                )
            if _has_visible_content(add_seg):
                counts["added"] += 1
                out_parts.append(
                    f"<span style='{_ADD_STYLE}' title='Добавлено'>"
                    f"{_render_tokens_run(add_seg)}</span>"
                )

    return "".join(out_parts), counts


def build_proof_diff_snippet_html(
    old_markup: str,
    new_markup: str,
    context_tokens: int = 4,
    max_fragments: int = 3,
) -> Tuple[str, dict]:
    """
    Компактный мини-diff с небольшим контекстом вокруг изменённых мест
    для карточек правой панели «История правок».
    """
    old_toks = _tokenize_markup(old_markup or "")
    new_toks = _tokenize_markup(new_markup or "")

    old_keys = [(t.kind, t.text) for t in old_toks]
    new_keys = [(t.kind, t.text) for t in new_toks]

    matcher = difflib.SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    counts = {"added": 0, "removed": 0, "formatted": 0}
    fragments: List[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            idx = 0
            seg_len = i2 - i1
            while idx < seg_len:
                o_t = old_toks[i1 + idx]
                n_t = new_toks[j1 + idx]
                if o_t.styles != n_t.styles and n_t.kind != "nl":
                    start = idx
                    tip = _describe_style_diff(o_t.styles, n_t.styles)
                    while (
                        idx < seg_len
                        and old_toks[i1 + idx].styles != new_toks[j1 + idx].styles
                        and new_toks[j1 + idx].kind != "nl"
                    ):
                        idx += 1
                    changed_run = new_toks[j1 + start : j1 + idx]
                    if _has_visible_content(changed_run):
                        counts["formatted"] += 1
                        if len(fragments) < max_fragments:
                            ctx_l = _render_tokens_run(
                                new_toks[max(0, j1 + start - context_tokens) : j1 + start]
                            )
                            ctx_r = _render_tokens_run(
                                new_toks[j1 + idx : min(len(new_toks), j1 + idx + context_tokens)]
                            )
                            tip_esc = _html.escape(tip, quote=True)
                            fragments.append(
                                f"{ctx_l}<span style='{_FMT_STYLE}' title='{tip_esc}'>"
                                f"{_render_tokens_run(changed_run)}</span>{ctx_r}"
                            )
                else:
                    idx += 1

        elif tag in ("delete", "insert", "replace"):
            del_seg = old_toks[i1:i2] if tag in ("delete", "replace") else []
            add_seg = new_toks[j1:j2] if tag in ("insert", "replace") else []
            has_del = _has_visible_content(del_seg)
            has_add = _has_visible_content(add_seg)
            if has_del:
                counts["removed"] += 1
            if has_add:
                counts["added"] += 1
            if (has_del or has_add) and len(fragments) < max_fragments:
                ctx_l = _render_tokens_run(new_toks[max(0, j1 - context_tokens) : j1])
                ctx_r = _render_tokens_run(
                    new_toks[j2 : min(len(new_toks), j2 + context_tokens)]
                )
                mid = ""
                if has_del:
                    mid += f"<span style='{_DEL_STYLE}'>{_render_tokens_run(del_seg)}</span>"
                if has_add:
                    mid += f"<span style='{_ADD_STYLE}'>{_render_tokens_run(add_seg)}</span>"
                fragments.append(f"{ctx_l}{mid}{ctx_r}")

    if not fragments:
        return "", counts
    total_edits = counts["added"] + counts["removed"] + counts["formatted"]
    suffix = " …" if total_edits > len(fragments) else ""
    return " &nbsp;·&nbsp; ".join(fragments) + suffix, counts


def build_latex_diff_html(old_latex: str, new_latex: str) -> Tuple[str, dict]:
    """Компактный diff для исходного LaTeX-кода уравнений."""
    tok_re = re.compile(r"\\[A-Za-z]+|[A-Za-z0-9]+|\s+|.")
    a = tok_re.findall(old_latex or "")
    b = tok_re.findall(new_latex or "")
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    counts = {"added": 0, "removed": 0, "formatted": 0}
    parts: List[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(_html.escape("".join(b[j1:j2])))
        elif tag == "delete":
            txt = "".join(a[i1:i2])
            if txt.strip():
                counts["removed"] += 1
                parts.append(f"<span style='{_DEL_STYLE}'>{_html.escape(txt)}</span>")
            else:
                parts.append(_html.escape(txt))
        elif tag == "insert":
            txt = "".join(b[j1:j2])
            if txt.strip():
                counts["added"] += 1
                parts.append(f"<span style='{_ADD_STYLE}'>{_html.escape(txt)}</span>")
            else:
                parts.append(_html.escape(txt))
        elif tag == "replace":
            d_txt = "".join(a[i1:i2])
            a_txt = "".join(b[j1:j2])
            if d_txt.strip():
                counts["removed"] += 1
                parts.append(f"<span style='{_DEL_STYLE}'>{_html.escape(d_txt)}</span>")
            if a_txt.strip():
                counts["added"] += 1
                parts.append(f"<span style='{_ADD_STYLE}'>{_html.escape(a_txt)}</span>")

    html_out = (
        "<code style='font-size:12px;white-space:pre-wrap;word-break:break-word;'>"
        + "".join(parts)
        + "</code>"
    )
    return html_out, counts
