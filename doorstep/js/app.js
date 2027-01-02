import { S, load, save, fresh, addPhoto, kvGet, kvDel, exportAll, importAll, wipe, onSaveError } from './store.js';
import * as V from './views.js';
import * as Live from './live.js';
import { drawMap } from './map.js';
import { readPoster } from './scan.js';
import { recordPrice } from './logic.js';
import { stepsFor, docsFor } from './data.js';
import { num, uid, isoDate, safeUrl, gbp } from './util.js';

const $ = (s, r = document) => r.querySelector(s), view = $('#view'), dlg = $('#sheet');
const ui = { map: false, scan: null, step: undefined, draft: null }, scrolls = {};
let route = 'explore', rid = '', last = ''; const trail = [location.hash];

/* ---------- drawing ---------- */
const NAV = [['explore', 'search', 'Search'], ['saved', 'heart', 'Saved'], ['scan', 'scan', 'Scan'], ['track', 'key', 'Tracker'], ['more', 'more', 'More']];
function render() {
  const [, r = 'explore', id = ''] = location.hash.split('/');
  let rid2 = ''; try { rid2 = decodeURIComponent(id); } catch { /* bad link */ }
  const key = r + '/' + rid2;
  if (key !== last) { scrolls[last] = scrollY; ui.step = undefined; }
  route = r || 'explore'; rid = rid2;
  const h = rid && V.getHome(rid), lost = '<div class="empty"><h2>That home isn’t here any more</h2><a class="btn pri" href="#/explore">Back to search</a></div>';
  if (route === 'track' && h && !S.track[h.id]) startTrack(h);
  const html = { explore: () => V.explore(ui), saved: V.saved, scan: () => V.scan(ui), more: V.more, compare: V.compare, home: () => (h ? V.home(h) : lost), track: () => (rid ? (h ? V.track(h, ui) : lost) : V.tracker()) }[route];
  const moved = key !== last, strips = moved ? [] : [...view.querySelectorAll('.scroll')].map((x) => x.scrollLeft), y = scrollY;
  view.innerHTML = (html || (() => V.explore(ui)))();
  const bar = V.barFor(route, ui); $('#bar').innerHTML = bar; view.classList.toggle('hasbar', !!bar);
  const tab = { home: 'explore', compare: 'saved' }[route] || route;
  $('#nav').innerHTML = NAV.map(([k, i, l]) => `<a href="#/${k}" class="${k}" ${k === tab ? 'aria-current="page"' : ''}>${V.icon(i)}<span>${l}</span></a>`).join('');
  if (moved) { scrollTo(0, ['explore', 'saved', 'track'].includes(route) && !rid ? scrolls[key] || 0 : 0); if (last) view.focus({ preventScroll: true }); last = key; }
  else { view.querySelectorAll('.scroll').forEach((x, i) => { x.scrollLeft = strips[i] || 0; }); scrollTo(0, y); }
  hydrate();
}
function hydrate() {
  view.querySelectorAll('img[data-photo]').forEach(async (im) => { const d = await kvGet('photo:' + im.dataset.photo).catch(() => ''); if (d) im.src = d; else im.remove(); });
  const map = $('#map'); if (map) drawMap(map, { centre: S.centre, pins: V.pinsFor(), key: S.gkey, onPick: (id) => { $('#peek').innerHTML = V.peekCard(id); hydratePeek(); } }).catch(() => { map.innerHTML = '<p class="mapmsg">The map couldn’t load. Check your connection.</p>'; });
  const am = $('#amen'); if (am) { const h = V.getHome(am.dataset.id); Live.amenities(h).then((a) => { am.innerHTML = V.amenityList(h, a); }).catch(() => { am.innerHTML = `<div class="note">Nearby places aren’t loading right now. <button class="btn small" data-act="redraw">Try again</button> <a class="btn small" href="https://www.google.com/maps/search/supermarket/@${h.lat},${h.lng},15z" target="_blank" rel="noopener">Look on Google Maps</a></div>`; }); }
  const so = $('#sold'); if (so) Live.soldPrices(so.dataset.pc).then((r) => { so.innerHTML = V.soldList(r); }).catch(() => { so.innerHTML = '<div class="note">Sold prices aren’t loading right now. <a href="https://landregistry.data.gov.uk/app/ppd/" target="_blank" rel="noopener">Search HM Land Registry</a></div>'; });
}
const hydratePeek = () => { $('#peek').querySelectorAll('img[data-photo]').forEach(async (im) => { im.src = (await kvGet('photo:' + im.dataset.photo)) || ''; }); $('#peek').scrollIntoView({ block: 'nearest', behavior: 'smooth' }); };
let tt; const toast = (m) => { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(tt); tt = setTimeout(() => t.classList.remove('on'), 3200); };
const openSheet = (html) => { dlg.innerHTML = html; if (!dlg.open) dlg.showModal(); dlg.scrollTop = 0; };
const closeSheet = () => { if (dlg.open) dlg.close(); };
const commit = () => { save(); render(); };
const go = (h) => { if (location.hash === h) render(); else location.hash = h; };

