window.startAdmin = (S, details, esc) => {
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
    const r = await fetch(S.shop.admin_api + path, {
      ...opts,
      headers: { "Content-Type": "application/json", "X-Telegram": window.Telegram.WebApp.initData, ...(opts.headers || {}) }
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
          <button class="btn-gold" id="admProducts" style="margin-bottom:12px">Все товары</button>
          <button class="btn-gold" id="admAdd" style="margin-bottom:12px">Добавить товар</button>
          <button class="btn-gold" id="admUsers" style="margin-bottom:12px">Пользователи</button>
          <button class="btn-gold" id="admReport">Отчёт по пользователям</button>
          <div id="admContent" style="margin-top:20px"></div>
        </div>
      </div>`;
    document.getElementById("screens").appendChild(el);
    el.querySelector(".back").onclick = () => el.remove();
    el.querySelector("#admProducts").onclick = showProducts;
    el.querySelector("#admAdd").onclick = () => edit();
    el.querySelector("#admUsers").onclick = showUsers;
    el.querySelector("#admReport").onclick = showReport;
    showProducts();
  }

  let last = 0;
  async function activity() {
    if (!window.Telegram?.WebApp?.initData || Date.now()-last<30000) return;
    last=Date.now();
    try {
      if ((await api("/api/activity",{method:"POST"})).admin) initAdmin();
    } catch(e) { console.warn(e.message); }
  }
  activity();
  document.addEventListener("pointerdown",activity);
  document.addEventListener("keydown",activity);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden) activity()});
  const box=()=>document.getElementById("admContent");
  const stamp=u=>u.last_activity ? new Date(u.last_activity+"Z").toLocaleString("ru-RU",{timeZone:"Europe/Moscow"})+" МСК" : "—";
  function listing(rows,label,render){
    const root=box();
    root.innerHTML='<input type="search" placeholder="'+label+'"><p></p><div></div><button>Показать ещё</button>';
    const [input,count,list,more]=root.children;
    let limit=40;
    function draw(){
      const q=input.value.trim().toLowerCase();
      const found=rows.filter(r=>r.key.toLowerCase().includes(q));
      count.textContent="Найдено "+found.length+" из "+rows.length;
      list.replaceChildren(...found.slice(0,limit).map(render));
      more.hidden=limit>=found.length;
    }
    input.oninput=()=>{limit=40;draw()};
    more.onclick=()=>{limit+=40;draw()};
    draw();
  }
  async function showUsers(){
    const root=box();
    root.textContent="Загрузка…";
    try {
      const users=await api("/api/admin/users");
      if(root.textContent!=="Загрузка…") return;
      listing(users.map(u=>({key:[u.first_name,u.last_name,u.username&&"@"+u.username,u.user_id].filter(Boolean).join(" "),u})),"Имя, username или ID",({key,u})=>{
        const el=document.createElement("article");
        el.textContent=key+" · Последняя активность "+stamp(u);
        return el;
      });
    } catch(e){root.textContent=e.message}
  }
  const path="/api/admin/products";
  function showProducts(){
    listing(S.items.map(p=>({key:p.brand+" "+p.name+" #"+p.id,p})),"Бренд, название или ID",({key,p})=>{
      const el=document.createElement("article");
      el.innerHTML='<b>'+esc(key)+'</b><p>от '+p.price+' ₽</p><button>Редактировать</button> <button>Удалить</button>';
      el.querySelector("button").onclick=()=>edit(p);
      el.lastElementChild.onclick=async()=>{
        if(!confirm("Удалить из магазина "+key+"?")) return;
        try {await api(path+"/"+p.id,{method:"DELETE"}); location.reload()} catch(e){alert(e.message)}
      };
      return el;
    });
  }
  async function edit(p){
    try {
      const d=p ? await details(p) : {ph:[],v:[["",""]]};
      const root=box();
      root.innerHTML=`<form>
        <label>Бренд<input name="brand" value="${esc(p?.brand)}"></label>
        <label>Название<input required name="titleField" value="${esc(p?.name)}"></label>
        <select name="section"><option value="0">Для неё</option><option value="1">Для него</option></select>
        <label>Фото, по одному адресу на строку<textarea name="photos">${esc((d.ph.length?d.ph:[p?.img]).join("\n"))}</textarea></label>
        <label>Описание<textarea name="description">${esc(d.d)}</textarea></label>
        <p>Объём и цена в рублях</p><div></div>
        <button type="button">+ Объём</button><button class="btn-gold">Сохранить</button></form>`;
      const form=root.firstElementChild, fields=form.elements, rows=form.querySelector("div");
      fields.section.value=p?.section||0;
      function add(v=["",""]){
        const row=document.createElement("section");
        row.style.display="flex";
        row.innerHTML=`<input required placeholder="10 мл" value="${esc(v[0])}"><input required type="number" min="1" value="${esc(v[1])}"><button type="button" aria-label="Убрать объём">×</button>`;
        row.lastElementChild.onclick=()=>row.remove();
        row.original=v;
        rows.append(row);
      }
      d.v.forEach(add);
      rows.nextElementSibling.onclick=()=>add();
      form.onsubmit=async e=>{
        e.preventDefault();
        const v=Array.from(rows.children,r=>[r.children[0].value.trim(),+r.children[1].value,...r.original.slice(2)]);
        if(!v.length)return alert("Добавьте объём и цену");
        const body={brand:fields.brand.value.trim(),name:fields.titleField.value.trim(),section:+fields.section.value,
          ph:fields.photos.value.split("\n").map(x=>x.trim()).filter(Boolean),d:fields.description.value,c:d.c||{},v};
        form.lastElementChild.disabled=true;
        try {
          await api(path+(p?"/"+p.id:""),{method:p?"PATCH":"POST",body:JSON.stringify(body)});
          location.reload();
        } catch(err){alert(err.message);form.lastElementChild.disabled=false}
      };
      root.scrollIntoView();
    } catch(e){alert(e.message)}
  }
  async function showReport() {
    const box = document.getElementById("admContent");
    box.innerHTML = "Формирую отчёт...";
    try {
      const list = await api("/api/admin/users");
      const total = list.length;
      const withUsername = list.filter(u => u.username).length;
      const recent = list.filter(u => {
        if (!u.last_activity) return false;
        const d = new Date(u.last_activity+"Z");
        return (Date.now() - d.getTime()) < 24 * 60 * 60 * 1000;
      }).length;
      const lines = list.map(u => {
        const name = [u.first_name, u.last_name].filter(Boolean).join(" ") || "—";
        const uname = u.username ? "@" + u.username : "—";
        const act = stamp(u);
        return `${u.user_id}\t${name}\t${uname}\t${act}`;
      });
      const text = `Отчёт по пользователям\nВсего: ${total}\nС username: ${withUsername}\nАктивны за 24ч: ${recent}\n\nID\tИмя\tUsername\tПоследняя активност\n` + lines.join("\n");
      box.innerHTML = `
        <p><b>Всего:</b> ${total}</p>
        <p><b>С username:</b> ${withUsername}</p>
        <p><b>Активны за 24 часа:</b> ${recent}</p>
        <textarea id="reportText" readonly style="width:100%;height:220px;margin:10px 0;padding:8px;font-size:12px">${esc(text)}</textarea>
        <button class="btn-gold" id="copyReport">Скопировать отчёт</button>
      `;
      document.getElementById("copyReport").onclick = () => {
        const ta = document.getElementById("reportText");
        ta.select();
        document.execCommand("copy");
        alert("Отчёт скопирован");
      };
    } catch (e) { box.textContent = "Ошибка: " + e.message; }
  }

};
