"""Собирает данные мини-приложения из XLSX-каталога.

    python tools/build_catalog.py catalog/aroma-butik_catalog_full.xlsx

Без аргумента берёт самый большой .xlsx из папки catalog/.
Результат: webapp/data/catalog.json (список для сетки и поиска),
webapp/data/p/N.json (объёмы, фото, описания) и webapp/data/shop.json (настройки магазина).
Наценка и базовое округление берутся из shop.json. Итоговые цены округляются вверх до десятков.
"""
import gzip
import hashlib
import json
import math
import re
import shutil
import sys
import zlib
from fractions import Fraction
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))
from catalog_rules import allows_volume

OUT = ROOT / "webapp" / "data"
CHUNK = 250
IMG_PREFIX = "https://cdn.aroma-butik.ru/images/categories/goods_new/"
CHAR_COLUMNS = {"Тип": "type", "Назначение": "for", "Год создания": "year", "Производство": "country",
                "Семейства": "family", "Ноты аромата": "notes", "Парфюмер": "perfumer"}
LINE_RE = re.compile(r"^(?P<title>.+?)\s+—\s+(?P<price>[\d\s]+)\s*₽(?:\s*\(было\s+(?P<old>[\d\s]+)\s*₽\))?")


def to_int(value):
    digits = re.sub(r"\D", "", str(value or ""))
    return int(digits) if digits else None


def rows(ws):
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    for row in it:
        if row and any(v not in (None, "") for v in row):
            yield {header[i]: row[i] for i in range(min(len(header), len(row)))}


