# src/utils/normalize.py
import re
import unicodedata
from difflib import SequenceMatcher
from typing import List, Tuple, Optional, Dict, Any

# mapping common Latin -> Cyrillic lookalikes
_LATIN_TO_CYR = str.maketrans({
    'A':'А','a':'а','B':'В','E':'Е','e':'е','K':'К','M':'М','H':'Н','O':'О','o':'о',
    'P':'Р','C':'С','c':'с','T':'Т','Y':'У','X':'Х','x':'х'
})

def normalize_text(s: Optional[str]) -> str:
    if not s:
        return ""
    s = str(s)
    s = unicodedata.normalize('NFKD', s)
    # replace punctuation with space, keep letters/digits/underscore as word chars
    s = re.sub(r'[^\w\s]', ' ', s, flags=re.U)
    s = re.sub(r'\s+', ' ', s).strip().lower()
    return s

def _tokens(s: str) -> List[str]:
    n = normalize_text(s)
    if not n:
        return []
    return [t for t in n.split() if t]

def _to_cyr_variant(s: str) -> str:
    try:
        return s.translate(_LATIN_TO_CYR)
    except Exception:
        return s

def find_best_product_match(query: str, products: List[Dict[str, Any]], cutoff: float = 0.55) -> Tuple[Optional[Dict[str, Any]], Optional[float]]:
    """
    Улучшенный поиск лучшего соответствия:
     - exact normalized match -> 1.0
     - if normalized product name tokens are subset of query tokens -> 0.95
     - token overlap ratio (intersection / product_tokens) used as primary signal
     - SequenceMatcher ratio on normalized strings as fallback
     - try Latin->Cyr variant of query (to catch 'X' vs 'Х' и т.п.)
    Возвращает (product, score) или (None, None) если ничего не нашлось выше cutoff.
    """
    qn = normalize_text(query)
    if not qn:
        return None, None
    q_tokens = set(_tokens(qn))

    best = None
    best_score = 0.0

    # precompute product normalizations
    for p in products or []:
        name = p.get('name') or ""
        base = p.get('base') or ""
        aliases = p.get('aliases') or []
        pname = normalize_text(name)
        p_tokens = _tokens(pname)
        if not p_tokens:
            continue

        # 1) exact normalized
        if pname == qn or normalize_text(base) == qn:
            return p, 1.0
        # exact by aliases
        for alias in aliases:
            if normalize_text(alias) == qn:
                return p, 1.0

        # 2) product name tokens all appear in query tokens -> very confident
        if set(p_tokens).issubset(q_tokens) and len(p_tokens) >= 1:
            return p, 0.95
        # alias tokens containment
        for alias in aliases:
            a_tokens = _tokens(alias)
            if a_tokens and set(a_tokens).issubset(q_tokens):
                return p, 0.9

        # 3) token overlap ratio (how many product tokens appear in query)
        intersection = len(set(p_tokens) & q_tokens)
        token_ratio = intersection / len(p_tokens)

        # 4) sequence matcher ratio between pname and qn
        seq_ratio = SequenceMatcher(None, pname, qn).ratio()

        # 5) variant: try latin->cyr on query and product name
        qn_cyr = _to_cyr_variant(qn)
        pname_cyr = _to_cyr_variant(pname)
        seq_ratio_cyr = SequenceMatcher(None, pname_cyr, qn_cyr).ratio()
        # token overlap with cyr variant
        q_tokens_cyr = set(_tokens(qn_cyr))
        token_ratio_cyr = len(set(p_tokens) & q_tokens_cyr) / len(p_tokens)

        # combine heuristics: prefer token_ratio / token_ratio_cyr first, then seq_ratio
        score = max(token_ratio, token_ratio_cyr, seq_ratio * 0.9, seq_ratio_cyr * 0.9)

        # small boost if any product token or alias token is substring in query normalized string
        if any(tok and tok in qn for tok in p_tokens):
            score = max(score, 0.6)
        else:
            for alias in aliases:
                for tok in _tokens(alias):
                    if tok and tok in qn:
                        score = max(score, 0.6)
                        break

        # update best
        if score > best_score:
            best_score = score
            best = p

    if best and best_score >= cutoff:
        return best, round(float(best_score), 3)

    # Try fuzzy on whole names list as last resort (difflib-like)
    try:
        names = [normalize_text(p.get('name') or '') for p in products or []]
        # compute SequenceMatcher ratio for each and pick max
        for idx, nm in enumerate(names):
            r = SequenceMatcher(None, qn, nm).ratio()
            if r > best_score:
                best_score = r
                best = products[idx]
        if best and best_score >= cutoff:
            return best, round(float(best_score), 3)
    except Exception:
        pass

    return None, None
