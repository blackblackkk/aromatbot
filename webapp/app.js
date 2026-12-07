/* Ароматно и точка — Telegram Mini App */
(() => {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp;
  // При запуске кнопкой клавиатуры Telegram не передаёт initData, поэтому определяем по платформе
  const inTelegram = !!(tg && tg.platform && tg.platform !== "unknown");
  const initUnsafe = (tg && tg.initDataUnsafe) || {};
  const IMG_THUMB = "https://cdn.aroma-butik.ru/images/categories/goods_new/";
  const IMG_FULL = "https://cdn.aroma-butik.ru/images/categories/goods_full/";
  const PAGE = 24;
  const CART_KEY = "aromat_cart_v1";
  const FORM_KEY = "aromat_form_v1";
  const PENDING_KEY = "aromat_pending_v1";

  const $ = (sel, root = document) => root.querySelector(sel);
  const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (n) => (n == null ? "—" : Math.round(n).toLocaleString("ru-RU") + " ₽");
  const plural = (n, a, b, c) => { const m10 = n % 10, m100 = n % 100; return m10 === 1 && m100 !== 11 ? a : m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20) ? b : c; };
  const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
  const haptic = (kind = "light") => { try { kind === "success" || kind === "error" ? tg.HapticFeedback.notificationOccurred(kind) : tg.HapticFeedback.impactOccurred(kind); } catch (e) { /* вне Telegram */ } };

  // ---------- поиск: нормализация и транслит, как в боте ----------
  const TR = { а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "e", ж: "zh", з: "z", и: "i", й: "i", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "h", ц: "c", ч: "ch", ш: "sh", щ: "sch", ы: "y", э: "e", ю: "yu", я: "ya", ь: "", ъ: "" };
  const norm = (s) => String(s || "").toLowerCase().replace(/ё/g, "е").replace(/[^\p{L}\p{N}\s]/gu, " ").replace(/\s+/g, " ").trim();
  const translit = (s) => s.replace(/[а-яё]/g, (c) => TR[c] ?? c);

  // ---------- состояние ----------
  const S = {
    brands: [], items: [], byId: new Map(), shop: null, chunks: new Map(),
    section: 0, brand: null, sort: "pop", query: "",
    list: [], shown: 0,
    cart: load(CART_KEY, {}),   // "id:vi" -> {id, vi, qty, title, price}
    stack: [],
  };

  function load(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch (e) { return fallback; } }
  const hiddenBrands = new Set([
    "marcantoinebarrois", "marcantoinebarois",
    "etatlibredorange", "etatlibredeorange", "eldo",
    "filipposorcinelli", "philipsorcinelli", "philippsorcinelli", "philippsarchineli",
    "philippsarchinelli", "filipposarchineli",
    "fueguia1833", "fueguia", "fueegia", "fueegia1833",
  ]);
  const brandKey = label => String(label || "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g, "");
  const brandHidden = label => hiddenBrands.has(brandKey(label));

  function allowedVolume(title) {
    const label = String(title || "").normalize("NFKC").trim();
    const volumes = [...label.matchAll(/(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:ml|мл)(?![\p{L}\p{N}_])/giu)].map(m=>m[1]);
    return (/^\d+(?:[.,]\d+)?$/.test(label) ? [label] : volumes).every(v=>Number(v.replace(",", ".")) >= 3);
  }

  function save(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* приватный режим */ }
    try { if (tg && tg.CloudStorage && tg.isVersionAtLeast("6.9")) tg.CloudStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* старый клиент */ }
  }

  // ---------- загрузка ----------
  async function boot() {
    if (tg) {
      document.documentElement.classList.toggle("tg", inTelegram);
      tg.ready();
      tg.expand();
      try { tg.setHeaderColor("#000000"); tg.setBackgroundColor("#000000"); } catch (e) { /* старый клиент */ }
      try { if (tg.isVersionAtLeast("7.7")) tg.disableVerticalSwipes(); } catch (e) { /* старый клиент */ }
      tg.BackButton.onClick(back);
      S.restore = restoreCloudCart();
    }
    try {
      const [cat, shop, min3] = await Promise.all([
        getJSON("data/catalog.json"), getJSON("data/shop.json"), getJSON("data/min3.json").catch(()=>({}))
      ]);
      const edits = await getJSON(shop.admin_api + "/api/changes");
      const excluded = new Set(cat.items.filter(r => brandHidden(cat.brands[r[2]])).map(r => r[0]));
      cat.items = cat.items.filter(r => !excluded.has(r[0]) && !(r[0] in edits) && min3[r[0]] !== null);
      for (const r of cat.items) if (Number.isFinite(min3[r[0]]) && min3[r[0]] > 0) r[4] = min3[r[0]];
      for (const [id,p] of Object.entries(edits)) {
        if (!p || excluded.has(+id) || brandHidden(p.brand)) continue;
        const offered = p.v.filter(v => allowedVolume(v[0]));
        if (!offered.length) continue;
        let b = cat.brands.indexOf(p.brand);
        if (b < 0) b = cat.brands.push(p.brand)-1;
        cat.items.unshift([+id,p.section,b,p.name,Math.min(...offered.map(v=>v[1])),p.ph[0] || "",null]);
      }
      S.edits = edits;
      S.brands = cat.brands;
      S.shop = shop;
      S.items = cat.items.map((r, pos) => {
        const brand = cat.brands[r[2]];
        const item = { id: r[0], section: r[1], brand, name: r[3], price: r[4], img: r[5], chunk: r[6], pos };
        item.search = norm(brand + " " + r[3]);
        S.byId.set(item.id, item);
        return item;
      });
    } catch (e) {
      $("#splash").innerHTML = '<p style="color:#8e8476;padding:24px;text-align:center">Каталог не загрузился. Проверьте интернет и откройте магазин ещё раз.</p>';
      return;
    }
    await S.restore;
    await refreshCartPrices();
    window.startAdmin(S,details,esc);
    for (const name of ["pointerdown","keydown","scroll"]) {
      document.addEventListener(name,()=>visit(),{passive:true,capture:true});
    }
    document.addEventListener("visibilitychange",()=>visit(true));
    bindHome();
    applyFilters();
    updateCartUI();
    setTimeout(() => $("#splash").classList.add("gone"), 350);
    resumePendingCheckout();
    if (new URLSearchParams(location.search).get("cart")==="1" && !S.stack.length) openCart();
    const start = new URLSearchParams(location.search).get("p") || initUnsafe.start_param;
    if (start && S.byId.has(+String(start).replace(/\D/g, ""))) openProduct(+String(start).replace(/\D/g, ""));
  }

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  }

  async function details(item) {
    if (S.edits[item.id]) return S.edits[item.id];
    if (!S.chunks.has(item.chunk)) S.chunks.set(item.chunk, getJSON(`data/p/${item.chunk}.json`));
    const chunk = await S.chunks.get(item.chunk);
    return chunk[item.id];
  }

  // магазин открыт кнопкой под полем ввода после попытки оформить заказ — сразу ведём к подтверждению
  function resumePendingCheckout() {
    if (!inTelegram || initUnsafe.query_id) return;
    const go = () => {
      if (!cartCount()) return;
      save(PENDING_KEY, false);
      openCart();
      setTimeout(() => { openCheckout(); toast("Проверьте данные и подтвердите заказ"); }, 380);
    };
    if (load(PENDING_KEY, false)) { go(); return; }
    try {
      if (tg.isVersionAtLeast("6.9")) tg.CloudStorage.getItem(PENDING_KEY, (err, v) => { if (!err && v === "true") setTimeout(go, 300); });
    } catch (e) { /* старый клиент */ }
  }

  function restoreCloudCart() {
    return new Promise(resolve => {
      try {
        if (!tg.isVersionAtLeast("6.9") || Object.keys(S.cart).length) return resolve();
        let waiting=true;
        const timer=setTimeout(()=>{waiting=false;resolve()},2500);
        tg.CloudStorage.getItem(CART_KEY,(err,value)=>{
          if (!waiting) return;
          clearTimeout(timer);
          if (!err && value) {
            try { S.cart=JSON.parse(value)||{}; } catch {}
          }
          resolve();
        });
      } catch { resolve(); }
    });
  }

  // ---------- главная: фильтры, поиск, сетка ----------
  function bindHome() {
    const input = $("#search");
    let timer;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      $("#searchClear").hidden = !input.value;
      timer = setTimeout(() => { S.query = input.value; applyFilters(); }, 180);
    });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") input.blur(); });
    $("#searchClear").addEventListener("click", () => { input.value = ""; S.query = ""; $("#searchClear").hidden = true; applyFilters(); });

    document.querySelectorAll(".gender-tab").forEach((tab) => tab.addEventListener("click", () => {
      S.section = +tab.dataset.section;
      S.brand = null;
      document.querySelectorAll(".gender-tab").forEach((t) => t.setAttribute("aria-selected", t === tab));
      haptic("light");
      applyFilters();
    }));

    const sorts = [["pop", "По популярности"], ["asc", "Сначала дешевле"], ["desc", "Сначала дороже"]];
    $("#sortBtn").addEventListener("click", () => {
      const i = (sorts.findIndex((s) => s[0] === S.sort) + 1) % sorts.length;
      S.sort = sorts[i][0];
      $("#sortBtn").textContent = sorts[i][1];
      haptic("light");
      applyFilters();
    });
    $("#brandsBtn").addEventListener("click", openBrands);
    $("#brandFilterClear").addEventListener("click", () => { S.brand = null; applyFilters(); });
    $("#cartBtn").addEventListener("click", openCart);
    $("#managerBtn").addEventListener("click", contactManager);
    $("#managerBtn").hidden = !S.shop.manager;
    $("#cartPill").addEventListener("click", openCart);
    $("#grid").addEventListener("click", (e) => {
      const card = e.target.closest(".card");
      if (card) openProduct(+card.dataset.id);
    });
    new IntersectionObserver((entries) => {
      if (entries[0].isIntersecting) renderMore();
    }, { rootMargin: "600px" }).observe($("#sentinel"));
  }

  const supplierAsset = "https://blackblackkk.github.io/aromatbot/supplier-search/search.js?v=1";
  let supplierModule;
  function getSupplier() {
    return supplierModule ||= import(supplierAsset).catch(error=>{supplierModule=undefined;throw error;});
  }

  let supplierTicket=0, supplierLimit=24;
  async function renderSupplier() {
    const ticket=++supplierTicket, query=S.query, target=$("#supplier-results");
    target.hidden=true; target.replaceChildren();
    if (norm(query).replace(/ /g,"").length<2) return;
    try {
      const supplier=await getSupplier();
      if (ticket!==supplierTicket || query!==S.query) return;
      const {rows,more}=await supplier.search(query,supplierLimit);
      if (ticket!==supplierTicket || query!==S.query || !rows.length) return;
      target.appendChild(h('<h2 class="h2">Из каталога поставщика</h2>'));
      const deck=h('<div class="grid"></div>');
      for (const row of rows) {
        const card=h(`<button type="button" class="card">
          <div class="pedestal"><img alt="" loading="lazy" src="${supplier.placeholder}"></div>
          <div class="card-brand">${esc(row.brand)}</div>
          <div class="card-name">${esc(row.name)}${row.concentration?" · "+esc(row.concentration):""}</div>
          <div class="card-price">Цена и наличие уточняются</div></button>`);
        fadeIn(card.querySelector("img"));
        card.addEventListener("click",()=>showSupplier(row,supplier));
        deck.appendChild(card);
      }
      target.appendChild(deck);
      if (more) {
        const button=h('<button type="button" class="link-btn">Показать ещё из каталога поставщика</button>');
        button.addEventListener("click",()=>{supplierLimit+=24;renderSupplier();});
        target.appendChild(button);
      }
      target.hidden=false;
      $("#empty").hidden=true;
      if (!S.list.length) $("#resultNote").textContent="Найдены ароматы в каталоге поставщика";
    } catch { /* Optional discovery never blocks ordinary catalog search. */ }
  }

  function showSupplier(row,supplier) {
    const title=row.brand+" "+row.name;
    const el=push(screen(title,`<div class="gallery"><div class="gallery-item">
      <img alt="" src="${supplier.placeholder}"></div></div>
      <p class="p-brand">${esc(row.brand)}</p><h1 class="p-name">${esc(row.name)}</h1>
      <p>${esc(row.concentration)}</p><div class="p-more">
      <h2 class="h2">Варианты</h2><ul>${row.variants.map(v=>"<li>"+esc(supplier.volumeLabel(v))+"</li>").join("")}</ul>
      <p>Цена и наличие уточняются</p></div>`));
    fadeIn($("img",el));
  }

  function applyFilters() {
    const q = norm(S.query);
    let list;
    if (q) {
      // поиск идёт по обоим разделам: люди часто ищут конкретный аромат
      const tokens = q.split(" ").slice(0, 6).map((t) => [t, translit(t)]);
      list = S.items.filter((it) => tokens.every(([t, l]) => it.search.includes(t) || it.search.includes(l)));
    } else {
      list = S.items.filter((it) => it.section === S.section && (S.brand == null || it.brand === S.brand));
    }
    if (S.sort === "asc") list = list.slice().sort((a, b) => a.price - b.price);
    if (S.sort === "desc") list = list.slice().sort((a, b) => b.price - a.price);
    S.list = list;
    S.shown = 0;
    $("#grid").innerHTML = "";
    $("#empty").hidden = list.length > 0;
    $("#brandFilter").hidden = !S.brand || !!q;
    $("#brandFilterName").textContent = S.brand || "";
    $(".gender").style.opacity = q ? ".35" : "";
    $("#resultNote").textContent = q
      ? `Нашлось ${list.length} ${plural(list.length, "аромат", "аромата", "ароматов")}`
      : `${list.length.toLocaleString("ru-RU")} ${plural(list.length, "аромат", "аромата", "ароматов")}`;
    renderMore();
    supplierLimit=24; renderSupplier();
    window.scrollTo({ top: 0 });
  }

  function renderMore() {
    if (S.shown >= S.list.length) return;
    const frag = document.createDocumentFragment();
    for (const it of S.list.slice(S.shown, S.shown + PAGE)) {
      const multi = it.price != null;
      frag.appendChild(h(`
        <button class="card" data-id="${it.id}">
          <div class="pedestal">${it.img ? `<img alt="" loading="lazy" src="${thumb(it.img)}">` : ""}</div>
          <div class="card-brand">${esc(it.brand)}</div>
          <div class="card-name">${esc(it.name)}</div>
          <div class="card-price">${multi ? `<small>от</small> ${money(it.price)}` : ""}</div>
        </button>`));
    }
    frag.querySelectorAll("img").forEach(fadeIn);
    $("#grid").appendChild(frag);
    S.shown += PAGE;
  }

  const thumb = (f) => (f.startsWith("http") ? f : IMG_THUMB + f);
  const full = (f) => (f.startsWith("http") ? f : IMG_FULL + f);
  function fadeIn(img) {
    const done = () => img.classList.add("loaded");
    if (img.complete && img.naturalWidth) done(); else { img.addEventListener("load", done, { once: true }); img.addEventListener("error", () => img.remove(), { once: true }); }
  }

  // ---------- навигация по экранам ----------
  function push(el, onClose) {
    $("#screens").appendChild(el);
    S.stack.push({ el, onClose });
    requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add("in")));
    syncBack();
    el.querySelectorAll(".back").forEach((b) => b.addEventListener("click", back));
    return el;
  }
  function back() {
    const top = S.stack.pop();
    if (!top) return;
    top.el.classList.remove("in");
    setTimeout(() => top.el.remove(), 330);
    if (top.onClose) top.onClose();
    const next = S.stack[S.stack.length - 1];
    if (next) next.el.dispatchEvent(new Event("screen:show"));
    syncBack();
  }
  function popAll() { while (S.stack.length) back(); }
  function syncBack() {
    if (!tg) return;
    if (S.stack.length) tg.BackButton.show(); else tg.BackButton.hide();
  }
  const backBtn = `<button class="icon-btn back" aria-label="Назад"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></button>`;
  const screen = (title, body, bar = "") => h(`
    <section class="screen" role="dialog" aria-label="${esc(title)}">
      <div class="screen-body">
        <div class="screen-head">${backBtn}${title ? `<h1 class="screen-title">${esc(title)}</h1>` : ""}</div>
        ${body}
      </div>
      ${bar ? `<div class="bar">${bar}</div>` : ""}
    </section>`);

  // ---------- бренды ----------
  function openBrands() {
    const counts = new Map();
    for (const it of S.items) if (it.section === S.section) counts.set(it.brand, (counts.get(it.brand) || 0) + 1);
    const names = [...counts.keys()].sort((a, b) => a.localeCompare(b, "ru", { sensitivity: "base" }));
    const groups = new Map();
    for (const n of names) {
      const ch = n[0].toUpperCase();
      const key = /\d/.test(ch) ? "0–9" : /\p{L}/u.test(ch) ? ch : "#";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(n);
    }
    const body = `
      <div class="letters">${[...groups.keys()].map((l) => `<button data-jump="${esc(l)}">${esc(l)}</button>`).join("")}</div>
      ${[...groups.entries()].map(([l, list]) => `
        <div class="brand-group" id="g-${esc(l)}"><h3>${esc(l)}</h3>
          ${list.map((n) => `<button class="brand-row" data-brand="${esc(n)}"><span>${esc(n)}</span><span>${counts.get(n)}</span></button>`).join("")}
        </div>`).join("")}`;
    const el = push(screen(S.section ? "Бренды для него" : "Бренды для неё", body));
    el.addEventListener("click", (e) => {
      const jump = e.target.closest("[data-jump]");
      if (jump) { el.querySelector(`[id="g-${CSS.escape(jump.dataset.jump)}"]`).scrollIntoView({ behavior: "smooth" }); return; }
      const row = e.target.closest("[data-brand]");
      if (row) {
        S.brand = row.dataset.brand;
        S.query = ""; $("#search").value = ""; $("#searchClear").hidden = true;
        haptic("light");
        applyFilters();
        back();
      }
    });
  }

  // ---------- карточка товара ----------
  function mlOf(title) {
    const m = /(\d+(?:[.,]\d+)?)\s*мл/i.exec(title);
    return m ? parseFloat(m[1].replace(",", ".")) : null;
  }
  function gauge(title) {
    const ml = mlOf(title);
    const fill = ml ? Math.max(.12, Math.min(1, Math.sqrt(ml / 100))) : .5;
    const top = 28 - 18 * fill;
    return `<svg class="gauge" viewBox="0 0 22 30" aria-hidden="true">
      <rect class="liquid" x="4" y="${top.toFixed(1)}" width="14" height="${(28 - top).toFixed(1)}" rx="2"/>
      <path class="glass" d="M8 2h6v4h-6zM5 8.5c0-1.4 1.1-2.5 2.5-2.5h7c1.4 0 2.5 1.1 2.5 2.5V26a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z"/>
    </svg>`;
  }
  function splitTitle(title) {
    // «духи 2 мл пробник» → «Духи 2 мл» + «пробник»
    const t = cap(title.replace(/,\s*/g, " ").replace(/\s+/g, " ").trim());
    const m = /^(.*?\d+(?:[.,]\d+)?\s*мл)\s*(.*)$/i.exec(t);
    return m && m[2] ? [m[1], m[2]] : [t, ""];
  }

  async function openProduct(id) {
    const it = S.byId.get(id);
    if (!it) return;
    const el = push(screen("", `<div class="gallery"><div class="gallery-item"><img src="${thumb(it.img)}" alt=""></div></div>
      <div class="dots"></div><p class="p-brand">${esc(it.brand)}</p><h1 class="p-name">${esc(it.name)}</h1><div class="p-more"></div>`,
      `<button class="btn-gold" disabled>Загружаем…</button>`));
    let d;
    try { d = await details(it); } catch (e) { d = null; }
    if (!d) { $(".btn-gold", el).textContent = "Не удалось загрузить"; return; }

    const photos = d.ph.length ? d.ph : [it.img];
    const gal = $(".gallery", el);
    gal.innerHTML = photos.map((f) => `<div class="gallery-item"><img alt="${esc(it.name)}" src="${full(f)}" data-thumb="${thumb(f)}"></div>`).join("");
    gal.querySelectorAll("img").forEach((img) => img.addEventListener("error", () => { if (img.src !== img.dataset.thumb) img.src = img.dataset.thumb; }, { once: true }));
    const dots = $(".dots", el);
    dots.innerHTML = photos.length > 1 ? photos.map((_, i) => `<i class="${i ? "" : "on"}"></i>`).join("") : "";
    gal.addEventListener("scroll", () => {
      const i = Math.round(gal.scrollLeft / gal.clientWidth);
      dots.querySelectorAll("i").forEach((dot, k) => dot.classList.toggle("on", k === i));
    }, { passive: true });

    const c = d.c || {};
    const facts = [c.type, c.for, c.year, c.country].filter(Boolean);
    let chosen = d.v.findIndex(v => allowedVolume(v[0]));
    if (chosen < 0) {
      moreUnavailable(el);
      return;
    }
    let qty = 1;
    const more = $(".p-more", el);
    more.innerHTML = `
      ${facts.length ? `<div class="facts">${facts.map((f) => `<span class="fact">${esc(cap(f))}</span>`).join("")}</div>` : ""}
      <h2 class="h2">Объём</h2>
      <div class="volumes" role="radiogroup" aria-label="Объём">
        ${d.v.map(([title, price, old], i) => {
          if (!allowedVolume(title)) return "";
          const [main, sub] = splitTitle(title);
          return `<button class="vol" role="radio" aria-checked="${i === chosen}" data-vi="${i}">
            ${gauge(title)}
            <span class="vol-title">${esc(main)}${sub ? `<small>${esc(sub)}</small>` : ""}</span>
            <span class="vol-price">${old ? `<s>${money(old)}</s>` : ""}${money(price)}</span>
          </button>`;
        }).join("")}
      </div>
      <div class="qty-row"><span>Количество</span>
        <div class="stepper"><button data-q="-1" aria-label="Меньше">−</button><span class="q">1</span><button data-q="1" aria-label="Больше">+</button></div>
      </div>
      ${c.family || c.notes || c.perfumer ? `<h2 class="h2">Аромат</h2><dl class="dl">
        ${c.family ? `<dt>Семейство</dt><dd>${esc(cap(c.family))}</dd>` : ""}
        ${c.notes ? `<dt>Ноты</dt><dd>${esc(cap(c.notes))}</dd>` : ""}
        ${c.perfumer ? `<dt>Парфюмер</dt><dd>${esc(c.perfumer)}</dd>` : ""}</dl>` : ""}
      ${d.d ? `<h2 class="h2">Описание</h2><p class="desc clamped">${esc(d.d)}</p><button class="link-btn">Читать полностью</button>` : ""}`;

    const btn = $(".btn-gold", el);
    const refresh = () => {
      const [title, price] = d.v[chosen];
      const inCart = (S.cart[`${id}:${chosen}`] || {}).qty || 0;
      btn.disabled = false;
      btn.innerHTML = `<span>${inCart ? "Добавить ещё" : "В корзину"}</span><span>·</span><span>${money(price * qty)}</span>`;
      $(".q", el).textContent = qty;
      el.querySelectorAll(".vol").forEach((v) => v.setAttribute("aria-checked", +v.dataset.vi === chosen));
      btn.dataset.title = title;
    };
    more.addEventListener("click", (e) => {
      const vol = e.target.closest(".vol");
      if (vol) { chosen = +vol.dataset.vi; haptic("light"); refresh(); return; }
      const q = e.target.closest("[data-q]");
      if (q) { qty = Math.max(1, Math.min(20, qty + +q.dataset.q)); haptic("light"); refresh(); return; }
      if (e.target.closest(".link-btn")) { $(".desc", el).classList.remove("clamped"); e.target.remove(); }
    });
    btn.addEventListener("click", () => {
      const [title, price] = d.v[chosen];
      addToCart(it, chosen, title, price, qty);
      haptic("success");
      toast(`Добавлено: ${splitTitle(title)[0]}${qty > 1 ? " × " + qty : ""}`);
      qty = 1;
      refresh();
    });
    refresh();
  }

  function moreUnavailable(el) {
    $(".p-more", el).innerHTML = "<p>Нет доступных объёмов.</p>";
    $(".btn-gold", el).disabled = true;
  }

  // ---------- корзина ----------
  function addToCart(it, vi, title, price, qty) {
    const key = `${it.id}:${vi}`;
    const line = S.cart[key] || { id: it.id, vi, qty: 0, title, price };
    line.qty = Math.min(50, line.qty + qty);
    line.title = title; line.price = price;
    S.cart[key] = line;
    save(CART_KEY, S.cart);
    updateCartUI();
  }
  function cartLines() {
    return Object.entries(S.cart).map(([key, l]) => ({ key, ...l, item: S.byId.get(l.id) })).filter((l) => l.item && l.qty > 0);
  }
  function cartTotal() { return cartLines().reduce((s, l) => s + l.price * l.qty, 0); }
  function cartCount() { return cartLines().reduce((s, l) => s + l.qty, 0); }

  let lastVisit=0, lastKind="", purchased=false;
  function visit(force=false, ordered=false) {
    if (!S.shop || !tg?.initData) return;
    const kind=ordered ? "ordered" : cartCount() ? "cart" : "browse";
    if (kind==="cart") purchased=false;
    if (ordered) purchased=true;
    if (purchased && !ordered) return;
    if (!force && kind===lastKind && Date.now()-lastVisit<20000) return;
    lastVisit=Date.now();
    lastKind=kind;
    fetch(S.shop.admin_api+"/api/visit",{
      method:"POST", headers:{"X-Telegram":tg.initData}, body:kind, keepalive:true
    }).catch(()=>{lastVisit=0});
  }

  function updateCartUI() {
    visit();
    const n = cartCount();
    $("#cartBadge").hidden = !n;
    $("#cartBadge").textContent = n;
    $("#cartPill").hidden = !n || S.stack.length > 0;
    $("#cartPillCount").textContent = n;
    $("#cartPillSum").textContent = money(cartTotal());
  }

  // актуализируем цены корзины по свежему каталогу
  async function refreshCartPrices() {
    let changed = false;
    const updated = {};
    for (const [key, l] of Object.entries(S.cart)) {
      const item = S.byId.get(l.id);
      if (!item || !allowedVolume(l.title)) { changed = true; continue; }
      try {
        const d = await details(item);
        // Keep the exact choice when deleting older volumes shifts its position.
        const vi = d?.v?.findIndex(v => v[0] === l.title && v[1] === l.price) ?? -1;
        const matching = vi >= 0 ? vi : d?.v?.findIndex(v => v[0] === l.title) ?? -1;
        if (matching < 0) { changed = true; continue; }
        const price = d.v[matching][1], newKey = `${l.id}:${matching}`;
        const qty = Math.min(50, (updated[newKey]?.qty || 0) + l.qty);
        updated[newKey] = {...l, vi: matching, price, qty};
        if (newKey !== key || price !== l.price || qty !== l.qty) changed = true;
      } catch (e) { updated[key] = l; }
    }
    if (changed) { S.cart = updated; save(CART_KEY, S.cart); updateCartUI(); }
    return changed;
  }

  function deliveryCost(method, total) {
    const free = S.shop.free_delivery_from;
    return free && total >= free ? 0 : method.cost;
  }

  function openCart() {
    const el = push(screen("Корзина", `<div class="cart-body"></div>`, `<button class="btn-gold">Оформить заказ</button>`), updateCartUI);
    updateCartUI();
    const render = () => {
      const lines = cartLines();
      const body = $(".cart-body", el);
      const bar = $(".bar", el);
      if (!lines.length) {
        body.innerHTML = `<div class="empty-cart"><img src="assets/emblem.png" alt="">
          <h2 class="screen-title">Пока пусто</h2><p>Выберите аромат и объём — он появится здесь.</p></div>`;
        bar.innerHTML = `<button class="btn-gold go-catalog">Перейти в каталог</button>`;
        return;
      }
      const total = cartTotal();
      const free = S.shop.free_delivery_from;
      body.innerHTML = lines.map((l) => `
        <div class="line" data-key="${l.key}">
          <button class="pedestal" data-open="${l.id}" aria-label="${esc(l.item.name)}">${l.item.img ? `<img class="loaded" src="${thumb(l.item.img)}" alt="">` : ""}</button>
          <div>
            <div class="card-brand" style="margin:0">${esc(l.item.brand)}</div>
            <div class="line-name">${esc(l.item.name)}</div>
            <div class="line-vol">${esc(splitTitle(l.title).join(" "))} · ${money(l.price)}</div>
            <div class="line-foot">
              <div class="stepper small"><button data-d="-1" aria-label="Меньше">−</button><span>${l.qty}</span><button data-d="1" aria-label="Больше">+</button></div>
              <span class="line-sum">${money(l.price * l.qty)}</span>
            </div>
          </div>
        </div>`).join("") + (free ? `
        <div class="free">${total >= free ? "Доставка будет бесплатной" : `До бесплатной доставки ${money(free - total)}`}
          <div class="free-track"><div class="free-fill" style="width:${Math.min(100, total / free * 100)}%"></div></div></div>` : "") + `
        <div class="totals"><div class="grand"><span>Товары</span><span>${money(total)}</span></div></div>`;
      const min = S.shop.min_order || 0;
      bar.innerHTML = `<button class="btn-gold checkout" ${total < min ? "disabled" : ""}>${total < min ? `Минимальный заказ ${money(min)}` : `Оформить заказ · ${money(total)}`}</button>`;
    };
    el.addEventListener("click", (e) => {
      if (e.target.closest(".go-catalog")) { popAll(); return; }
      if (e.target.closest(".checkout")) { openCheckout(); return; }
      const open = e.target.closest("[data-open]");
      if (open) { openProduct(+open.dataset.open); return; }
      const d = e.target.closest("[data-d]");
      if (d) {
        const key = d.closest(".line").dataset.key;
        S.cart[key].qty += +d.dataset.d;
        if (S.cart[key].qty <= 0) delete S.cart[key];
        save(CART_KEY, S.cart);
        haptic("light");
        updateCartUI();
        render();
      }
    });
    render();
    refreshCartPrices().then((changed) => { if (changed) { render(); toast("Корзина обновлена. Проверьте объёмы и цены."); } });
    el.addEventListener("screen:show", render);
  }

  // ---------- оформление ----------
  function openCheckout() {
    const saved = load(FORM_KEY, {});
    const user = initUnsafe.user || {};
    const methods = S.shop.delivery;
    const st = { method: saved.method && methods.some((m) => m.code === saved.method) ? saved.method : methods[0].code };
    const el = push(screen("Оформление", `
      <label class="field" data-f="name"><span>Имя</span><input name="name" autocomplete="name" value="${esc(saved.name || user.first_name || "")}" maxlength="80"></label>
      <label class="field" data-f="phone"><span>Телефон</span><input name="phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="+7 900 000-00-00" value="${esc(saved.phone || "")}" maxlength="24"></label>
      <h2 class="h2">Доставка</h2>
      <div class="options" role="radiogroup" aria-label="Способ доставки"></div>
      <label class="field" data-f="address"><span class="addr-label">Адрес</span><textarea name="address" rows="2" maxlength="400">${esc(saved.address || "")}</textarea></label>
      <label class="field"><span>Комментарий</span><textarea name="comment" rows="2" maxlength="500" placeholder="Удобное время, пожелания"></textarea></label>
      <div data-promo><label class="field"><span>Промокод</span><input class="" name="promo" placeholder="Введите промокод" autocomplete="off" maxlength="32"></label><div data-promo-status role="status" style="font-size:14px;margin:6px 0"></div><div data-gift hidden><label class="field"><span>Пробник в подарок</span><input class="" name="sample" placeholder="Бренд или название аромата" maxlength="180" autocomplete="off"></label><div data-suggestions></div><small>Можно выбрать любой аромат. Если оставите поле пустым, менеджер уточнит ваш выбор.</small></div></div>
      <div class="totals"></div>`, `<button class="btn-gold submit"></button>`));

    let promoted = false;
    const render = () => {
      const total = cartTotal();
      const m = methods.find((x) => x.code === st.method);
      const dc = promoted ? 0 : deliveryCost(m, total);
      $(".options", el).innerHTML = methods.map((x) => {
        const c = promoted ? 0 : deliveryCost(x, total);
        return `<button class="option" role="radio" aria-checked="${x.code === st.method}" data-m="${x.code}">
          <span>${esc(x.title)}</span><small>${esc(x.note || "")}</small><b>${c ? money(c) : "Бесплатно"}</b></button>`;
      }).join("");
      const addr = $('[data-f="address"]', el);
      addr.hidden = !m.address;
      $(".addr-label", el).textContent = m.address ? m.hint || "Адрес" : "";
      $("textarea[name=address]", el).placeholder = m.hint || "";
      $(".totals", el).innerHTML = `
        <div><span>Товары</span><span>${money(total)}</span></div>
        <div><span>Доставка</span><span>${dc ? money(dc) : "Бесплатно"}</span></div>
        ${promoted ? "<div><span>Пробник в подарок</span><span>0 ₽</span></div>" : ""}
        <div class="grand"><span>Итого</span><span>${money(total + dc)}</span></div>
        ${!m.address && S.shop.pickup_address ? `<p style="color:var(--muted);font-size:13px;margin:4px 0 0">Самовывоз: ${esc(S.shop.pickup_address)}</p>` : ""}`;
      $(".submit", el).textContent = `Подтвердить заказ · ${money(total + dc)}`;
    };
    el.addEventListener("click", (e) => {
      const o = e.target.closest("[data-m]");
      if (o) { st.method = o.dataset.m; haptic("light"); render(); }
      if (e.target.closest(".submit")) submit();
    });
    el.addEventListener("input", (e) => { const f = e.target.closest(".field"); if (f) { f.classList.remove("error"); const er = $(".err", f); if (er) er.remove(); } });
    const gift = window.attachGift(el, S.items.map(p => ({label:(S.brands[p.brand]+" "+p.name).trim(),search:p.search})), norm,
      active => { promoted = active; render(); }, () => cartLines().map(l => l.title));

    function fail(name, text) {
      const f = $(`[data-f="${name}"]`, el);
      f.classList.add("error");
      if (!$(".err", f)) f.appendChild(h(`<p class="err">${esc(text)}</p>`));
      return false;
    }

    function submit() {
      const val = (n) => $(`[name="${n}"]`, el).value.trim();
      const m = methods.find((x) => x.code === st.method);
      let ok = true;
      if (!gift.valid()) { toast(gift.error()); $('[name=promo]',el).focus(); return; }
      const name = val("name");
      let digits = val("phone").replace(/\D/g, "");
      if (digits.length === 11 && digits[0] === "8") digits = "7" + digits.slice(1);
      if (digits.length === 10) digits = "7" + digits;
      if (name.length < 2) ok = fail("name", "Напишите имя, чтобы менеджер знал, как к вам обращаться");
      if (digits.length < 11 || digits.length > 15) ok = fail("phone", "Нужен номер полностью, например +7 900 123-45-67");
      if (m.address && val("address").length < 8) ok = fail("address", "Укажите адрес подробнее");
      if (!ok) { haptic("error"); el.querySelector(".error").scrollIntoView({ behavior: "smooth", block: "center" }); return; }

      save(FORM_KEY, { name, phone: "+" + digits, address: val("address"), method: m.code });
      const total = cartTotal();
      const payload = {
        t: "order",
        i: cartLines().map((l) => [l.id, l.vi, l.qty, l.price, l.title]),
        n: name, p: "+" + digits, d: m.code,
        a: m.address ? val("address") : "", c: val("comment"),
        s: total + (gift.active() ? 0 : deliveryCost(m, total)),
        ...(gift.active() ? {promo:"2027",sample:gift.sample()} : {}),
      };
      sendOrder(payload);
    }
  }

  async function sendOrder(payload) {
    const data = JSON.stringify(payload);
    const canSend = inTelegram && !initUnsafe.query_id;
    if (canSend) {
      if (payload.promo) {
        const btn = document.querySelector(".screen.in:last-child .submit");
        if (btn) btn.disabled = true;
        try {
          const r = await fetch(S.shop.admin_api + "/api/site/status", {cache:"no-store",signal:AbortSignal.timeout(10000)});
          if (!r.ok || !(await r.json()).promo2027) throw Error();
        } catch {
          if (btn) btn.disabled = false;
          tg.showAlert("Сейчас не удалось применить промокод. Корзина сохранена. Попробуйте позже или напишите менеджеру.");
          return;
        }
      }
      if (new TextEncoder().encode(data).length > 4000) { toast("Слишком большой заказ — разделите его на два"); return; }
      haptic("success");
      visit(true,true);
      S.cart = {}; save(CART_KEY, S.cart); save(PENDING_KEY, false);
      showDone();
      setTimeout(() => tg.sendData(data), 900); // Telegram закроет приложение и передаст заказ боту
      return;
    }
    if (inTelegram && tg.initData && S.shop.order_api) {
      // открыто кнопкой под сообщением или из меню: отправляем через посредника (Netlify)
      sendViaApi(payload);
      return;
    }
    if (inTelegram) {
      // посредник не настроен: просим открыть магазин кнопкой под полем ввода — заказ откроется готовым
      save(PENDING_KEY, true);
      tg.showPopup({
        title: "Последний шаг",
        message: "Нажмите «Продолжить», затем кнопку «🛍 Открыть магазин» под полем ввода в чате. Заказ откроется готовым — останется подтвердить.",
        buttons: [{ id: "go", type: "default", text: "Продолжить" }, { type: "cancel", text: "Отмена" }],
      }, (id) => { if (id === "go") tg.close(); else save(PENDING_KEY, false); });
      return;
    }
    // обычный браузер (проверка вне Telegram): заказ никуда не отправляется
    console.log("order payload", payload);
    S.cart = {}; save(CART_KEY, S.cart); updateCartUI();
    showDone();
  }

  async function sendViaApi(payload) {
    const btn = document.querySelector(".screen.in:last-child .submit");
    if (btn) { btn.disabled = true; btn.textContent = "Отправляем заказ…"; }
    try {
      const r = await fetch(payload.promo ? S.shop.admin_api + "/api/telegram/promo-order" : S.shop.order_api, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ initData: tg.initData, order: payload }),
      });
      const res = await r.json().catch(() => ({}));
      if (!r.ok || !res.ok) throw new Error(res.error || "Сервер не ответил");
      haptic("success");
      visit(true,true);
      S.cart = {}; save(CART_KEY, S.cart); save(PENDING_KEY, false); updateCartUI();
      showDone();
    } catch (e) {
      haptic("error");
      if (btn) { btn.disabled = false; btn.textContent = "Попробовать ещё раз"; }
      tg.showAlert(`Заказ не отправлен: ${e.message}. Проверьте интернет и попробуйте ещё раз.`);
    }
  }

  function managerLink() {
    const m = String(S.shop.manager || "").trim().replace(/^@/, "").replace(/^https?:\/\/t\.me\//, "");
    return m ? `https://t.me/${m}` : "";
  }
  function contactManager() {
    const url = managerLink();
    if (!url) return;
    haptic("light");
    if (inTelegram) tg.openTelegramLink(url); else window.open(url, "_blank", "noopener");
  }

  function showDone() {
    $("#toast").classList.remove("show");
    const el = push(screen("", `<div class="done"><img src="assets/emblem.png" alt=""><h2>Заказ оформлен</h2>
      <p>Менеджер свяжется с вами для уточнения деталей.</p></div>`,
      `<button class="btn-gold">Вернуться в каталог</button>${managerLink() ? `<button class="btn-line">Написать менеджеру</button>` : ""}`));
    $(".bar .btn-gold", el).addEventListener("click", popAll);
    const line = $(".bar .btn-line", el);
    if (line) line.addEventListener("click", contactManager);
  }

  let toastTimer;
  function toast(text) {
    const t = $("#toast");
    t.textContent = text;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 1900);
  }

  // при закрытии верхнего экрана обновляем плавающую корзину
  new MutationObserver(updateCartUIDeferred).observe(document.getElementById("screens"), { childList: true });
  function updateCartUIDeferred() { setTimeout(updateCartUI, 0); }

  boot();
})();
