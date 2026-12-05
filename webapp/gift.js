// Shared checkout behaviour for the storefront and Telegram Mini App.
function fullBottle(title) {
  const s = String(title).toLowerCase().replace(/\s+/g, ' ').trim();
  if (/распив|разлив|отлив|атомайзер|пробн|мини|тестер|набор|комплект|сменн|рефил|дорожн|тревел|травел|ручка|колба|пробир|роллер|ролик|сэмпл|семпл|sample|tester|travel|refill|decant|mini|discovery|roller|vial|\+|[xх×]\s*[0-9]|[0-9]\s*[xх×]/.test(s)) return false;
  const volume = s.match(/([0-9]+(?:[.,][0-9]+)?)\s*(?:мл|ml)/);
  return /флакон|full[ -]?size/.test(s) ||
    (/парфюмерн(?:ая|ые) вод|парфюмированная вода|туалетная вода|туалерная вода|туалетные вода|ароматическая вода|душистая вода|духи|одеколон|eau de (?:parfum|toilette|cologne)|extrait|parfum|edp|edt|edc/.test(s) && !!volume && Number(volume[1].replace(',', '.')) >= 15);
}
window.attachGift = function (root, products, normalize, changed, variants) {
  const code = root.querySelector('[name=promo]');
  const gift = root.querySelector('[name=sample]');
  const panel = root.querySelector('[data-gift]');
  const status = root.querySelector('[data-promo-status]');
  const results = root.querySelector('[data-suggestions]');
  const eligible = () => variants().some(fullBottle);
  const active = () => code.value.trim() === '2027' && eligible();
  const error = () => code.value.trim() === '2027' ? 'Промокод 2027 действует при покупке полноразмерного флакона. Добавьте флакон или очистите поле промокода.' : 'Промокод не найден. Проверьте его или очистите поле.';
  function refresh() {
    const ok = active();
    panel.hidden = !ok;
    panel.style.display = ok ? 'block' : 'none';
    code.setAttribute('aria-invalid', String(!!code.value.trim() && !ok));
    status.textContent = ok ? 'Промокод применён к заказу с флаконом. Доставка и один пробник бесплатно.' :
      code.value.trim() ? error() : '';
    if (!ok) { gift.value = ''; results.replaceChildren(); }
    changed(ok);
  }
  code.addEventListener('input', refresh);
  gift.addEventListener('input', () => {
    results.replaceChildren();
    const terms = normalize(gift.value).split(/\s+/).filter(Boolean);
    if (terms.join('').length < 2) return;
    for (const p of products) {
      if (!terms.every(t => p.search.includes(t))) continue;
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = p.label;
      b.style.cssText = 'display:block;width:100%;padding:12px 4px;text-align:left;color:inherit;background:transparent;border:0;border-bottom:1px solid #9995;white-space:normal';
      b.onclick = () => { gift.value = p.label.slice(0,180); results.replaceChildren(); changed(active()); };
      results.append(b);
      if (results.childElementCount === 6) break;
    }
    changed(active());
  });
  refresh();
  return {active, error, valid: () => !code.value.trim() || active(),
    sample: () => gift.value.trim() || 'Уточнить у покупателя'};
};
