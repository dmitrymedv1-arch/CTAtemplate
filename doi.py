import concurrent.futures
import csv
import hashlib
import html
import logging
import os
import re
import sqlite3
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "doi_cache.db")
LTWA_CSV_PATH = os.path.join(BASE_DIR, "ltwa.csv")

CROSSREF_API_URL = "https://api.crossref.org/works"
CROSSREF_HEADERS = {
    "User-Agent": "CTA-Typesetter/1.0 (mailto:chimicatechnoacta@urfu.ru)"
}
CROSSREF_WORKERS = 6
CROSSREF_RETRY_WORKERS = 3
REQUEST_TIMEOUT = 25
MAX_RETRY_ROUNDS = 3
RETRY_DELAY_SEC = 0.8
CACHE_TTL_HOURS = 1


def _escape_typst(text: str) -> str:
    if not isinstance(text, str):
        return ""
    for ch in ("\\", "#", "$", "*", "_", "`", "<", ">", "@", "[", "]", "~", "{", "}"):
        text = text.replace(ch, "\\" + ch)
    return text


class DOICache:
    """Локальный SQLite-кэш метаданных Crossref."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS doi_cache (
                        doi TEXT PRIMARY KEY,
                        metadata TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        accessed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_doi ON doi_cache(doi)")
        except Exception as e:
            logger.error(f"DOICache init error: {e}")

    def get(self, doi: str) -> Optional[Dict[str, Any]]:
        import json

        try:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    'SELECT metadata FROM doi_cache WHERE doi = ? AND datetime(accessed_at) > datetime("now", ?)',
                    (doi.lower(), f"-{CACHE_TTL_HOURS} hours"),
                ).fetchone()
                if row:
                    conn.execute(
                        "UPDATE doi_cache SET accessed_at = CURRENT_TIMESTAMP WHERE doi = ?",
                        (doi.lower(),),
                    )
                    return json.loads(row[0])
        except Exception as e:
            logger.error(f"DOICache get error ({doi}): {e}")
        return None

    def set(self, doi: str, metadata: Dict[str, Any]):
        import json

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO doi_cache (doi, metadata) VALUES (?, ?)",
                    (doi.lower(), json.dumps(metadata, ensure_ascii=False)),
                )
        except Exception as e:
            logger.error(f"DOICache set error ({doi}): {e}")


class JournalAbbreviation:
    """Сокращение названий журналов по LTWA в стиле CTA ({J Abbr} без точек)."""

    def __init__(self, csv_path: str = LTWA_CSV_PATH):
        self.ltwa_data: Dict[str, Optional[str]] = {}
        self.ltwa_plain: Dict[str, Optional[str]] = {}
        self.ltwa_stems: Dict[str, Optional[str]] = {}
        self.uppercase_abbreviations = {
            "acs", "ecs", "rsc", "ieee", "iet", "acm", "aims", "bmc", "bmj", "npj"
        }
        self.special_endings = {
            "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
            "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
            "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
        }
        self._load_ltwa(csv_path)

    def _load_ltwa(self, csv_path: str):
        if not os.path.exists(csv_path):
            logger.warning(f"LTWA file not found at {csv_path}; full journal names will be used.")
            return
        try:
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter="\t")
                next(reader, None)
                for row in reader:
                    if len(row) >= 2:
                        word = row[0].strip()
                        abbr = row[1].strip() if row[1].strip() else None
                        if word:
                            self.ltwa_data[word] = abbr
                            plain = self._strip_accents(word.lower())
                            self.ltwa_plain.setdefault(plain, abbr)
                            if plain.endswith("-"):
                                stem = plain[:-1]
                                if stem:
                                    self.ltwa_stems.setdefault(stem, abbr)
        except Exception as e:
            logger.error(f"Error loading LTWA: {e}")


    @staticmethod
    def _strip_accents(text: str) -> str:
        return "".join(
            ch for ch in unicodedata.normalize("NFD", text)
            if unicodedata.category(ch) != "Mn"
        )

    def _abbreviate_word(self, word: str) -> str:
        word_lower = word.lower()
        word_plain = self._strip_accents(word_lower)
        has_accents = (word_lower != word_plain)

        def _finalize(abbr: Optional[str]) -> str:
            if not abbr or abbr.lower() == "n.a.":
                return word
            return abbr if has_accents else self._strip_accents(abbr)

        if word_lower in self.ltwa_data:
            return _finalize(self.ltwa_data[word_lower])

        # Проверка множественного числа (-s, -es) по словарю точных слов
        for suffix in ("s", "es"):
            if word_lower.endswith(suffix) and len(word_lower) > len(suffix) + 2:
                singular = word_lower[:-len(suffix)]
                if singular in self.ltwa_data:
                    return _finalize(self.ltwa_data[singular])

        # Быстрый поиск точного совпадения без диакритики и самой длинной основы с дефисом
        if word_plain in self.ltwa_plain:
            return _finalize(self.ltwa_plain[word_plain])

        for length in range(len(word_plain), 0, -1):
            prefix = word_plain[:length]
            if prefix in self.ltwa_stems:
                return _finalize(self.ltwa_stems[prefix])

        return word

    def _extract_special_endings(self, journal_name: str) -> Tuple[str, str]:
        patterns = [
            r"\s+([A-Z])\s*$",
            r"\s+([IVX]+)\s*$",
            r"\s+Part\s+([A-Z0-9]+)\s*$",
            r"\s+([A-Z]):\s+[A-Z]",
        ]
        for pattern in patterns:
            m = re.search(pattern, journal_name)
            if m:
                ending = m.group(1)
                if ending in self.special_endings or re.match(r"^[A-Z]$", ending):
                    return journal_name[: m.start()].strip(), ending
        return journal_name, ""

    def abbreviate_cta(self, journal_name: str) -> str:
        """Возвращает сокращение журнала без точек (формат CTA)."""
        if not journal_name:
            return ""
        base_name, special_ending = self._extract_special_endings(journal_name)
        stop_words = {"a", "an", "the", "of", "in", "and", "&", "for", "on", "with", "by"}
        words = [w.replace(":", "") for w in base_name.split() if w.lower() not in stop_words]

        if len(words) <= 1:
            result = journal_name.replace(".", "")
        else:
            abbr_words = []
            for i, word in enumerate(words):
                orig_first = word[0]
                abbreviated = self._abbreviate_word(word)
                if abbreviated and orig_first.isupper():
                    abbreviated = abbreviated[0].upper() + abbreviated[1:]
                if i == 0 and abbreviated.lower() in self.uppercase_abbreviations:
                    abbreviated = abbreviated.upper()
                abbr_words.append(abbreviated.replace(".", ""))
            result = " ".join(abbr_words)

        if special_ending:
            if ":" in journal_name and f"{special_ending}:" in journal_name:
                result += f" {special_ending}:"
                after_colon = journal_name.split(f"{special_ending}:", 1)[1].strip()
                if after_colon:
                    result += f" {self.abbreviate_cta(after_colon)}"
            else:
                result += f" {special_ending}"

        return re.sub(r"\s+", " ", result).strip()


_doi_cache = DOICache()
_journal_abbrev = JournalAbbreviation()


def find_explicit_doi(reference: str) -> Optional[str]:
    """Ищет явный DOI в тексте ссылки."""
    if not reference:
        return None
    patterns = [
        r"https?://(?:dx\.)?doi\.org/(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)",
        r"doi:\s*(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)",
        r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b",
    ]
    for pat in patterns:
        m = re.search(pat, reference, re.IGNORECASE)
        if m:
            return m.group(1).rstrip(".,;:)]")
    return None


def find_bibliographic_doi(reference: str) -> Optional[str]:
    """Прямой библиографический поиск DOI через Crossref API."""
    clean_ref = re.sub(r"^\s*\[\d+\]\s*", "", reference or "")
    clean_ref = re.sub(r"\s*(https?://(?:dx\.)?doi\.org/|doi:)\s*[^\s,;]+", "", clean_ref, flags=re.IGNORECASE).strip()
    if len(clean_ref) < 25:
        return None
    try:
        resp = requests.get(
            CROSSREF_API_URL,
            params={"query.bibliographic": clean_ref, "rows": 1},
            headers=CROSSREF_HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code == 200:
            items = resp.json().get("message", {}).get("items", [])
            if items and items[0].get("DOI"):
                return str(items[0]["DOI"]).strip()
    except Exception as e:
        logger.error(f"Crossref bibliographic search error: {e}")
    return None


def _normalize_name(name: str) -> str:
    if not name:
        return ""
    if any(ch in name for ch in ("-", "'", "’")):
        parts = re.split(r"([-'’])", name)
        return "".join(
            p if p in ("-", "'", "’") else (p[0].upper() + p[1:].lower() if len(p) > 1 else p.upper())
            for p in parts
            if p
        )
    return name[0].upper() + name[1:].lower() if len(name) > 1 else name.upper()


def _clean_crossref_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"&[^;]+;", "", text)
    text = re.sub(r"\s+", " ", text.replace("\n", " ").replace("\r", "")).strip()
    if text and (text.isupper() or sum(1 for c in text if c.isupper()) > len(text) * 0.7):
        text = text.title()
        for w in ("a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "by", "in", "of", "with", "as", "is", "via", "vs", "vs."):
            text = re.sub(rf"\b{w.title()}\b", w, text)
    return text


def fetch_crossref_metadata(doi: str) -> Optional[Dict[str, Any]]:
    """Получает метаданные по DOI (сначала из кэша, затем прямым запросом к Crossref)."""
    cached = _doi_cache.get(doi)
    if cached:
        return cached

    try:
        url = f"{CROSSREF_API_URL}/{requests.utils.quote(doi, safe='')}"
        resp = requests.get(url, headers=CROSSREF_HEADERS, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None
        msg = resp.json().get("message", {})
        if not msg:
            return None

        authors = []
        for a in msg.get("author", []):
            authors.append({
                "given": a.get("given", ""),
                "family": _normalize_name(a.get("family", "")),
            })

        title = _clean_crossref_text(msg["title"][0]) if msg.get("title") else ""
        journal = _clean_crossref_text(msg["container-title"][0]) if msg.get("container-title") else ""

        year = None
        for field in ("published-print", "published", "issued", "published-online", "created"):
            dp = msg.get(field, {}).get("date-parts", [])
            if dp and dp[0] and len(dp[0]) > 0:
                year = dp[0][0]
                break

        metadata = {
            "authors": authors,
            "title": title,
            "journal": journal,
            "year": year,
            "volume": str(msg.get("volume", "") or "").strip(),
            "issue": str(msg.get("issue", "") or "").strip(),
            "pages": str(msg.get("page", "") or "").strip(),
            "article_number": str(msg.get("article-number", "") or "").strip(),
            "doi": doi.strip(),
        }
        _doi_cache.set(doi, metadata)
        return metadata
    except Exception as e:
        logger.error(f"Crossref metadata fetch error ({doi}): {e}")
        return None


def _format_cta_pages(pages: str, article_number: str) -> str:
    if pages:
        if "-" in pages:
            start, end = [p.strip() for p in pages.split("-", 1)]
            if len(start) == len(end) and len(start) > 1 and start[:-1] == end[:-1]:
                return f"{start}–{end[-1]}"
            if len(start) > 2 and len(end) > 2 and start[:-2] == end[:-2]:
                return f"{start}–{end[-2:]}"
            return f"{start}–{end}"
        return pages.strip()
    return (article_number or "").strip()


def format_cta_reference(metadata: Dict[str, Any]) -> Tuple[str, str]:
    """
    Форматирует метаданные в стиль CTA (Style 4).
    Возвращает (raw_text, typst_text).
    """
    author_parts = []
    for a in metadata.get("authors", []):
        given = a.get("given", "").strip()
        family = a.get("family", "").strip()
        if not family:
            continue
        inits = [tok[0].upper() for tok in re.split(r"[\s\-]+", given) if tok][:2]
        init_str = "".join(inits)
        author_parts.append(f"{family} {init_str}".strip())

    authors_str = ", ".join(author_parts)
    title = metadata.get("title", "").rstrip(".")
    journal_abbr = _journal_abbrev.abbreviate_cta(metadata.get("journal", ""))
    year = str(metadata.get("year") or "")
    vol = metadata.get("volume", "")
    issue = metadata.get("issue", "")
    issue_part = f"({issue})" if issue else ""
    pages_str = _format_cta_pages(metadata.get("pages", ""), metadata.get("article_number", ""))
    doi = metadata.get("doi", "")

    raw_text = f"{authors_str}. {title}. {journal_abbr}. {year};{vol}{issue_part}:{pages_str}. doi:{doi}"
    raw_text = re.sub(r"\.\.+", ".", raw_text)

    typst_text = (
        f"{_escape_typst(authors_str)}. "
        f"{_escape_typst(title)}. "
        f"#emph[{_escape_typst(journal_abbr)}]. "
        f"{_escape_typst(year)};{_escape_typst(vol)}{_escape_typst(issue_part)}:{_escape_typst(pages_str)}. "
        f"doi:{doi}"
    )
    typst_text = re.sub(r"\.\.+", ".", typst_text)
    return raw_text, typst_text


def _get_missing_fields(metadata: Dict[str, Any]) -> List[str]:
    missing = []
    if not metadata.get("volume"):
        missing.append("volume")
    if not metadata.get("pages") and not metadata.get("article_number"):
        missing.append("pages/article number")
    return missing


def _metadata_hash(metadata: Dict[str, Any]) -> str:
    doi_norm = re.sub(r"^(https?://(?:dx\.)?doi\.org/|doi:)", "", metadata.get("doi", ""), flags=re.IGNORECASE).lower().strip()
    if doi_norm:
        return hashlib.md5(doi_norm.encode("utf-8")).hexdigest()
    authors_h = "|".join(sorted(a.get("family", "").lower() for a in metadata.get("authors", [])))
    key = f"{authors_h}||{metadata.get('title', '')[:50].lower()}||{metadata.get('year', '')}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()


def process_reference_blocks(
    blocks: List[Dict[str, Any]],
    force: bool = False,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, int]:
    """
    Автоматически обрабатывает все блоки с role == 'References'.
    - Явный DOI + полные метаданные -> сразу форматирует в стиль CTA.
    - Библиографический поиск -> форматирует в стиль CTA и ставит флаг 'bib_pending'
      для подтверждения или отклонения оператором.
    - Неполные метаданные или DOI не найден -> оставляет исходный текст без изменений.
    - 3 цикла повторений для неудачных запросов к Crossref.
    """
    ref_blocks = [b for b in blocks if b.get("role") == "References"]
    to_process = [b for b in ref_blocks if force or not b.get("cta_ref_info")]

    if not to_process:
        _refresh_duplicates(ref_blocks)
        return _collect_summary(ref_blocks)

    total = len(to_process)

    # Шаг 1: поиск DOI (явный в raw_text / typst_text -> библиографический)
    def _resolve_doi(blk: Dict[str, Any]) -> Tuple[int, Optional[str], Optional[str]]:
        raw = blk.get("raw_text", "")
        typ = blk.get("typst_text", "")
        exp = find_explicit_doi(raw) or find_explicit_doi(typ)
        if exp:
            return blk["id"], exp, "explicit"
        bib = find_bibliographic_doi(raw)
        if bib:
            return blk["id"], bib, "bibliographic"
        return blk["id"], None, None

    doi_map: Dict[int, Tuple[Optional[str], Optional[str]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=CROSSREF_WORKERS) as ex:
        futures = {ex.submit(_resolve_doi, b): b for b in to_process}
        done = 0
        for fut in concurrent.futures.as_completed(futures):
            bid, doi, src = fut.result()
            doi_map[bid] = (doi, src)
            done += 1
            if progress_callback:
                progress_callback(0.4 * (done / total), f"Поиск DOI: {done}/{total}")

    # Шаг 2: загрузка метаданных Crossref + 3 цикла повторений для сбойных
    unique_dois = list({d for d, _ in doi_map.values() if d})
    meta_map: Dict[str, Optional[Dict[str, Any]]] = {}

    if unique_dois:
        with concurrent.futures.ThreadPoolExecutor(max_workers=CROSSREF_WORKERS) as ex:
            futs = {ex.submit(fetch_crossref_metadata, d): d for d in unique_dois}
            done = 0
            for fut in concurrent.futures.as_completed(futs):
                d = futs[fut]
                meta_map[d] = fut.result()
                done += 1
                if progress_callback:
                    progress_callback(
                        0.4 + 0.4 * (done / len(unique_dois)),
                        f"Загрузка метаданных: {done}/{len(unique_dois)}",
                    )

        for attempt in range(1, MAX_RETRY_ROUNDS + 1):
            failed = [d for d, m in meta_map.items() if m is None]
            if not failed:
                break
            if progress_callback:
                progress_callback(
                    0.8 + 0.05 * attempt,
                    f"Повторная попытка {attempt}/{MAX_RETRY_ROUNDS} для {len(failed)} DOI...",
                )
            time.sleep(RETRY_DELAY_SEC * attempt)
            with concurrent.futures.ThreadPoolExecutor(max_workers=CROSSREF_RETRY_WORKERS) as ex:
                futs = {ex.submit(fetch_crossref_metadata, d): d for d in failed}
                for fut in concurrent.futures.as_completed(futs):
                    meta_map[futs[fut]] = fut.result()

    # Шаг 3: применение форматирования CTA
    for b in to_process:
        orig_raw = b.get("raw_text", "")
        orig_typst = b.get("typst_text", "")
        doi, src = doi_map.get(b["id"], (None, None))
        metadata = meta_map.get(doi) if doi else None

        if not doi or not metadata:
            b["cta_ref_info"] = {
                "status": "not_found",
                "source": src,
                "doi": doi or "",
                "original_raw": orig_raw,
                "original_typst": orig_typst,
                "formatted_raw": "",
                "formatted_typst": "",
                "missing_fields": [],
                "duplicate_of": None,
                "meta_hash": "",
            }
            continue

        missing = _get_missing_fields(metadata)
        if missing:
            b["cta_ref_info"] = {
                "status": "incomplete",
                "source": src,
                "doi": doi,
                "original_raw": orig_raw,
                "original_typst": orig_typst,
                "formatted_raw": "",
                "formatted_typst": "",
                "missing_fields": missing,
                "duplicate_of": None,
                "meta_hash": _metadata_hash(metadata),
            }
            continue

        fmt_raw, fmt_typst = format_cta_reference(metadata)
        status = "explicit_ok" if src == "explicit" else "bib_pending"

        b["raw_text"] = fmt_raw
        b["typst_text"] = fmt_typst
        b["cta_ref_info"] = {
            "status": status,
            "source": src,
            "doi": doi,
            "original_raw": orig_raw,
            "original_typst": orig_typst,
            "formatted_raw": fmt_raw,
            "formatted_typst": fmt_typst,
            "missing_fields": [],
            "duplicate_of": None,
            "meta_hash": _metadata_hash(metadata),
        }

    _refresh_duplicates(ref_blocks)
    if progress_callback:
        progress_callback(1.0, "Обработка ссылок завершена.")
    return _collect_summary(ref_blocks)


def _refresh_duplicates(ref_blocks: List[Dict[str, Any]]):
    seen: Dict[str, int] = {}
    for ref_idx, b in enumerate(ref_blocks, start=1):
        info = b.get("cta_ref_info")
        if not info:
            continue
        h = info.get("meta_hash", "")
        if h and h in seen:
            info["duplicate_of"] = seen[h]
        else:
            info["duplicate_of"] = None
            if h:
                seen[h] = ref_idx


def _collect_summary(ref_blocks: List[Dict[str, Any]]) -> Dict[str, int]:
    summary = {
        "total": len(ref_blocks),
        "explicit_ok": 0,
        "bib_pending": 0,
        "bib_accepted": 0,
        "bib_rejected": 0,
        "incomplete": 0,
        "not_found": 0,
        "duplicates": 0,
    }
    for b in ref_blocks:
        info = b.get("cta_ref_info")
        if not info:
            continue
        st_key = info.get("status", "")
        if st_key in summary:
            summary[st_key] += 1
        if info.get("duplicate_of"):
            summary["duplicates"] += 1
    return summary


def accept_bibliographic_ref(block: Dict[str, Any]):
    """Оператор подтверждает форматирование, найденное библиографическим поиском."""
    info = block.get("cta_ref_info")
    if not info:
        return
    if info.get("formatted_raw"):
        block["raw_text"] = info["formatted_raw"]
        block["typst_text"] = info["formatted_typst"]
    info["status"] = "bib_accepted"


def reject_bibliographic_ref(block: Dict[str, Any]):
    """Оператор отклоняет форматирование и возвращает исходный текст ссылки."""
    info = block.get("cta_ref_info")
    if not info:
        return
    block["raw_text"] = info.get("original_raw", block.get("raw_text", ""))
    block["typst_text"] = info.get("original_typst", block.get("typst_text", ""))
    info["status"] = "bib_rejected"

def apply_manual_doi_to_block(
    block: Dict[str, Any],
    raw_doi_input: str,
    all_blocks: List[Dict[str, Any]],
) -> Tuple[bool, str]:
    """
    Применяет введённый вручную DOI (в любом формате) к блоку References,
    запрашивает Crossref и форматирует ссылку в стиль CTA.
    """
    doi = find_explicit_doi(raw_doi_input)
    if not doi:
        return False, "Не удалось распознать формат DOI. Пример: 10.1007/s12598-024-03027-7"

    metadata = None
    for attempt in range(MAX_RETRY_ROUNDS):
        metadata = fetch_crossref_metadata(doi)
        if metadata:
            break
        time.sleep(RETRY_DELAY_SEC)

    if not metadata:
        return False, f"Crossref не вернул данные по DOI: {doi}"

    fmt_raw, fmt_typst = format_cta_reference(metadata)
    orig_raw = (block.get("cta_ref_info") or {}).get("original_raw") or block.get("raw_text", "")
    orig_typst = (block.get("cta_ref_info") or {}).get("original_typst") or block.get("typst_text", "")
    missing = _get_missing_fields(metadata)

    block["raw_text"] = fmt_raw
    block["typst_text"] = fmt_typst
    block["cta_ref_info"] = {
        "status": "explicit_ok",
        "source": "manual",
        "doi": doi,
        "original_raw": orig_raw,
        "original_typst": orig_typst,
        "formatted_raw": fmt_raw,
        "formatted_typst": fmt_typst,
        "missing_fields": missing,
        "duplicate_of": None,
        "meta_hash": _metadata_hash(metadata),
    }

    ref_blocks = [b for b in all_blocks if b.get("role") == "References"]
    _refresh_duplicates(ref_blocks)

    if missing:
        return True, f"Ссылка собрана по DOI `{doi}`, но в Crossref отсутствуют поля: {', '.join(missing)} (проверьте результат)."
    return True, f"Ссылка успешно собрана по DOI `{doi}`."
