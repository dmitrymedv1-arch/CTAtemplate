import datetime
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import requests

try:
    import streamlit as st
except ImportError:
    st = None

import doi as cta_doi

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DB_PATH = os.path.join(BASE_DIR, "openalex_rec_cache.db")
OPENALEX_BASE_URL = "https://api.openalex.org"
MAILTO = "chimicatechnoacta@urfu.ru"
HEADERS = {"User-Agent": f"CTA-Typesetter/1.0 (mailto:{MAILTO})"}

REQUEST_TIMEOUT = 25
BATCH_SIZE = 50
CURSOR_PAGE_SIZE = 200
CACHE_TTL_DAYS = 7

# Базовые английские + общенаучные стоп-слова (без зависимости от nltk.download)
EN_STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "could", "did", "do", "does", "doing",
    "down", "during", "each", "few", "for", "from", "further", "had", "has", "have",
    "having", "he", "her", "here", "hers", "herself", "him", "himself", "his", "how",
    "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most",
    "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
    "other", "our", "ours", "ourselves", "out", "over", "own", "same", "she", "should",
    "so", "some", "such", "than", "that", "the", "their", "theirs", "them", "themselves",
    "then", "there", "these", "they", "this", "those", "through", "to", "too", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where", "which", "while",
    "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
    "via", "using", "used", "use", "based", "toward", "towards", "within", "without",
}

SCIENTIFIC_STOPWORDS = {
    "study", "studies", "research", "paper", "article", "review", "analysis", "analyses",
    "investigation", "investigations", "effect", "effects", "property", "properties",
    "performance", "behavior", "behaviour", "characterization", "characterisation",
    "synthesis", "development", "preparation", "fabrication", "application", "applications",
    "method", "methods", "approach", "approaches", "result", "results", "discussion",
    "conclusion", "conclusions", "introduction", "experimental", "experiment", "experiments",
    "measurement", "measurements", "observation", "observations", "technique", "techniques",
    "technology", "technologies", "material", "materials", "system", "systems",
    "process", "processes", "structure", "structures", "model", "models",
    "high", "low", "temperature", "temperatures", "pressure", "different", "various",
    "several", "important", "significant", "novel", "new", "recent", "current",
    "potential", "possible", "good", "better", "best", "higher", "lower", "strong",
    "large", "small", "major", "minor", "main", "primary", "secondary", "critical",
    "essential", "general", "specific", "similar", "multiple", "common", "standard",
    "advanced", "basic", "fundamental", "theoretical", "practical", "computational",
    "numerical", "analytical", "enhance", "enhanced", "improve", "improved", "evaluate",
    "evaluation", "assessment", "comparison", "design", "control", "mechanism", "state",
    "type", "role", "factor", "condition", "data", "sample", "sub",
}

IRREGULAR_PLURALS = {
    "analyses": "analysis", "axes": "axis", "bases": "basis", "criteria": "criterion",
    "hypotheses": "hypothesis", "indices": "index", "phenomena": "phenomenon",
    "radii": "radius", "syntheses": "synthesis", "oxides": "oxide",
    "composites": "composite", "nanoparticles": "nanoparticle",
    "nanostructures": "nanostructure", "polymers": "polymer", "ceramics": "ceramic",
    "alloys": "alloy", "coatings": "coating", "films": "film", "layers": "layer",
    "interfaces": "interface", "surfaces": "surface", "catalysts": "catalyst",
    "sensors": "sensor", "electrodes": "electrode", "electrolytes": "electrolyte",
    "membranes": "membrane", "cathodes": "cathode", "anodes": "anode",
    "batteries": "battery", "cells": "cell", "powders": "powder", "crystals": "crystal",
    "ions": "ion", "atoms": "atom", "molecules": "molecule", "electrons": "electron",
    "protons": "proton", "complexes": "complex", "compounds": "compound",
    "solutions": "solution", "reactions": "reaction", "properties": "property",
    "activities": "activity", "efficiencies": "efficiency", "conductivities": "conductivity",
}


# ============================================================================
# КЭШ OPENALEX В SQLite
# ============================================================================

