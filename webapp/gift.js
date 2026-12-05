// Shared checkout behaviour for the storefront and Telegram Mini App.
window.attachGift = function (root, products, normalize, changed) {
  const code = root.querySelector('[name=promo]');
  const gift = root.querySelector('[name=sample]');
  const panel = root.querySelector('[data-gift]');
  const status = root.querySelector('[data-promo-status]');
  const results = root.querySelector('[data-suggestions]');
  const active = () => code.value.trim() === '2027';
  function refresh() {
    const ok = active();
    panel.hidden = !ok;
    panel.style.display = ok ? 'block' : 'none';
    code.setAttribute('aria-invalid', String(!!code.value.trim() && !ok));
    status.textContent = ok ? 'Промокод применён. Доставка и один пробник бесплатно.' :
      code.value.trim() ? 'Промокод не найден. Проверьте его или очистите поле.' : '';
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
  return {active, valid: () => !code.value.trim() || active(),
    sample: () => gift.value.trim() || 'Уточнить у покупателя'};
};
