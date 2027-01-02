// State lives in IndexedDB on this device only. Photos are stored beside it, keyed by id.
const open = new Promise((res, rej) => {
  const r = indexedDB.open('doorstep', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('kv');
  r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
});
const run = async (mode, fn) => { const db = await open; return new Promise((res, rej) => { const tx = db.transaction('kv', mode), q = fn(tx.objectStore('kv')); tx.oncomplete = () => res(q?.result); tx.onerror = tx.onabort = () => rej(tx.error); }); };
export const kvGet = (k) => run('readonly', (s) => s.get(k));
export const kvSet = (k, v) => run('readwrite', (s) => s.put(v, k));
export const kvDel = (k) => run('readwrite', (s) => s.delete(k));
const kvClear = () => run('readwrite', (s) => s.clear());

const blank = () => ({
  v: 1, centre: null, mode: 'room', filters: { room: fresh(), rent: fresh(), buy: fresh() }, sort: 'best',
  weights: { price: 2, distance: 2, features: 1, space: 1 }, place: null, samples: true,
  mort: { deposit: 10, rate: 4.75, years: 30 }, homes: {}, saved: [], compare: [], track: {}, gkey: '',
});
export function fresh() { return { min: null, max: null, beds: null, radius: 3, types: [], features: [], reduced: false, by: '', term: null }; }

export let S = blank();
let onError = () => {};
export const onSaveError = (fn) => { onError = fn; };
export async function load() { const d = await kvGet('state').catch(() => null); if (d) S = { ...blank(), ...d }; }
export function save() { return kvSet('state', JSON.parse(JSON.stringify(S))).catch((e) => onError(e)); }

/** Shrink a picture to something sensible for a phone and store it. Returns its id. */
export async function addPhoto(file) {
  const c = await toCanvas(file, 1400), id = 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  await kvSet('photo:' + id, c.toDataURL('image/jpeg', 0.8));
  return id;
}
export async function toCanvas(file, max) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image(); img.src = url; await img.decode();
    const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement('canvas');
    c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    return c;
  } finally { URL.revokeObjectURL(url); }
}
export async function exportAll() {
  const photos = {};
  for (const h of Object.values(S.homes)) for (const p of h.photos || []) photos[p] = await kvGet('photo:' + p);
  return JSON.stringify({ app: 'doorstep', state: { ...S, gkey: '' }, photos });
}
export async function importAll(text) {
  const d = JSON.parse(text);
  if (d?.app !== 'doorstep' || typeof d.state?.homes !== 'object' || !Array.isArray(d.state.saved)) throw new Error('not a Doorstep backup');
  for (const [k, v] of Object.entries(d.photos || {})) if (typeof v === 'string' && v.startsWith('data:image/')) await kvSet('photo:' + k, v);
  S = { ...blank(), ...d.state, gkey: S.gkey }; await save();
}
export async function wipe() { await kvClear(); S = blank(); }