/* ---------- helpers ---------- */
const keep = (h) => { if (!S.homes[h.id]) S.homes[h.id] = h; return S.homes[h.id]; };
function startTrack(h) { keep(h); S.track[h.id] = { steps: {}, when: '', rating: 0, docs: {}, checks: {}, recv: {} }; if (!S.saved.includes(h.id)) S.saved.push(h.id); save(); }
async function busy(btn, fn) { const t = btn?.innerHTML; if (btn) { btn.disabled = true; btn.textContent = 'Just a moment…'; } try { return await fn(); } catch (e) { toast(/fetch|network|HTTP|timed|abort/i.test(e.message + e.name) ? 'Couldn’t connect. Check your signal and try again.' : e.message); } finally { if (btn?.isConnected) { btn.disabled = false; btn.innerHTML = t; } } }
async function here() { const p = await Live.locate(); const r = await Live.reverse(p.lat, p.lng); if (!r) throw new Error('Doorstep only covers the UK. Type a UK postcode to look around.'); return r; }
function setCentre(c) { $('#toast').classList.remove('on'); S.centre = c; closeSheet(); save(); go('#/explore'); render(); }
async function find(q) { const c = await Live.geocode(q); if (!c) throw new Error('We couldn’t find that place. Try a full UK postcode.'); return c; }
const blankHome = (over = {}) => ({ id: uid(), mode: S.mode, features: [], photos: [], sources: [], history: [], contact: {}, ...over });
const draftFromForm = () => { const f = $('form[data-form=home]'), d = new FormData(f), h = ui.draft; for (const k of ['address', 'postcode', 'notes', 'available', 'epc', 'price', 'beds', 'sqm']) if (d.has(k)) h[k] = d.get(k); h.features = d.getAll('features'); h.sources = [{ ...(h.sources?.[0] || {}), site: d.get('site'), url: d.get('url') }, ...(h.sources || []).slice(1)]; return h; };
const download = (name, type, text) => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 6e4); };
const T = () => S.track[rid], step = (k) => (T().steps[k] ||= {});
function forget(id) { const h = S.homes[id]; (h?.photos || []).forEach((p) => kvDel('photo:' + p)); delete S.homes[id]; delete S.track[id]; S.saved = S.saved.filter((x) => x !== id); S.compare = S.compare.filter((x) => x !== id); }

