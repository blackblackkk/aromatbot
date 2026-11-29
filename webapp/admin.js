/* Admin panel inside Mini App */
(() => {
  const ADMIN_IDS = [7701225112];
  const API = "https://anthony-encouraging-mild-spas.trycloudflare.com";
  const TOKEN = "aromat-admin-2026";

  function getUserId() {
    const tg = window.Telegram && window.Telegram.WebApp;
    if (!tg) return null;
    try {
      if (tg.initDataUnsafe && tg.initDataUnsafe.user) return tg.initDataUnsafe.user.id;
      if (tg.initData) {
        const params = new URLSearchParams(tg.initData);
        const user = params.get("user");
        if (user) return JSON.parse(user).id;
      }
    } catch (e) {}
    return null;
  }

  function tryInit(attempt = 0) {
    const userId = getUserId();
    if (userId && ADMIN_IDS.includes(Number(userId))) {
      initAdmin();
      return;
    }
    if (attempt < 15) setTimeout(() => tryInit(attempt + 1), 400);
  }

  function initAdmin() {
    const header = document.querySelector(".top-actions");
    if (!header || document.getElementById("adminBtn")) return;
    const btn = document.createElement("button");
    btn.className = "icon-btn";
    btn.id = "adminBtn";
    btn.setAttribute("aria-label", "Админка");
    btn.innerHTML = `<svg viewBox="0 0 24 24"><path d="M12 2a5 5 0 0 1 5 5v2h1a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2h1V7a5 5 0 0 1 5-5z"/></svg>`;
    header.prepend(btn);
    btn.addEventListener("click", openAdmin);
  }

  async function api(path, opts = {}) {
    const r = await fetch(API + path, {
      ...opts,
      headers: { "Content-Type": "application/json", "X-Admin-Token": TOKEN, ...(opts.headers || {}) }
    });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
  }

  function openAdmin() {
    const el = document.createElement("section");
    el.className = "screen in";
    el.innerHTML = `
      <div class="screen-body">
        <div class="screen-head">
          <button class="icon-btn back" aria-label="Назад"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></button>
          <h1 class="screen-title">Админка</h1>
        </div>
        <div style="padding:16px">
          <button class="btn-gold" id="admProducts" style="margin-bottom:12px">Мои товары</button>
          <button class="btn-gold" id="admAdd" style="margin-bottom:12px">Добавить товар</button>
          <button class="btn-gold" id="admCatalog" style="margin-bottom:12px">Каталог (база)</button>
          <button class="btn-gold" id="admUsers">Пользователи</button>
          <div id="admContent" style="margin-top:20px"></div>
        </div>
      </div>`;
    document.getElementById("screens").appendChild(el);
    el.querySelector(".back").onclick = () => el.remove();
    el.querySelector("#admProducts").onclick = showProducts;
    el.querySelector("#admAdd").onclick = showAdd;
    el.querySelector("#admCatalog").onclick = () => showCatalog("");
    el.querySelector("#admUsers").onclick = showUsers;
    // auto-load catalog on open
    showCatalog("");
  }

  async function showProducts() {
    const box = document.getElementById("admContent");
    box.innerHTML = "Загрузка...";
    try {
      const list = await api("/api/admin/products");
      if (!list.length) { box.innerHTML = "Товаров нет. Добавьте через «Добавить товар» или смотрите каталог."; return; }
      box.innerHTML = list.map(p => {
        const vars = (p.variants || []).map(v => `${v.ml || v.title || ""} — ${v.price} ₽`).join(", ");
        return `
          <div style="border-bottom:1px solid #333;padding:10px 0">
            ${p.photo_url ? `<img src="${p.photo_url}" style="width:60px;height:60px;object-fit:cover;border-radius:8px;float:right">` : ""}
            <b>#${p.id} ${p.name}</b><br>
            ${vars || (p.price + " ₽")}<br>
            <small>${p.description || ""}</small><br>
            <button onclick="window._admDel(${p.id})">Удалить</button>
          </div>`;
      }).join("");
      window._admDel = async (id) => {
        if (!confirm("Удалить?")) return;
        await api(`/api/admin/products/${id}`, { method: "DELETE" });
        showProducts();
      };
    } catch (e) { box.innerHTML = "Ошибка: " + e.message; }
  }

  function showAdd() {
    const box = document.getElementById("admContent");
    box.innerHTML = `
      <input id="aName" placeholder="Название" style="width:100%;margin:6px 0;padding:8px"><br>
      <input id="aPhoto" placeholder="Ссылка на фото (https://...)" style="width:100%;margin:6px 0;padding:8px"><br>
      <textarea id="aDesc" placeholder="Описание" style="width:100%;margin:6px 0;padding:8px"></textarea><br>
      <b>Объёмы и цены</b><br>
      <div id="variants">
        <div class="var-row" style="display:flex;gap:6px;margin:4px 0">
          <input class="v-ml" placeholder="2 мл" style="flex:1;padding:6px">
          <input class="v-price" placeholder="Цена" type="number" style="width:90px;padding:6px">
        </div>
      </div>
      <button type="button" id="addVar" style="margin:6px 0">+ ещё объём</button><br>
      <button class="btn-gold" id="aSave">Сохранить</button>`;
    document.getElementById("addVar").onclick = () => {
      const div = document.createElement("div");
      div.className = "var-row";
      div.style = "display:flex;gap:6px;margin:4px 0";
      div.innerHTML = `<input class="v-ml" placeholder="10 мл" style="flex:1;padding:6px"><input class="v-price" placeholder="Цена" type="number" style="width:90px;padding:6px">`;
      document.getElementById("variants").appendChild(div);
    };
    document.getElementById("aSave").onclick = async () => {
      const name = document.getElementById("aName").value.trim();
      const photo_url = document.getElementById("aPhoto").value.trim();
      const description = document.getElementById("aDesc").value.trim();
      const variants = [];
      document.querySelectorAll(".var-row").forEach(row => {
        const ml = row.querySelector(".v-ml").value.trim();
        const price = +row.querySelector(".v-price").value;
        if (ml && price) variants.push({ ml, price });
      });
      if (!name || !variants.length) return alert("Название и хотя бы один объём с ценой");
      await api("/api/admin/products", {
        method: "POST",
        body: JSON.stringify({ name, description, photo_url, variants, price: variants[0].price })
      });
      alert("Добавлено");
      showProducts();
    };
  }

  async function showCatalog(initialQuery = "") {
    const box = document.getElementById("admContent");
    box.innerHTML = `
      <input id="catSearch" placeholder="Поиск по бренду или названию" value="${initialQuery}" style="width:100%;margin:6px 0;padding:8px">
      <div id="catResults">Загрузка каталога...</div>`;
    const input = document.getElementById("catSearch");
    const load = async (q) => {
      const res = document.getElementById("catResults");
      res.innerHTML = "Загрузка...";
      try {
        const list = await api("/api/admin/catalog?q=" + encodeURIComponent(q || ""));
        res.innerHTML = `<p style="color:#aaa;margin:8px 0">Найдено: ${list.length}</p>` + (list.map(p => `
          <div style="border-bottom:1px solid #333;padding:8px 0">
            <b>${p.brand} ${p.name}</b><br>
            <small>id ${p.id} · от ${p.price || "—"} ₽</small>
          </div>`).join("") || "Ничего не найдено");
      } catch (e) { res.innerHTML = "Ошибка: " + e.message; }
    };
    await load(initialQuery);
    let timer;
    input.oninput = () => {
      clearTimeout(timer);
      timer = setTimeout(() => load(input.value.trim()), 300);
    };
  }

  async function showUsers() {
    const box = document.getElementById("admContent");
    box.innerHTML = "Загрузка...";
    try {
      const list = await api("/api/admin/users");
      box.innerHTML = list.map(u => `
        <div style="border-bottom:1px solid #333;padding:8px 0">
          ${u.first_name || ""} ${u.username ? "@"+u.username : ""}<br>
          <small>id ${u.user_id} · ${(u.last_activity||"").slice(0,16)}</small>
        </div>`).join("") || "Нет пользователей";
    } catch (e) { box.innerHTML = "Ошибка: " + e.message; }
  }

  setTimeout(() => tryInit(0), 300);
})();
