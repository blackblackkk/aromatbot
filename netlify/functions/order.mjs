// Приём заказа из мини-приложения, открытого любой кнопкой (под сообщением, меню, ссылкой).
// Проверяет подпись Telegram (initData), пересчитывает заказ по опубликованному каталогу
// и отправляет заявку в чат заявок, а покупателю — подтверждение.
//
// Переменные окружения Netlify: BOT_TOKEN (обязательно), ORDERS_CHAT_ID или ADMIN_IDS,
// WEBAPP_URL (адрес магазина на GitHub Pages).
import crypto from "node:crypto";

const WEBAPP_URL = (process.env.WEBAPP_URL || "https://blackblackkk.github.io/aromatbot/").replace(/\/?$/, "/");
const STATUS_NEW = "🆕 Новый";
const STATUSES = { accepted: "✅ Принят", shipped: "🚚 Отправлен", done: "🎉 Доставлен", cancelled: "✖️ Отменён" };
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { ...CORS, "Content-Type": "application/json" } });
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const money = (n) => n.toLocaleString("ru-RU").replace(/ /g, " ") + " ₽";

// https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
export function verifyInitData(initData, token) {
  const params = new URLSearchParams(initData);
  const hash = params.get("hash");
  if (!hash) return null;
  params.delete("hash");
  const check = [...params.entries()].map(([k, v]) => `${k}=${v}`).sort().join("\n");
  const secret = crypto.createHmac("sha256", "WebAppData").update(token).digest();
  const calc = crypto.createHmac("sha256", secret).update(check).digest("hex");
  if (calc.length !== hash.length || !crypto.timingSafeEqual(Buffer.from(calc), Buffer.from(hash))) return null;
  if (Date.now() / 1000 - Number(params.get("auth_date") || 0) > 86400) return null;
  try { return JSON.parse(params.get("user")); } catch { return null; }
}

const cache = new Map();
async function getJSON(path) {
  const hit = cache.get(path);
  if (hit && Date.now() - hit.t < 600_000) return hit.v;
  const r = await fetch(WEBAPP_URL + path, { headers: { "Cache-Control": "no-cache" } });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  const v = await r.json();
  cache.set(path, { t: Date.now(), v });
  return v;
}