def _init_cache_db() -> None:
    try:
        with sqlite3.connect(CACHE_DB_PATH) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS oa_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
    except Exception as e:
        logger.warning(f"OpenAlex cache init error: {e}")


def _cache_get(key: str) -> Optional[Any]:
    _init_cache_db()
    try:
        now_iso = datetime.datetime.now().isoformat()
        with sqlite3.connect(CACHE_DB_PATH) as conn:
            row = conn.execute(
                "SELECT payload FROM oa_cache WHERE cache_key = ? AND expires_at > ?",
                (key, now_iso),
            ).fetchone()
            if row:
                return json.loads(row[0])
    except Exception as e:
        logger.debug(f"Cache get error ({key}): {e}")
    return None


def _cache_set(key: str, data: Any, ttl_days: int = CACHE_TTL_DAYS) -> None:
    _init_cache_db()
    try:
        exp_iso = (datetime.datetime.now() + datetime.timedelta(days=ttl_days)).isoformat()
        with sqlite3.connect(CACHE_DB_PATH) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO oa_cache (cache_key, payload, expires_at) VALUES (?, ?, ?)",
                (key, json.dumps(data, ensure_ascii=False), exp_iso),
            )
    except Exception as e:
        logger.debug(f"Cache set error ({key}): {e}")


def get_openalex_api_key() -> str:
    """Читает OPENALEX_API_KEY из st.secrets или переменных окружения."""
    if st is not None:
        try:
            key = st.secrets.get("OPENALEX_API_KEY", "")
            if key:
                return str(key).strip()
        except Exception:
            pass
    return str(os.environ.get("OPENALEX_API_KEY", "")).strip()


# ============================================================================
# ЛЕММАТИЗАЦИЯ И АНАЛИЗ КЛЮЧЕВЫХ СЛОВ (НА ОСНОВЕ app (1).py)
# ============================================================================

