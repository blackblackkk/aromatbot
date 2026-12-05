def gift_for(payload):
    code = payload.get("promo", "")
    if not isinstance(code, str):
        raise ValueError("Invalid promo")
    if not code.strip():
        return None
    if code.strip() != "2027":
        raise ValueError("Unknown promo")
    sample = payload.get("sample", "")
    if not isinstance(sample, str) or len(sample) > 180:
        raise ValueError("Invalid sample")
    return " ".join(sample.split()) or "Уточнить у покупателя"
