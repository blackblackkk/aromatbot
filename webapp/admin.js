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
    if (attempt < 15) {
      setTimeout(() => tryInit(attempt + 1), 400);
    }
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
          <button class="btn-gold" id="admProducts" style="margin-bottom:12px">Товары</button>
          <button class="btn-gold" id="admAdd" style="margin-bottom:12px">Добавить товар</button>
          <button class="btn-gold" id="admUsers">Пользователи</button>
          <div id="admContent" style="margin-top:20px"></div>
        </div>
      </div>`;
    document.getElementById("screens").appendChild(el);
    el.querySelector(".back").onclick = () => el.remove();
    el.querySelector("#admProducts").onclick = showProducts;
    el.querySelector("#admAdd").onclick = showAdd;
    el.querySelector("#admUsers").onclick = showUsers;
  }

  async function showProducts() {
    const box = document.getElementById("admContent");
    box.innerHTML = "Загрузка...";
    try {
      const list = await api("/api/admin/products");
      if (!list.length) { box.innerHTML = "Товаров нет"; return; }
      box.innerHTML = list.map(p => `
        <div style="border-bottom:1px solid #333;padding:10px 0">
          <b>#${p.id} ${p.name}</b> — ${p.price} ₽<br>
          <small>${p.description || ""}</small><br>
          <button onclick="window._admDel(${p.id})">Удалить</button>
        </div>`).join("");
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
      <input id="aPrice" placeholder="Цена" type="number" style="width:100%;margin:6px 0;padding:8px"><br>
      <textarea id="aDesc" placeholder="Описание" style="width:100%;margin:6px 0;padding:8px"></textarea><br>
      <button class="btn-gold" id="aSave">Сохранить</button>`;
    document.getElementById("aSave").onclick = async () => {
      const name = document.getElementById("aName").value.trim();
      const price = +document.getElementById("aPrice").value;
      const description = document.getElementById("aDesc").value.trim();
      if (!name || !price) return alert("Название и цена обязательны");
      await api("/api/admin/products", { method: "POST", body: JSON.stringify({ name, price, description }) });
      alert("Добавлено");
      showProducts();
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

  // start trying to detect admin after a short delay
  setTimeout(() => tryInit(0), 300);
})();
