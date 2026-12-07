"""Catalog volume and checkout identity rules shared by the build and bot."""
import re
import unicodedata

MIN_VOLUME_ML = 3
_VOLUME = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:ml|мл)\b", re.I)


def allows_volume(title):
    """Retain unspecified volumes, but exclude any explicitly sub-minimum volume."""
    text = unicodedata.normalize("NFKC", str(title))
    amounts = _VOLUME.findall(text)
    if re.fullmatch(r"\d+(?:[.,]\d+)?", text.strip()):
        amounts = [text.strip()]
    return all(float(match.replace(",", ".")) >= MIN_VOLUME_ML for match in amounts)


def select_variant(variants, row):
    """Match the named selection, never an old positional index."""
    if len(row) < 5 or not isinstance(row[4], str) or not allows_volume(row[4]):
        raise StaleCart()
    matches = [v for v in variants if v and v[0] == row[4] and v[1] == row[3]]
    if not matches:
        raise StaleCart()
    # Equal-label/equal-price rows merge only at checkout; display metadata can differ.
    return matches[0]


class StaleCart(ValueError):
    def __init__(self):
        super().__init__("Корзина устарела. Откройте магазин заново и проверьте товары перед оформлением.")