export async function buildOrder(payload, user) {
  const [shop, cat] = await Promise.all([getJSON("data/shop.json"), getJSON("data/catalog.json")]);
  const byId = new Map(cat.items.map((r) => [r[0], r]));
  const response = await fetch(shop.admin_api + "/api/changes");
  if (!response.ok) throw new Error("Каталог недоступен");
  const edits = await response.json();
  const lines = [];
  const notes = [];
  for (const row of (payload.i || []).slice(0, 50)) {
    const pid = Number(row[0]);
    const qty = Math.max(1, Math.min(50, Number(row[2]) || 1));
    const selected = row[4];
    const label = typeof selected === "string" ? selected.normalize("NFKC").trim() : "";
    const volumes = label.matchAll(/(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:ml|мл)(?![\p{L}\p{N}_])/giu);
    const amounts = /^\d+(?:[.,]\d+)?$/.test(label) ? [label] : [...volumes].map(m => m[1]);
    if (!label || amounts.some(s => Number(s.replace(",", ".")) < 3)) throw new Error("stale-cart");
    const findVariant = variants => variants?.find(v => v?.[0] === selected && v[1] === row[3]);
    if (pid in edits) {
      const p = edits[pid], v = findVariant(p?.v);
      if (!v) throw new Error("stale-cart");
      lines.push({product:p.brand+" "+p.name,variant:v[0],price:v[1],qty});
      continue;
    }
    const r = byId.get(pid);
    const variants = r ? ((await getJSON(`data/p/${r[6]}.json`))[String(pid)] || {}).v || [] : [];
    const v = findVariant(variants);
    if (!v) throw new Error("stale-cart");
    lines.push({ product: `${cat.brands[r[2]]} ${r[3]}`, variant: v[0], price: v[1], qty });
  }
  if (!lines.length) throw new Error("empty");
  const method = shop.delivery.find((d) => d.code === payload.d) || shop.delivery[0];
  const itemsTotal = lines.reduce((s, l) => s + l.price * l.qty, 0);
  const free = shop.free_delivery_from || 0;
  const dcost = free && itemsTotal >= free ? 0 : method.cost;
  const total = itemsTotal + dcost;
  if (payload.s && Number(payload.s) !== total) notes.push(`Цены обновились — итоговая сумма ${money(total)}.`);
  const now = new Date(Date.now() + 3 * 3600_000); // Москва
  const p2 = (n) => String(n).padStart(2, "0");
  return {
    order: {
      no: `${p2(now.getUTCDate())}${p2(now.getUTCMonth() + 1)}-${1000 + crypto.randomInt(9000)}`,
      date: `${p2(now.getUTCDate())}.${p2(now.getUTCMonth() + 1)}.${now.getUTCFullYear()} ${p2(now.getUTCHours())}:${p2(now.getUTCMinutes())}`,
      user, lines, itemsTotal, dcost, total,
      name: String(payload.n || "").slice(0, 80),
      phone: String(payload.p || "").replace(/[^\d+]/g, "").slice(0, 16),
      delivery: method.title,
      address: method.address ? String(payload.a || "").slice(0, 400) : `Самовывоз: ${shop.pickup_address || ""}`,
      comment: String(payload.c || "").slice(0, 500),
    },
    notes: [...new Set(notes)],
    manager: String(shop.manager || "").trim().replace(/^@/, "").replace(/^https?:\/\/t\.me\//, ""),
  };
}

// тот же формат, что у бота: кнопки статусов обрабатывает бот
export function adminText(o) {
  const who = o.user.username ? `@${o.user.username}` : "написать покупателю";
  return [
    "🔔 <b>Новый заказ</b>", "",
    `<b>Заказ №${o.no}</b> от ${o.date}`, `Статус: ${STATUS_NEW}`, "",
    ...o.lines.map((l) => `• ${esc(l.product)}\n   ${esc(l.variant)} — ${money(l.price)} × ${l.qty}`), "",
    `Товары: ${money(o.itemsTotal)}`, `Доставка: ${o.dcost ? money(o.dcost) : "бесплатно"}`, `<b>Итого: ${money(o.total)}</b>`, "",
    `👤 ${esc(o.name)}`, `📱 ${esc(o.phone)}`, `🚚 ${esc(o.delivery)}`,
    ...(o.address ? [`📍 ${esc(o.address)}`] : []),
    ...(o.comment ? [`💬 ${esc(o.comment)}`] : []),
    "", `<a href="tg://user?id=${o.user.id}">${esc(who)}</a> · id ${o.user.id}`,
  ].join("\n");
}

async function tg(method, body) {
  const r = await fetch(`https://api.telegram.org/bot${process.env.BOT_TOKEN}/${method}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json();
  if (!data.ok) throw new Error(`${method}: ${data.description}`);
  return data.result;
}

export default async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (req.method !== "POST") return json(405, { ok: false });
  if (!process.env.BOT_TOKEN) return json(500, { ok: false, error: "BOT_TOKEN не задан" });
  let body;
  try { body = await req.json(); } catch { return json(400, { ok: false, error: "bad json" }); }
  const user = verifyInitData(String(body.initData || ""), process.env.BOT_TOKEN);
  if (!user) return json(401, { ok: false, error: "Не удалось подтвердить, что заказ отправлен из Telegram" });

  let built;
  try { built = await buildOrder(body.order || {}, user); } catch (e) {
    return json(400, { ok: false, error: e.message === "stale-cart" ? "Корзина устарела. Откройте магазин заново и проверьте товары перед оформлением." : e.message === "empty" ? "Товары из корзины закончились" : "Каталог недоступен" });
  }
  const { order, notes, manager } = built;
  const kb = (no) => ({ inline_keyboard: [
    [{ text: STATUSES.accepted, callback_data: `os:${user.id}:${no}:accepted` }, { text: STATUSES.shipped, callback_data: `os:${user.id}:${no}:shipped` }],
    [{ text: STATUSES.done, callback_data: `os:${user.id}:${no}:done` }, { text: STATUSES.cancelled, callback_data: `os:${user.id}:${no}:cancelled` }],
  ] });
  const targets = process.env.ORDERS_CHAT_ID ? [process.env.ORDERS_CHAT_ID]
    : String(process.env.ADMIN_IDS || "").split(",").map((s) => s.trim()).filter(Boolean);
  let delivered = 0;
  for (const chat of targets) {
    try { await tg("sendMessage", { chat_id: chat, text: adminText(order), parse_mode: "HTML", reply_markup: kb(order.no), disable_web_page_preview: true }); delivered++; }
    catch (e) { console.error("orders chat", chat, e.message); }
  }
  if (!delivered) return json(502, { ok: false, error: "Не удалось передать заказ менеджеру" });
  try {
    const shop = await getJSON("data/shop.json");
    const r = await fetch(shop.admin_api+"/api/visit", {
      method:"POST",headers:{"X-Telegram":body.initData},body:"ordered",signal:AbortSignal.timeout(3000)
    });
    if (!r.ok) console.warn("Reminder cancellation",r.status);
  } catch { console.warn("Reminder cancellation unavailable"); }
  try {
    await tg("sendMessage", { chat_id: user.id, parse_mode: "HTML",
      text: `✅ <b>Заказ №${order.no} оформлен</b>\n\nМенеджер свяжется с вами для уточнения деталей.${notes.length ? "\n\n" + notes.join("\n") : ""}`,
      ...(manager ? { reply_markup: { inline_keyboard: [[{ text: "💬 Написать менеджеру", url: `https://t.me/${manager}` }]] } } : {}) });
  } catch (e) { console.error("customer", e.message); }
  return json(200, { ok: true, no: order.no });
};

export const config = { path: "/api/order" };
