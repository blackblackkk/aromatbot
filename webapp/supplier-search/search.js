// Supplier discovery is separate from sellable inventory.
const ROOT = new URL('./', import.meta.url);
export const placeholder = new URL('../assets/supplier-placeholder.jpg', ROOT).href;
const hidden = new Set([
  'marcantoinebarrois','marcantoinebarois','etatlibredorange','etatlibredeorange','eldo',
  'filipposorcinelli','philipsorcinelli','philippsorcinelli','philippsarchineli',
  'philippsarchinelli','filipposarchineli','fueguia1833','fueguia','fueegia','fueegia1833',
]);
const norm = value => String(value || '').normalize('NFKD').toLowerCase()
  .replace(/\p{M}/gu,'').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const tr = Object.fromEntries([...('абвгдежзийклмнопрстуфхцчшщъыьэюя')]
  .map((letter,i)=>[letter, 'a b v g d e zh z i y k l m n o p r s t u f h ts ch sh shch  y  e yu ya'.split(' ')[i]]));
const translit = s => s.replace(/[а-я]/g,c=>tr[c]??c);
let index;
function load() {
  if (!index) index = fetch(new URL('index.json', ROOT), {
    cache: 'no-cache', signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(12000) : undefined,
  }).then(response => {
    if (!response.ok) throw Error('Supplier search not available');
    return response.json();
  }).then(rows => {
    if (!Array.isArray(rows)) throw Error('Invalid supplier index');
    return rows.flatMap(row => {
      if (!Array.isArray(row)) return [];
      const [brand,name,concentration,options] = row;
      if (typeof brand!=='string' || typeof name!=='string' || typeof concentration!=='string'
          || !brand.trim() || !name.trim() || !Array.isArray(options)
          || hidden.has(norm(brand).replace(/ /g,''))) return [];
      const seen = new Set();
      const variants = options.filter(v => {
        if (!Array.isArray(v) || !Number.isFinite(v[0]) || v[0] < 3 || typeof v[1]!=='string') return false;
        const key = JSON.stringify(v.slice(0,2));
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      }).map(v => [v[0],v[1]]);
      return variants.length ? [{brand,name,concentration,variants,text:norm(brand+' '+name+' '+concentration)}] : [];
    });
  }).catch(error=>{index=undefined;throw error;});
  return index;
}
export async function search(query, limit=24) {
  const clean=norm(query);
  if (clean.replace(/ /g,'').length<2) return {rows:[],more:false};
  const tokens=clean.split(' ').slice(0,8).map(t=>[t,translit(t)]);
  const rows=[];
  for (const row of await load()) {
    if (!tokens.every(([t,l])=>row.text.includes(t)||(l&&row.text.includes(l)))) continue;
    if (rows.length === limit) return {rows,more:true};
    rows.push(row);
  }
  return {rows,more:false};
}
export function volumeLabel([ml, format]) {
  return ml.toLocaleString('ru-RU')+' мл'+(format?' · '+format:'');
}