class TitleKeywordsAnalyzer:
    def __init__(self):
        self.stop_words = EN_STOPWORDS
        self.scientific_stopwords = SCIENTIFIC_STOPWORDS

    def _get_lemma(self, word: str) -> str:
        if not word or len(word) < 3:
            return word.lower()
        w = word.lower()
        if w in IRREGULAR_PLURALS:
            return IRREGULAR_PLURALS[w]
        if w.endswith("ies") and len(w) > 4:
            return w[:-3] + "y"
        if w.endswith(("ches", "shes", "xes", "zes", "sses")) and len(w) > 5:
            return w[:-2]
        if w.endswith("s") and not w.endswith(("ss", "us", "is", "ys", "as")) and len(w) > 3:
            return w[:-1]
        return w

    def _get_base_form(self, word: str) -> str:
        lemma = self._get_lemma(word)
        for suf, repl in (
            ("isation", "ize"),
            ("ization", "ize"),
            ("ication", "y"),
            ("ation", "e"),
            ("ition", "e"),
            ("ution", "e"),
            ("ment", ""),
            ("ness", ""),
            ("ity", "e"),
            ("ical", ""),
            ("ing", ""),
            ("ed", ""),
        ):
            if lemma.endswith(suf) and len(lemma) > len(suf) + 3:
                return lemma[:-len(suf)] + repl
        return lemma

    def preprocess_content_words(self, text: str) -> List[Dict[str, str]]:
        if not text:
            return []
        clean = re.sub(r"<[^>]+>", " ", str(text).lower())
        clean = re.sub(r"[^a-z\s-]", " ", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        out = []
        for w in clean.split():
            if "-" in w or len(w) < 3 or w in self.stop_words:
                continue
            lemma = self._get_base_form(w)
            if len(lemma) >= 3 and lemma not in self.scientific_stopwords and lemma not in self.stop_words:
                out.append({"original": w, "lemma": lemma, "type": "content"})
        return out

    def extract_compound_words(self, text: str) -> List[Dict[str, str]]:
        if not text:
            return []
        clean = re.sub(r"<[^>]+>", " ", str(text).lower())
        compounds = re.findall(r"\b[a-z]{2,}-[a-z]{2,}(?:-[a-z]{2,})*\b", clean)
        out = []
        for cw in compounds:
            parts = cw.split("-")
            if any(p in self.stop_words for p in parts):
                continue
            lem_parts = [self._get_base_form(p) for p in parts]
            out.append({"original": cw, "lemma": "-".join(lem_parts), "type": "compound"})
        return out

    def extract_lemmas_set(self, text: str) -> Set[str]:
        res = {x["lemma"] for x in self.preprocess_content_words(text)}
        res.update(x["lemma"] for x in self.extract_compound_words(text))
        return res

    @staticmethod
    def _are_similar_lemmas(l1: str, l2: str) -> bool:
        if l1 == l2:
            return True
        if l1.endswith("s") and l1[:-1] == l2:
            return True
        if l2.endswith("s") and l2[:-1] == l1:
            return True
        min_len = min(len(l1), len(l2))
        prefix_len = 0
        for i in range(min_len):
            if l1[i] == l2[i]:
                prefix_len += 1
            else:
                break
        return prefix_len >= 5 and abs(len(l1) - len(l2)) <= 3


class EnhancedKeywordAnalyzer:
    def __init__(self):
        self.title_analyzer = TitleKeywordsAnalyzer()
        self.weights = {"content": 1.0, "compound": 1.6}

    def extract_weighted_keywords(self, titles: List[str]) -> Dict[str, float]:
        counter: Counter = Counter()
        for title in titles:
            if not title:
                continue
            for w in self.title_analyzer.preprocess_content_words(title):
                counter[w["lemma"]] += self.weights["content"]
            for w in self.title_analyzer.extract_compound_words(title):
                counter[w["lemma"]] += self.weights["compound"]
        if not counter:
            return {}
        max_w = max(counter.values())
        return {k: v / max_w for k, v in counter.most_common(40)}


def _reconstruct_abstract(inv_idx: Optional[dict]) -> str:
    """Восстанавливает текст аннотации из abstract_inverted_index OpenAlex."""
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    words_pos: List[Tuple[int, str]] = []
    for word, positions in inv_idx.items():
        for pos in positions:
            words_pos.append((pos, word))
    if not words_pos:
        return ""
    words_pos.sort(key=lambda x: x[0])
    return " ".join(w for _, w in words_pos)[:1200]


def _calculate_relevance(
    work: dict,
    weighted_keywords: Dict[str, float],
    analyzer: TitleKeywordsAnalyzer,
) -> Tuple[float, List[str], Set[str]]:
    title = str(work.get("title") or "").strip()
    if not title:
        return 0.0, [], set()
    title_low = title.lower()
    abstract_low = _reconstruct_abstract(work.get("abstract_inverted_index")).lower()

    title_lemmas = analyzer.extract_lemmas_set(title)
    score = 0.0
    matched: List[str] = []

    for kw, weight in weighted_keywords.items():
        kw_low = kw.lower()
        if kw_low in title_low:
            score += weight * 3.0
            matched.append(kw)
        elif abstract_low and kw_low in abstract_low:
            score += weight * 1.0
            matched.append(f"{kw}*")
        else:
            for lem in title_lemmas:
                if analyzer._are_similar_lemmas(kw_low, lem):
                    score += weight * 2.0
                    matched.append(kw)
                    break

    return score, matched, title_lemmas


# ============================================================================
# ОТБОР ССЫЛОК ИЗ ЭКСПЕРИМЕНТАЛЬНОЙ ЧАСТИ И ДАЛЕЕ (БЕЗ INTRODUCTION)
# ============================================================================

def _expand_num_list(spec: str) -> List[int]:
    nums: List[int] = []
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


def extract_post_intro_reference_dois(
    blocks: List[Dict[str, Any]],
) -> Tuple[Dict[str, int], Set[str], List[int]]:
    """
    Находит ссылки [N], процитированные начиная со 2-го раздела H1 (экспериментальная часть и далее,
    исключая 1-й раздел Introduction).
    Возвращает:
      - target_doi_to_refnum: {clean_doi_lower: ref_num} для ссылок из пост-вводной части;
      - all_ref_dois: множество всех DOI в References статьи (для исключения из рекомендаций);
      - post_intro_ref_nums: отсортированный список номеров ссылок из пост-вводной части.
    """
    ref_blocks = [b for b in blocks if b.get("role") == "References"]
    ref_num_to_doi: Dict[int, str] = {}
    all_ref_dois: Set[str] = set()

    for idx, rb in enumerate(ref_blocks, start=1):
        d = (rb.get("cta_ref_info") or {}).get("doi") or ""
        if not d:
            d = cta_doi.find_explicit_doi(rb.get("raw_text", "")) or cta_doi.find_explicit_doi(rb.get("typst_text", "")) or ""
        d_clean = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", str(d).strip(), flags=re.IGNORECASE).strip().lower()
        if d_clean:
            ref_num_to_doi[idx] = d_clean
            all_ref_dois.add(d_clean)

    # Определяем индекс начала экспериментальной части (2-й H1 или явный заголовок Experimental/Materials/Methods)
    h1_indices = [i for i, b in enumerate(blocks) if b.get("role") == "H1 (Section)"]
    start_idx = 0
    if len(h1_indices) >= 2:
        exp_pat = re.compile(r"\b(experimental|materials?\s+and\s+methods?|methodology|methods?)\b", re.IGNORECASE)
        exp_h1 = next(
            (i for i in h1_indices[1:] if exp_pat.search(blocks[i].get("raw_text", ""))),
            None,
        )
        start_idx = exp_h1 if exp_h1 is not None else h1_indices[1]
    elif len(h1_indices) == 1:
        start_idx = h1_indices[0]

    post_intro_refs: Set[int] = set()
    for b in blocks[start_idx:]:
        if b.get("role") not in ("Body text", "H1 (Section)", "H2 (Subsection)", "H3 (Sub-subsection)"):
            continue
        texts = [b.get("raw_text", "")]
        for fn in b.get("footnotes", []):
            texts.append(fn.get("typst_text", "").replace(r"\[", "[").replace(r"\]", "]"))
        for txt in texts:
            for m in re.finditer(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]", str(txt or "")):
                for n in _expand_num_list(m.group(1)):
                    if 1 <= n <= len(ref_blocks):
                        post_intro_refs.add(n)

    # Запасной вариант: если в тексте после введения не нашлось квадратных скобок, берём все References
    if not post_intro_refs and ref_num_to_doi:
        post_intro_refs = set(ref_num_to_doi.keys())

    target_doi_to_refnum: Dict[str, int] = {}
    for n in sorted(post_intro_refs):
        d_clean = ref_num_to_doi.get(n)
        if d_clean and d_clean not in target_doi_to_refnum:
            target_doi_to_refnum[d_clean] = n

    return target_doi_to_refnum, all_ref_dois, sorted(post_intro_refs)


# ============================================================================
# ЗАПРОСЫ К OPENALEX API (С API KEY)
# ============================================================================

def _oa_get(url: str, params: dict, api_key: str) -> Optional[dict]:
    req_params = dict(params)
    req_params["mailto"] = MAILTO
    if api_key:
        req_params["api_key"] = api_key

    for attempt in range(3):
        try:
            resp = requests.get(url, params=req_params, headers=HEADERS, timeout=REQUEST_TIMEOUT)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 429:
                wait_s = int(resp.headers.get("Retry-After", 2)) + attempt
                time.sleep(min(wait_s, 10))
                continue
            logger.warning(f"OpenAlex HTTP {resp.status_code}: {resp.text[:200]}")
            return None
        except Exception as e:
            logger.warning(f"OpenAlex request error (attempt {attempt + 1}): {e}")
            time.sleep(1.0 * (attempt + 1))
    return None


def _fetch_seed_works_by_dois(
    dois: List[str],
    api_key: str,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, dict]:
    """Загружает метаданные исходных ссылок батчами по 50 DOI."""
    result: Dict[str, dict] = {}
    uncached: List[str] = []

    for d in dois:
        cached = _cache_get(f"work:{d}")
        if cached is not None:
            result[d] = cached
        else:
            uncached.append(d)

    if not uncached:
        return result

    batches = [uncached[i : i + BATCH_SIZE] for i in range(0, len(uncached), BATCH_SIZE)]
    for b_idx, batch in enumerate(batches, start=1):
        if progress_callback:
            progress_callback(0.1 + 0.25 * (b_idx / len(batches)), f"OpenAlex: анализ ссылок статьи ({b_idx}/{len(batches)})...")
        doi_filter = "|".join(f"https://doi.org/{d}" for d in batch)
        data = _oa_get(
            f"{OPENALEX_BASE_URL}/works",
            {
                "filter": f"doi:{doi_filter}",
                "per-page": 200,
                "select": "id,doi,title,publication_year,topics,primary_topic",
            },
            api_key,
        )
        if data and data.get("results"):
            for w in data["results"]:
                w_doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", str(w.get("doi") or ""), flags=re.IGNORECASE).strip().lower()
                if w_doi:
                    _cache_set(f"work:{w_doi}", w)
                    result[w_doi] = w
        time.sleep(0.12)

    return result


def _fetch_recent_works_by_topic(
    topic_id: str,
    start_date_iso: str,
    end_date_iso: str,
    api_key: str,
    max_works: int = 1000,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> List[dict]:
    """
    Загружает свежие статьи по теме за последние 2 года (без фильтра по цитированиям).
    """
    filter_str = (
        f"topics.id:{topic_id},"
        f"from_publication_date:{start_date_iso},"
        f"to_publication_date:{end_date_iso},"
        f"type:article|review"
    )
    ck = "topic_recent:" + hashlib.md5(f"{filter_str}:{max_works}".encode()).hexdigest()
    cached = _cache_get(ck)
    if cached is not None:
        return cached

    works: List[dict] = []
    cursor = "*"
    max_pages = max(1, (max_works + CURSOR_PAGE_SIZE - 1) // CURSOR_PAGE_SIZE)

    for page in range(1, max_pages + 1):
        if len(works) >= max_works or not cursor:
            break
        if progress_callback:
            progress_callback(
                0.35 + 0.45 * (page / max_pages),
                f"OpenAlex: загрузка свежих публикаций ({len(works)}/{max_works})...",
            )
        data = _oa_get(
            f"{OPENALEX_BASE_URL}/works",
            {
                "filter": filter_str,
                "per-page": CURSOR_PAGE_SIZE,
                "cursor": cursor,
                "sort": "publication_date:desc",
                "select": "id,doi,title,publication_year,publication_date,authorships,primary_location,biblio,referenced_works,abstract_inverted_index,cited_by_count",
            },
            api_key,
        )
        if not data or not data.get("results"):
            break
        works.extend(data["results"])
        cursor = (data.get("meta") or {}).get("next_cursor")
        time.sleep(0.12)

    works = works[:max_works]
    if works:
        _cache_set(ck, works, ttl_days=3)
    return works


# ============================================================================
# ФОРМАТИРОВАНИЕ РЕКОМЕНДОВАННОЙ СТАТЬИ
# ============================================================================

def _format_work_authors(work: dict, max_authors: int = 3) -> str:
    names: List[str] = []
    for auth in work.get("authorships", []) or []:
        disp = str((auth.get("author") or {}).get("display_name") or "").strip()
        if disp:
            names.append(disp)
    if not names:
        return ""
    if len(names) <= max_authors:
        return ", ".join(names)
    return ", ".join(names[:max_authors]) + " et al."


def _format_work_venue(work: dict) -> str:
    loc = work.get("primary_location") or {}
    src = loc.get("source") or {}
    journal_raw = str(src.get("display_name") or "").strip()
    journal_abbr = cta_doi._journal_abbrev.abbreviate_cta(journal_raw) if journal_raw else ""
    year = str(work.get("publication_year") or "").strip()
    biblio = work.get("biblio") or {}
    vol = str(biblio.get("volume") or "").strip()
    issue = str(biblio.get("issue") or "").strip()
    first_p = str(biblio.get("first_page") or "").strip()
    last_p = str(biblio.get("last_page") or "").strip()

    parts = []
    if journal_abbr:
        parts.append(journal_abbr)
    elif journal_raw:
        parts.append(journal_raw)
    if year:
        parts.append(year)
    vol_str = f"Vol. {vol}" if vol else ""
    if issue:
        vol_str = f"{vol_str}({issue})" if vol_str else f"No. {issue}"
    if vol_str:
        parts.append(vol_str)
    if first_p and last_p and first_p != last_p:
        parts.append(f"pp. {first_p}–{last_p}")
    elif first_p:
        parts.append(f"Art. {first_p}")
    return ", ".join(parts)


# ============================================================================
# ОСНОВНАЯ ФУНКЦИЯ ГЕНЕРАЦИИ 10 CTA RECOMMENDATIONS
# ============================================================================

def generate_cta_recommendations(
    blocks: List[Dict[str, Any]],
    article_doi: str = "",
    top_n: int = 10,
    max_candidates: int = 1000,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Формирует до top_n (10) семантически близких свежих публикаций (за последние 2 года)
    на основе ссылок из экспериментальной части и последующих разделов статьи (без Introduction).
    Возвращает (recommendations_list, summary_info).
    """
    api_key = get_openalex_api_key()
    if not api_key:
        raise RuntimeError(
            "Не найден OPENALEX_API_KEY в Streamlit Secrets (.streamlit/secrets.toml) или переменных окружения."
        )

    if progress_callback:
        progress_callback(0.05, "Отбор ссылок из экспериментальной части и далее...")

    target_doi_to_ref, all_ref_dois, post_intro_nums = extract_post_intro_reference_dois(blocks)
    if not target_doi_to_ref:
        return [], {
            "error": "В разделах после Introduction не найдено ссылок с DOI. Сначала проверьте References на вкладке 2.",
            "post_intro_refs_count": len(post_intro_nums),
        }

    # Исключаем все DOI из References статьи и собственный DOI статьи
    exclude_dois = set(all_ref_dois)
    own_doi_clean = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", str(article_doi or "").strip(), flags=re.IGNORECASE).strip().lower()
    if own_doi_clean:
        exclude_dois.add(own_doi_clean)

    # 1. Загружаем метаданные исходных ссылок
    seed_works = _fetch_seed_works_by_dois(list(target_doi_to_ref.keys()), api_key, progress_callback)
    if not seed_works:
        return [], {"error": "OpenAlex не вернул метаданные ни по одному DOI из экспериментальной части."}

    # 2. Анализируем темы, ключевые слова и карту связей для каждой ссылки [ref_num]
    analyzer = TitleKeywordsAnalyzer()
    kw_analyzer = EnhancedKeywordAnalyzer()
    topic_counter: Counter = Counter()
    topic_names: Dict[str, str] = {}
    seed_titles: List[str] = []

    # seed_profiles: {ref_num: {"oa_id": str, "lemmas": set[str], "topic_id": str}}
    seed_profiles: Dict[int, Dict[str, Any]] = {}
    oa_id_to_refnum: Dict[str, int] = {}

    for d_clean, w in seed_works.items():
        ref_num = target_doi_to_ref.get(d_clean)
        if ref_num is None:
            continue
        title = str(w.get("title") or "").strip()
        if title:
            seed_titles.append(title)

        pt = w.get("primary_topic") or (w.get("topics") or [{}])[0]
        t_id_raw = str((pt or {}).get("id") or "")
        t_id = t_id_raw.split("/")[-1] if t_id_raw else ""
        t_name = str((pt or {}).get("display_name") or "").strip()
        if t_id:
            topic_counter[t_id] += 1
            if t_name:
                topic_names[t_id] = t_name

        oa_id = str(w.get("id") or "").strip()
        if oa_id:
            oa_id_to_refnum[oa_id] = ref_num

        seed_profiles[ref_num] = {
            "oa_id": oa_id,
            "lemmas": analyzer.extract_lemmas_set(title),
            "topic_id": t_id,
        }

    if not topic_counter:
        return [], {"error": "Не удалось определить научную тему (OpenAlex Topic) по ссылкам статьи."}

    top_topics = [tid for tid, _ in topic_counter.most_common(2)]
    primary_topic_id = top_topics[0]
    primary_topic_name = topic_names.get(primary_topic_id, primary_topic_id)
    weighted_keywords = kw_analyzer.extract_weighted_keywords(seed_titles)

    # 3. Временное окно: 2 последних года (от 1 января прошлого года до сегодняшней даты)
    today = datetime.date.today()
    start_date_iso = f"{today.year - 1}-01-01"
    end_date_iso = today.isoformat()

    candidates: List[dict] = _fetch_recent_works_by_topic(
        primary_topic_id,
        start_date_iso,
        end_date_iso,
        api_key,
        max_works=max_candidates,
        progress_callback=progress_callback,
    )
    # Если по главной теме нашлось мало кандидатов и есть 2-я тема — добираем
    if len(candidates) < 150 and len(top_topics) > 1:
        extra = _fetch_recent_works_by_topic(
            top_topics[1],
            start_date_iso,
            end_date_iso,
            api_key,
            max_works=400,
        )
        candidates.extend(extra)

    if progress_callback:
        progress_callback(0.85, f"Семантическое ранжирование {len(candidates)} публикаций...")

    # 4. Ранжирование кандидатов и расчёт "Connected via References"
    seen_titles: Dict[str, Dict[str, Any]] = {}
    seen_dois: Set[str] = set()

    for w in candidates:
        title = str(w.get("title") or "").strip()
        doi_raw = str(w.get("doi") or "").strip()
        doi_clean = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi_raw, flags=re.IGNORECASE).strip().lower()
        if not title or not doi_clean or doi_clean in exclude_dois or doi_clean in seen_dois:
            continue

        rel_score, matched_kws, cand_lemmas = _calculate_relevance(w, weighted_keywords, analyzer)
        cand_refs_oa = set(w.get("referenced_works") or [])

        # Определяем связь с конкретными ссылками [N] из экспериментальной части
        ref_scores: Dict[int, float] = {}
        direct_cites = 0
        for r_num, prof in seed_profiles.items():
            r_score = 0.0
            if prof["oa_id"] and prof["oa_id"] in cand_refs_oa:
                r_score += 10.0
                direct_cites += 1
            if cand_lemmas and prof["lemmas"]:
                overlap = len(cand_lemmas & prof["lemmas"])
                if overlap > 0:
                    r_score += overlap * 2.0
            if r_score > 0:
                ref_scores[r_num] = r_score

        # Бонус за прямое цитирование наших экспериментальных ссылок
        total_score = rel_score + direct_cites * 4.0
        if total_score <= 0:
            continue

        # Топ-3 наиболее тесно связанных ссылки (отсортированы по возрастанию номера)
        if ref_scores:
            top_conn = sorted(ref_scores.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
            connected_refs = sorted(k for k, _ in top_conn)
        else:
            # Fallback: первые 2 ссылки из той же темы
            same_topic_refs = [rn for rn, p in seed_profiles.items() if p["topic_id"] == primary_topic_id]
            connected_refs = sorted(same_topic_refs)[:2]

        seen_dois.add(doi_clean)
        title_key = re.sub(r"\s+", " ", title.lower())
        item = {
            "title": re.sub(r"<[^>]+>", "", title).strip(),
            "authors": _format_work_authors(w),
            "venue": _format_work_venue(w),
            "year": w.get("publication_year") or "",
            "publication_date": str(w.get("publication_date") or ""),
            "doi": doi_clean,
            "connected_refs": connected_refs,
            "relevance_score": round(total_score, 2),
            "direct_cites": direct_cites,
            "matched_keywords": matched_kws[:6],
        }

        prev = seen_titles.get(title_key)
        if prev is None or item["relevance_score"] > prev["relevance_score"]:
            seen_titles[title_key] = item

    ranked = sorted(
        seen_titles.values(),
        key=lambda x: (-x["relevance_score"], x["publication_date"]),
        reverse=False,
    )
    # Сортируем: сначала по relevance_score (убыв.), затем по дате публикации (свежие первыми)
    ranked.sort(key=lambda x: (-x["relevance_score"], -int(x["year"] or 0), x["publication_date"]))
    top_results = ranked[:top_n]

    if progress_callback:
        progress_callback(1.0, f"Подобрано рекомендаций: {len(top_results)}.")

    summary = {
        "topic_id": primary_topic_id,
        "topic_name": primary_topic_name,
        "seed_refs_used": len(seed_profiles),
        "candidates_scanned": len(candidates),
        "date_from": start_date_iso,
        "date_to": end_date_iso,
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return top_results, summary
