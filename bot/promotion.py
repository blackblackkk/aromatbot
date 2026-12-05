import re


class BottleRequired(ValueError):
    def __init__(self):
        super().__init__("Промокод 2027 действует при покупке полноразмерного флакона. Добавьте флакон или очистите поле промокода.")


def full_bottle(title):
    # Match the selected catalog format, never the combined volume of samples.
    s = " ".join(str(title).lower().split())
    if re.search(r"распив|разлив|отлив|атомайзер|пробн|мини|тестер|набор|комплект|сменн|рефил|дорожн|тревел|травел|ручка|колба|пробир|роллер|ролик|сэмпл|семпл|sample|tester|travel|refill|decant|mini|discovery|roller|vial|\+|[xх×]\s*[0-9]|[0-9]\s*[xх×]", s):
        return False
    # Small unlabeled formats need an explicit bottle designation.
    volume = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*(?:мл|ml)", s)
    return bool(re.search(r"флакон|full[ -]?size", s) or (
        re.search(r"парфюмерн(?:ая|ые) вод|парфюмированная вода|туалетная вода|туалерная вода|туалетные вода|ароматическая вода|душистая вода|духи|одеколон|eau de (?:parfum|toilette|cologne)|extrait|parfum|edp|edt|edc", s)
        and volume and float(volume[1].replace(",", ".")) >= 15
    ))


def gift_for(payload, variants):
    code = payload.get("promo", "")
    if not isinstance(code, str):
        raise ValueError("Invalid promo")
    if not code.strip():
        return None
    if code.strip() != "2027":
        raise ValueError("Unknown promo")
    if not any(full_bottle(title) for title in variants):
        raise BottleRequired()
    sample = payload.get("sample", "")
    if not isinstance(sample, str) or len(sample) > 180:
        raise ValueError("Invalid sample")
    return " ".join(sample.split()) or "Уточнить у покупателя"
