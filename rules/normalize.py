"""Comparison keys.

Extraction already gives a `normalized` value. These functions go one step further
and remove differences that are only formatting ("L.L.C." vs "LLC", "G12" vs "G-12",
"Rev C" vs "C"), so they do not raise false flags. Comparison stays exact after
that: no fuzzy matching, because "SAFFRON LANE GENERAL TRADING LLC" and
"SAFFRON LANE TRADING LLC" are different companies and must be flagged.
"""

import re
from typing import Optional, Tuple


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().upper())


def name_key(text: str) -> str:
    s = _clean(text)
    s = s.replace("&", " AND ")
    s = re.sub(r"\bL\.?\s*L\.?\s*C\b\.?", "LLC", s)        # L.L.C. / L L C -> LLC
    s = re.sub(r"[.,;:'\"()]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def unit_key(text: str) -> str:
    s = _clean(text)
    s = re.sub(r"^(RETAIL UNIT|UNIT|SHOP|STORE)\s*(NO\.?|NUMBER|#)?\s*", "", s)
    s = re.sub(r"^(NO\.?|#)\s*", "", s)
    return re.sub(r"[\s\-_/.]", "", s)


def revision_key(text: str) -> str:
    s = _clean(text)
    s = re.sub(r"^(REVISION|REV)\b\.?\s*(NO\.?)?\s*", "", s)
    return re.sub(r"[\s\-_.]", "", s)


def drawing_number_key(text: str) -> str:
    return re.sub(r"[\s\-_.]", "", _clean(text))


_KEYS = {
    "unit_number": unit_key,
    "tenant_name": name_key,
    "contractor_name": name_key,
    "drawing_number": drawing_number_key,
    "drawing_revision": revision_key,
}


def compare_key(field: str, normalized: Optional[str]) -> Optional[str]:
    """The value used for comparing, or None if the field is empty."""
    if normalized is None or not str(normalized).strip():
        return None
    fn = _KEYS.get(field, _clean)
    return fn(str(normalized)) or None


def revision_order(key: str) -> Optional[Tuple]:
    """A sortable form of a revision key, or None if it has no obvious order.

    Letters (A < B < ... < Z < AA) and plain numbers (01 < 02) are ordered.
    Prefixed forms (P1, C02) are ordered only against the same prefix.
    """
    if key.isalpha():
        return ("alpha", "", len(key), key)
    if key.isdigit():
        return ("num", "", int(key))
    m = re.fullmatch(r"([A-Z]+)(\d+)", key)
    if m:
        return ("prefixed", m.group(1), int(m.group(2)))
    return None


def comparable(a: Tuple, b: Tuple) -> bool:
    return a[0] == b[0] and a[1] == b[1]