def main(path: Path) -> None:
    shop = json.loads((ROOT / "shop.json").read_text(encoding="utf-8"))
    pinned_order = json.loads((ROOT / "catalog" / "phase-1-variant-order.json").read_text())
    min3 = {}
    markup, step = shop.get("price_markup_percent", 0), max(int(shop.get("price_round", 1)), 1)

    def price(p):
        # считаем в дробях, а не во float: иначе 90 × 1,1 = 99,00000000000001 и округление вверх даёт 100
        if not p:
            return None
        value = Fraction(p) * (100 + Fraction(str(markup))) / 100
        return int(math.ceil(value / step) * step)

    wb = load_workbook(path, read_only=True, data_only=True)
    catalog_ws = wb["Каталог"] if "Каталог" in wb.sheetnames else wb.worksheets[0]
    variants = defaultdict(list)
    if "Цены по объёмам" in wb.sheetnames:
        for r in rows(wb["Цены по объёмам"]):
            if r.get("Ссылка") and r.get("Вариант") and to_int(r.get("Цена, ₽")):
                variants[r["Ссылка"]].append((str(r["Вариант"]).strip(), to_int(r["Цена, ₽"]), to_int(r.get("Старая цена, ₽"))))

    brands, brand_idx, items, details, used_ids, seen = [], {}, [], defaultdict(dict), set(), set()
    for r in rows(catalog_ws):
        url = str(r.get("Ссылка") or "").strip()
        name = str(r.get("Название") or "").strip()
        if not url or not name or url in seen:
            continue
        seen.add(url)
        vs = variants.get(url)
        if not vs:  # запасной вариант: разбираем ячейку «Объёмы и цены»
            vs = [(m["title"].strip(), to_int(m["price"]), to_int(m["old"]))
                  for m in (LINE_RE.match(x.strip()) for x in str(r.get("Объёмы и цены") or "").splitlines()) if m]
        vs = sorted({(t, p, o) for t, p, o in vs if p}, key=lambda v: v[1])
        if not vs:
            continue

        brand = str(r.get("Бренд") or "Без бренда").strip()
        if brand not in brand_idx:
            brand_idx[brand] = len(brands)
            brands.append(brand)
        short = name[len(brand):].strip() if name.lower().startswith(brand.lower() + " ") else name

        pid = zlib.crc32(url.encode()) % 10_000_000  # стабильный ID: корзины переживают обновление каталога
        while pid in used_ids:
            pid = (pid + 1) % 10_000_000
        used_ids.add(pid)

        photos = []
        for k in sorted(k for k in r if k.startswith("Фото")):
            u = str(r[k] or "").strip()
            if u:
                photos.append(u[len(IMG_PREFIX):] if u.startswith(IMG_PREFIX) else u)
        section = 1 if str(r.get("Раздел") or "").strip().lower().startswith("муж") else 0
        chunk = len(items) // CHUNK
        min_price = price(vs[0][1])
        items.append([pid, section, brand_idx[brand], short, min_price, photos[0] if photos else "", chunk])

        # Legacy checkout resolves positional indices. Pin the deployed ordering of
        # price ties until both order endpoints have switched to variant names.
        options = sorted(([t, price(p), price(o) if o and o > p else None] for t, p, o in vs),
                         key=lambda v: (v[1], v[0], v[2] is not None, v[2] or 0))
        order = pinned_order.get(str(pid))
        if order:
            if sorted(order) != list(range(len(options))):
                raise ValueError(f"Variant layout changed before safe checkout rollout: {pid}")
            options = [options[index] for index in order]
        allowed = [p for title, p, _ in options if allows_volume(title)]
        if len(allowed) != len(options):
            min3[str(pid)] = min(allowed) if allowed else None
        info = {"v": options, "ph": photos}
        chars = {key: str(r[col]).strip() for col, key in CHAR_COLUMNS.items() if r.get(col) not in (None, "")}
        if chars:
            info["c"] = chars
        desc = str(r.get("Описание") or "").strip()
        if desc:
            info["d"] = desc
        details[chunk][str(pid)] = info

    # Do not let a changed source, runtime or accidental variant reorder reach
    # index-only checkout while this short compatibility rollout is in place.
    snapshot = [{"brands": brands, "items": items}, {str(k): v for k, v in details.items()}]
    canonical = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(canonical).hexdigest() != "f8bfad9ed4785458408cdcdebdf368fcb3c377bcd92d1cb2a5819c28cd3cb0d5":
        raise ValueError("The live catalog layout changed. Complete the name-based checkout rollout first.")

    # Retail price updates run after the baseline layout check. Do not sort
    # these lists again: existing Mini App carts still refer to exact indices.
    with gzip.open(ROOT / "catalog" / "retail-price-updates.json.gz", "rt", encoding="utf-8") as file:
        price_updates = json.load(file)
    applied = 0
    changed_products = set()
    for row in items:
        key, chunk = str(row[0]), row[6]
        if key not in price_updates:
            continue
        options = details[chunk][key]["v"]
        targets = {title: (old, new) for title, old, new in price_updates[key]}
        if not targets or len(targets) != len(price_updates[key]):
            raise ValueError(f"Duplicate or empty retail price update: {key}")
        for title, (old, new) in targets.items():
            hits = [v for v in options if v[0] == title]
            if (len(hits) != 1 or not allows_volume(title) or type(old) is not int or
                type(new) is not int or hits[0][1] != old or not 0 < old < new):
                raise ValueError(f"Invalid or stale retail price update: {key} {title}")
            hits[0][1] = new
            if hits[0][2] is not None and hits[0][2] <= new:
                hits[0][2] = None  # no crossed-out price below the actual price
            applied += 1
        row[4] = min(v[1] for v in options)
        allowed = [v[1] for v in options if allows_volume(v[0])]
        if len(allowed) != len(options):
            min3[key] = min(allowed) if allowed else None
        changed_products.add(key)
    if changed_products != set(price_updates):
        raise ValueError("A retail price update refers to a product not in the live catalog.")
    print(f"Цены обновлены: {applied} вариантов, {len(changed_products)} карточек.")

    # Round final retail prices after manual markup floors, without changing
    # variant positions or the checked source snapshot.
    def round_retail(amount: int) -> int:
        return (amount + 9) // 10 * 10

    rounded = 0
    for row in items:
        key, chunk = str(row[0]), row[6]
        options = details[chunk][key]["v"]
        for option in options:
            final = round_retail(option[1])
            rounded += final != option[1]
            old = round_retail(option[2]) if option[2] is not None else None
            option[1:] = final, old if old is not None and old > final else None
        row[4] = min(v[1] for v in options)
        if key in min3:
            min3[key] = min((v[1] for v in options if allows_volume(v[0])), default=None)
    print(f"Округлены до десятков: {rounded} вариантов.")

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "p").mkdir(parents=True)
    dump = dict(ensure_ascii=False, separators=(",", ":"))
    (OUT / "catalog.json").write_text(json.dumps({"brands": brands, "items": items}, **dump), encoding="utf-8")
    (OUT / "min3.json").write_text(json.dumps(min3, **dump), encoding="utf-8")
    for chunk, data in details.items():
        (OUT / "p" / f"{chunk}.json").write_text(json.dumps(data, **dump), encoding="utf-8")
    public_shop = {k: v for k, v in shop.items() if k not in ("price_markup_percent", "price_round")}
    (OUT / "shop.json").write_text(json.dumps(public_shop, **dump), encoding="utf-8")

    size = sum(f.stat().st_size for f in OUT.rglob("*.json")) / 1024 / 1024
    women = sum(1 for i in items if i[1] == 0)
    print(f"Готово: {len(items)} ароматов (женских {women}, мужских {len(items) - women}), "
          f"брендов {len(brands)}, файлов {len(details) + 2}, {size:.1f} МБ → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        src = Path(sys.argv[1])
    else:
        # самый большой файл: полный каталог побеждает пробную выборку
        files = sorted((ROOT / "catalog").glob("*.xlsx"), key=lambda f: f.stat().st_size)
        if not files:
            sys.exit("Положите XLSX-файл каталога в папку catalog/ или передайте путь аргументом")
        src = files[-1]
    print(f"Читаю {src.name}…")
    main(src)