/* ---------- taps ---------- */
const act = {
  back: (b) => { if (trail.length > 1) history.back(); else go('#/' + b.dataset.to); },
  close: closeSheet, redraw: render,
  mode: (b) => { S.mode = b.dataset.v; commit(); },
  where: () => openSheet(V.placeSheet('centre')), place: () => openSheet(V.placeSheet('place')),
  locate: (b) => busy(b, async () => setCentre(await here())),
  placehere: (b) => busy(b, async () => { const p = await here(); S.place = { ...p, label: $('[name=label]', dlg).value.trim() || p.label }; closeSheet(); commit(); }),
  noplace: () => { S.place = null; closeSheet(); commit(); },
  filters: () => openSheet(V.filterSheet()),
  clearfilters: () => { S.filters[S.mode] = fresh(); closeSheet(); commit(); },
  feat: (b) => { const f = S.filters[S.mode], v = b.dataset.v; f.features = f.features.includes(v) ? f.features.filter((x) => x !== v) : [...f.features, v]; commit(); },
  reduced: () => { S.filters[S.mode].reduced = !S.filters[S.mode].reduced; commit(); },
  nosamples: () => { S.samples = false; commit(); toast('Samples hidden. Turn them back on in More.'); },
  togglemap: () => { ui.map = !ui.map; render(); scrollTo(0, ui.map ? Math.max(0, $('#map').getBoundingClientRect().top + scrollY - 70) : 0); },
  save: (b) => { const id = b.dataset.id, on = S.saved.includes(id); if (on) S.saved = S.saved.filter((x) => x !== id); else { keep(V.getHome(id)); S.saved.push(id); } commit(); toast(on ? 'Removed from saved' : 'Saved'); },
  compare: (b) => { const id = b.dataset.id; if (S.compare.includes(id)) S.compare = S.compare.filter((x) => x !== id); else { if (S.compare.length >= 4) return toast('You can compare up to four homes.'); keep(V.getHome(id)); S.compare.push(id); } commit(); },
  clearcompare: () => { S.compare = []; commit(); },
  add: () => { ui.draft = blankHome(); openSheet(V.editSheet(ui.draft)); },
  edit: (b) => { ui.draft = structuredClone(S.homes[b.dataset.id]); openSheet(V.editSheet(ui.draft)); },
  editmode: (b) => { const h = draftFromForm(); h.mode = b.dataset.v; openSheet(V.editSheet(h)); },
  contact: (b) => openSheet(V.contactSheet(S.homes[b.dataset.id])),
  logprice: (b) => openSheet(V.priceSheet(V.getHome(b.dataset.id))),
  delete: (b) => openSheet(V.confirmSheet('Delete this home?', 'This removes its photos, prices, notes and tracker from this phone.', 'deleteyes', 'Delete', b.dataset.id)),
  deleteyes: (b) => { forget(b.dataset.id); save(); closeSheet(); go('#/saved'); toast('Home deleted'); },
  untrack: (b) => openSheet(V.confirmSheet('Stop tracking?', 'This clears the steps, payments and notes for this home. It stays in Saved.', 'untrackyes', 'Stop tracking', b.dataset.id)),
  untrackyes: (b) => { const id = b.dataset.id; closeSheet(); history.replaceState(null, '', '#/track'); trail[trail.length - 1] = '#/track'; delete S.track[id]; commit(); },
  rescan: () => { if (ui.scan?.src) URL.revokeObjectURL(ui.scan.src); ui.scan = null; render(); scrollTo(0, 0); },
  scanmode: (b) => { readScanForm(); ui.scan.found.mode = b.dataset.v; render(); },
  scanhere: (b) => busy(b, async () => { const p = await here(); $('#scanform [name=postcode]').value = p.postcode; }),
  done: (b) => { const k = b.dataset.v, x = step(k); x.done = x.date || isoDate(); delete x.skip; ui.step = undefined; commit(); toast(k === 'movein' ? 'Congratulations on your new home!' : 'Step done'); },
  skip: (b) => { const x = step(b.dataset.v); x.skip = true; delete x.done; ui.step = undefined; commit(); },
  undo: (b) => { const x = step(b.dataset.v); delete x.done; delete x.skip; ui.step = b.dataset.v; commit(); },
  rate: (b) => { T().rating = Number(b.dataset.v); ui.step = 'viewed'; commit(); },
  ics: (b) => {
    const h = V.getHome(b.dataset.id), when = T().when; if (!when) return toast('Choose a date and time first.');
    const f = (d) => d.toISOString().replace(/[-:]|\.\d{3}/g, ''), t = (s) => String(s).replace(/([\\;,])/g, '\\$1').replace(/\r?\n/g, '\\n'), d = new Date(when);
    download('viewing.ics', 'text/calendar', ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Doorstep//EN', 'BEGIN:VEVENT', `UID:${h.id}@doorstep`, `DTSTAMP:${f(new Date())}`, `DTSTART:${f(d)}`, `DTEND:${f(new Date(+d + 18e5))}`, `SUMMARY:${t('Viewing: ' + V.title(h))}`, `LOCATION:${t([h.address, h.postcode].filter(Boolean).join(', '))}`, `DESCRIPTION:${t([h.contact?.name, h.contact?.phone].filter(Boolean).join(' '))}`, 'BEGIN:VALARM', 'TRIGGER:-PT1H', 'ACTION:DISPLAY', 'DESCRIPTION:Viewing in 1 hour', 'END:VALARM', 'END:VEVENT', 'END:VCALENDAR'].join('\r\n'));
  },
  export: (b) => busy(b, async () => download(`doorstep-backup-${isoDate()}.json`, 'application/json', await exportAll())),
  wipe: () => openSheet(V.confirmSheet('Delete everything?', 'Every home, photo, price and tracker on this device will go. Back up first if you might want them.', 'wipeyes', 'Delete everything')),
  wipeyes: async () => { await wipe(); closeSheet(); go('#/explore'); },
};
document.addEventListener('click', (e) => {
  if (e.target === dlg) return closeSheet();
  const b = e.target.closest('[data-act]'); if (!b || !act[b.dataset.act]) return;
  if (b.type === 'submit' && b.form) e.preventDefault(); // segmented buttons inside forms
  act[b.dataset.act](b);
});

/* ---------- forms ---------- */
const readScanForm = () => { const d = new FormData($('#scanform')), f = ui.scan.found; f.postcode = d.get('postcode').trim(); f.price = num(d.get('price')); f.beds = num(d.get('beds')); f.phone = d.get('phone').trim(); return f; };
const forms = {
  place: (d, b) => busy(b, async () => setCentre(await find(d.get('q')))),
  anchor: (d, b) => busy(b, async () => { const p = await find(d.get('q')); S.place = { ...p, label: d.get('label').trim() || p.label }; closeSheet(); commit(); }),
  filters: (d) => {
    const n = (k) => num(d.get(k)); let min = n('min'), max = n('max'); if (min && max && min > max) [min, max] = [max, min];
    S.filters[S.mode] = { min, max, beds: n('beds'), radius: n('radius'), term: n('term'), by: d.get('by') || '', types: d.getAll('types'), features: d.getAll('features'), reduced: d.has('reduced') };
    for (const k of ['price', 'distance', 'features', 'space']) S.weights[k] = n('w_' + k);
    closeSheet(); commit();
  },
  home: (d, b) => busy(b, async () => {
    const old = ui.draft, price = num(d.get('price')); if (!(price > 0)) throw new Error('Enter the price as a number.');
    const url = safeUrl(d.get('url')), site = d.get('site').trim() || Live.siteFromUrl(url) || 'Added by you';
    let h = { ...old, mode: old.mode, address: d.get('address').trim(), type: d.get('type'), epc: d.get('epc'), notes: d.get('notes').trim(), available: d.get('available') || '', features: d.getAll('features'), sqm: num(d.get('sqm')), beds: old.mode === 'room' ? 1 : num(d.get('beds')), serviceCharge: num(d.get('serviceCharge')) };
    const pc = d.get('postcode').trim(); let missed = false;
    if (pc !== (old.postcode || '') || (pc && h.lat == null)) {
      h.postcode = pc; h.lat = h.lng = null;
      if (pc) { const g = await Live.geocode(pc).catch(() => null); if (g) { h.lat = g.lat; h.lng = g.lng; h.postcode = g.postcode || pc; } else missed = true; }
    }
    // The first source is edited here; the others are kept and updated from the price sheet.
    h.sources = (S.homes[h.id]?.sources || []).filter((x, i) => i > 0 && x.site !== site);
    h.sources.unshift({ ...(S.homes[h.id]?.sources?.[0] || {}), site, url, price }); h = recordPrice(h, site, price, isoDate(), url);
    for (const f of d.getAll('photos')) if (f.size) h.photos = [...h.photos, await addPhoto(f).catch(() => { throw new Error('One of those photos couldn’t be opened.'); })];
    const isNew = !S.homes[h.id]; S.homes[h.id] = h; if (isNew) S.saved.push(h.id); S.mode = h.mode;
    await save(); closeSheet(); if (isNew) go('#/home/' + encodeURIComponent(h.id)); else render();
    toast(missed ? 'Saved, but we couldn’t find that postcode.' : isNew ? 'Home added and saved' : 'Changes saved');
  }),
  contact: (d, b, f) => { S.homes[f.dataset.id].contact = Object.fromEntries(d); closeSheet(); commit(); },
  price: (d, b, f) => { const p = num(d.get('price')); if (!(p > 0)) return toast('Enter the price as a number.'); const h = keep(V.getHome(f.dataset.id)), was = h.price; S.homes[h.id] = recordPrice(h, d.get('site').trim(), p, isoDate(), safeUrl(d.get('url'))); const now = S.homes[h.id].price; closeSheet(); commit(); toast(now < was ? `Price drop: ${gbp(was - now)} less` : 'Price saved'); },
  gkey: (d) => { const k = d.get('key').trim(), change = S.gkey && S.gkey !== k; S.gkey = k; save().then(() => change && location.reload()); toast(k ? 'Key saved' : 'Using the standard map'); },
  scan: (d, b) => busy(b, async () => {
    const f = readScanForm(), mode = f.mode || S.mode, search = b?.value !== 'add';
    if (!search) { ui.draft = blankHome({ mode, price: f.price, beds: f.beds, postcode: f.postcode, contact: f.phone ? { phone: f.phone, role: mode === 'buy' ? 'Estate agent' : 'Letting agent' } : {}, sources: [{ site: 'Poster', url: safeUrl(f.qr) }] }); ui.draft.photos = [await addPhoto(ui.scan.file)]; return openSheet(V.editSheet(ui.draft)); }
    if (!f.postcode) throw new Error('Add a postcode or area, or tap I’m standing by it.');
    const c = await find(f.postcode), steps = fresh(); if (f.price) steps.max = Math.ceil(f.price * 1.2 / (mode === 'buy' ? 10000 : 50)) * (mode === 'buy' ? 10000 : 50);
    if (f.beds && mode !== 'room') steps.beds = f.beds;
    S.mode = mode; S.filters[mode] = steps; setCentre(c); toast(steps.max ? `Showing homes up to ${gbp(steps.max)} near ${c.label}` : `Showing homes near ${c.label}`);
  }),
};
document.addEventListener('submit', (e) => { const f = e.target.closest('[data-form]'); if (!f) return; e.preventDefault(); const b = e.submitter; if (b?.disabled) return; forms[f.dataset.form](new FormData(f), b, f); });

/* ---------- inputs that save as you go ---------- */
const changed = {
  sort: (t) => { S.sort = t.value; commit(); },
  samples: (t) => { S.samples = t.checked; commit(); },
  picked: (t) => { t.nextElementSibling.textContent = `${t.files.length} photo${t.files.length === 1 ? '' : 's'} chosen`; },
  photos: async (t) => { const h = S.homes[t.dataset.id]; try { for (const f of t.files) h.photos.push(await addPhoto(f)); toast('Photos added'); } catch { toast('One of those photos couldn’t be opened.'); } save(); },
  import: async (t) => { try { await importAll(await t.files[0].text()); toast('Backup restored'); } catch { toast('That file isn’t a Doorstep backup.'); } render(); },
  scan: async (t) => {
    const file = t.files[0]; if (!file) return;
    const me = (ui.scan = { src: URL.createObjectURL(file), busy: true, msg: 'Opening the photo', p: 0 }); render();
    try {
      me.found = await readPoster(file, (msg, p) => { Object.assign(me, { msg, p }); if (route === 'scan' && $('#scanmsg')) { $('#scanmsg').textContent = msg; $('#scanbar').value = p; } });
      me.text = me.found.text; me.file = file;
    } catch (e) { me.error = e.message || 'Something went wrong reading that photo.'; }
    me.busy = false; if (ui.scan === me && route === 'scan') render();
  },
};
document.addEventListener('change', (e) => {
  const t = e.target, d = t.dataset;
  if (d.change) return changed[d.change](t);
  if (d.mort) { const v = num(t.value); if (v == null || v < 0 || v >= 100) return toast('Enter a percentage from 0 to 99.'); S.mort[d.mort] = v; return commit(); }
  if (d.tick) { (T()[d.tick] ||= {})[d.k] = t.checked; save(); const h = S.homes[rid]; if (d.tick === 'docs') $('#have').textContent = docsFor(h.mode).filter((x) => T().docs[x]).length; return; }
  if ('when' in d) { T().when = t.value; return save(); }
  if (d.s) {
    const x = step(d.s), h = S.homes[rid]; if (d.k === 'date') { x.date = t.value; if (x.done && t.value) x.done = t.value; } else x[d.k] = t.value;
    save(); $(`[data-hint="${d.s}"]`).innerHTML = V.hint(h, stepsFor(h.mode).find((s) => s.key === d.s)); $('#paid').textContent = gbp(V.paidTotal(h), 2);
  }
});

/* ---------- start ---------- */
addEventListener('hashchange', () => { if (trail.at(-2) === location.hash) trail.pop(); else trail.push(location.hash); closeSheet(); render(); });
onSaveError(() => toast('Couldn’t save. Your phone may be out of space or in Private Browsing.'));
await load(); render();
navigator.storage?.persist?.().catch(() => {});
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
