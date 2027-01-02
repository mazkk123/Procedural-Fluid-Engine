import { S, fresh } from './store.js';
import { MODES, FEATURES, featuresFor, TYPES, PRICE_STEPS, AMENITIES, stepsFor, docsFor, receiveFor, VIEW_CHECKS, sampleHomes, art } from './data.js';
import { esc, gbp, miles, fmtMiles, walkMins, fmtDate, fmtTime, isoDate, safeUrl, num, daysBetween } from './util.js';
import { trueCost, reduction, applyFilters, scoreHomes, reasons, depositRules, holdingDeadline, protectDeadline, dueText } from './logic.js';
import { siteSearches, SITE_NAMES, gEmbed, gOpen, gDirections, gStreet } from './live.js';

const I = {
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>', heart: '<path d="M12 20S4 15 4 9a4.3 4.3 0 018-2 4.3 4.3 0 018 2c0 6-8 11-8 11z"/>',
  scan: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l3 3"/>', more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  pin: '<path d="M12 21s7-6 7-11a7 7 0 10-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>', filter: '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.5"/><circle cx="8" cy="17" r="2.5"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>', back: '<path d="M15 5l-7 7 7 7"/>', check: '<path d="M5 12l5 5 9-10"/>', plus: '<path d="M12 5v14M5 12h14"/>', map: '<path d="M9 4L4 6v14l5-2 6 2 5-2V4l-5 2z"/><path d="M9 4v14M15 6v14"/>', list: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  out: '<path d="M8 16L18 6M10 6h8v8"/>', edit: '<path d="M4 20l1-4L16 5l3 3L8 19z"/>', star: '<path d="M12 4l2.5 5.2 5.5.8-4 4 1 5.6-5-2.7-5 2.7 1-5.6-4-4 5.5-.8z"/>', scale: '<path d="M12 4v16M7 20h10M5 7h14M5 7l-2 6h4zM19 7l-2 6h4z"/>', down: '<path d="M6 9l6 6 6-6"/>',
};
export const icon = (n) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${I[n]}</svg>`;
const today = () => isoDate();
const per = (h) => (h.mode === 'buy' ? '' : '<small> a month</small>');
const back = (fallback) => `<button class="icon" data-act="back" data-to="${fallback}" aria-label="Back">${icon('back')}</button>`;

/* ---------- data access ---------- */
export const samples = (mode = S.mode) => (S.samples && S.centre ? sampleHomes(S.centre, mode, today()).map((h) => S.homes[h.id] || h) : []);
export const getHome = (id) => S.homes[id] || (id.startsWith('sample-') && S.centre ? sampleHomes(S.centre, id.split('-')[1], today()).find((h) => h.id === id) : null) || null;
const pool = (mode) => [...Object.values(S.homes).filter((h) => !h.sample && h.mode === mode), ...samples(mode)];
const anchor = () => S.place || S.centre;
const anchorName = () => (S.place ? S.place.label : S.centre?.label || 'you');
const scores = (homes) => scoreHomes(homes, { anchor: anchor(), weights: S.weights, mort: S.mort });
export const title = (h) => h.address || h.postcode || h.type || 'Home';
const sub = (h) => [h.mode === 'room' ? h.type : [h.beds && `${h.beds} bed`, h.type].filter(Boolean).join(' '), h.postcode].filter(Boolean).join(' · ');

export function results() {
  const f = S.filters[S.mode], all = pool(S.mode), homes = applyFilters(all, f, S.centre), sc = scores(homes);
  const cost = (h) => sc.get(h.id).cost, dist = (h) => sc.get(h.id).dist ?? 1e9;
  const by = { best: (a, b) => sc.get(b.id).total - sc.get(a.id).total, price: (a, b) => a.price - b.price, cost: (a, b) => cost(a) - cost(b), near: (a, b) => dist(a) - dist(b), cut: (a, b) => (reduction(b)?.pct || 0) - (reduction(a)?.pct || 0) };
  return { homes: homes.sort(by[S.sort] || by.best), sc, all: all.length };
}
export const filterCount = (f = S.filters[S.mode]) => { const d = fresh(); return ['min', 'max', 'beds', 'by', 'term', 'reduced'].filter((k) => f[k] !== d[k]).length + f.types.length + f.features.length; };

/* ---------- pieces ---------- */
const photos = (h, all) => {
  if (h.photos?.length) return (all ? h.photos : h.photos.slice(0, 6)).map((p, i) => `<img data-photo="${esc(p)}" alt="Photo ${i + 1} of ${esc(title(h))}">`).join('');
  if (h.sample) return [0, 1, 2].map((n) => art(h.art, n)).join('');
  return `<div class="none">${icon('scan')}<span>No photos yet</span></div>`;
};
const heart = (h) => `<button class="icon heart" data-act="save" data-id="${esc(h.id)}" aria-pressed="${S.saved.includes(h.id)}" aria-label="Save ${esc(title(h))}">${icon('heart')}</button>`;
const cutTag = (h) => { const c = reduction(h); return c ? `<span class="tag cut">Reduced ${gbp(c.by)}</span>` : ''; };
const priceLine = (h) => `<span class="price">${gbp(h.price)}${per(h)}</span>${reduction(h) ? ` <s>${gbp(reduction(h).was)}</s>` : ''}`;

function card(h, s, { pick, saved } = {}) {
  const d = miles(anchor(), h), t = S.track[h.id], on = S.compare.includes(h.id);
  const c = s?.cost ?? trueCost(h, S.mort).total;
  return `<article class="home${pick ? ' pick' : ''}">${pick ? '<div class="flag">Best match for you</div>' : ''}
    <div style="position:relative"><div class="pics">${photos(h)}</div>${heart(h)}<div class="over">${h.sample ? '<span class="tag sample">Sample</span>' : ''}${cutTag(h)}</div></div>
    <a class="body" href="#/home/${encodeURIComponent(h.id)}"><div class="row between"><div>${priceLine(h)}</div>${s ? `<span class="score" aria-label="Match score ${s.total} out of 100">${s.total}<small>match</small></span>` : ''}</div>
      <h3>${esc(title(h))}</h3><p class="mute sm">${esc(sub(h))}${d != null ? ` · ${fmtMiles(d)} from ${esc(anchorName())}` : ''}</p>
      <p class="sm">About <b>${gbp(c)}</b> a month all in${h.sources?.length > 1 ? ` · on ${h.sources.length} sites` : ''}</p>
      ${pick && s ? `<ul class="why">${reasons(h, s, anchorName()).map((r) => `<li>${icon('check')}<span>${esc(r[0].toUpperCase() + r.slice(1))}</span></li>`).join('')}</ul>` : ''}
      ${t && saved ? progress(h) : ''}</a>
    <button class="cmp" data-act="compare" data-id="${esc(h.id)}" aria-pressed="${on}">${icon(on ? 'check' : 'scale')}${on ? 'Added to compare' : 'Compare'}</button></article>`;
}
export const nextStep = (h) => stepsFor(h.mode).find((s) => { const x = S.track[h.id]?.steps?.[s.key]; return !x?.done && !x?.skip; });
function progress(h) {
  const st = S.track[h.id]?.steps || {}, n = nextStep(h);
  return `<div class="track" aria-hidden="true">${stepsFor(h.mode).map((s) => `<i class="${st[s.key]?.done || st[s.key]?.skip ? 'y' : s === n ? 'n' : ''}"></i>`).join('')}</div><p class="sm"><b>${n ? 'Next: ' + esc(n.title) : 'All done'}</b></p>`;
}
const modeSeg = (act = 'mode', cur = S.mode) => `<div class="seg" role="group" aria-label="Looking to">${Object.entries(MODES).map(([k, v]) => `<button type="button" data-act="${act}" data-v="${k}" aria-pressed="${cur === k}">${v}</button>`).join('')}</div>`;

/* ---------- search ---------- */
export function welcome() {
  return `<div class="welcome"><svg class="sign" viewBox="0 0 400 210" aria-hidden="true"><path d="M78 24v186" stroke="var(--ink)" stroke-width="11" stroke-linecap="round"/><path d="M78 40h250v112H78z" fill="var(--board)"/><path d="M328 40l34 56-34 56z" fill="var(--board)"/><text x="108" y="92" font-size="38" font-weight="800" fill="#14182b" style="font-family:var(--round)">Which one?</text><text x="108" y="128" font-size="18" font-weight="600" fill="#14182b" style="font-family:var(--round)">Price it. View it. Track it.</text></svg>
    <h1>Find the home worth moving for</h1><p class="mute">Compare rooms, rentals and homes for sale, then keep every viewing, deposit and document in one place.</p>
    ${modeSeg()}<button class="btn pri full" data-act="locate">${icon('pin')}Use my location</button>
    <form data-form="place" class="row"><label class="grow"><span class="vh">Postcode or town</span><input name="q" placeholder="Postcode or town" autocomplete="postal-code" enterkeyhint="search" required></label><button class="btn">Search</button></form></div>`;
}
export function explore(ui) {
  if (!S.centre) return welcome();
  const f = S.filters[S.mode], { homes, sc } = results(), n = filterCount(), own = homes.filter((h) => !h.sample).length;
  const best = homes.length > 2 && [...homes].sort((a, b) => sc.get(b.id).total - sc.get(a.id).total)[0];
  const rest = homes.filter((h) => !(best && S.sort === 'best' && h === best));
  return `<h1 class="vh">Search</h1><div class="search"><button class="where" data-act="where">${icon('pin')}<span class="grow"><b>${esc(S.centre.label)}</b><span class="sm mute">${f.radius ? `Within ${f.radius} mile${f.radius === 1 ? '' : 's'}` : 'Any distance'}${S.centre.town && S.centre.town !== S.centre.label ? ' · ' + esc(S.centre.town) : ''}</span></span></button>
      <button class="filterbtn" data-act="filters" aria-label="Filters, ${n} on">${icon('filter')}${n ? `<i>${n}</i>` : ''}</button></div>
    ${modeSeg()}
    <div class="scroll" role="group" aria-label="Quick filters">${featuresFor(S.mode).slice(0, 6).map(([k, x]) => `<button class="chip" data-act="feat" data-v="${k}" aria-pressed="${f.features.includes(k)}">${x.label}</button>`).join('')}<button class="chip" data-act="reduced" aria-pressed="${f.reduced}">Reduced</button></div>
    <div class="live"><h3>See what’s live near ${esc(S.centre.label)}</h3><p>Opens each site’s own search with your area and, where the site allows, your filters. Found one? Add it here to compare.</p>
      <div class="scroll">${siteSearches(S.centre, S.mode, f).map((s) => `<a class="chip" href="${esc(s.url)}" target="_blank" rel="noopener">${s.name}${icon('out')}</a>`).join('')}</div></div>
    <button class="btn full" data-act="add">${icon('plus')}Add a home you found</button>
    ${S.samples ? `<div class="note" style="margin-top:14px"><b>Homes marked Sample are made up</b>, so you can try the app. Their prices aren’t local prices. <button data-act="nosamples" style="color:var(--blue);font-weight:650;min-height:32px">Hide samples</button></div>` : ''}
    <div class="row between" style="margin:10px 0 6px"><h2>${homes.length} home${homes.length === 1 ? '' : 's'}${own && own !== homes.length ? `, ${own} yours` : ''}</h2><label><span class="vh">Sort by</span><select class="sort" data-change="sort">${Object.entries({ best: 'Best match', price: 'Lowest price', cost: 'Lowest all-in cost', near: 'Nearest', cut: 'Biggest reduction' }).map(([k, v]) => `<option value="${k}"${S.sort === k ? ' selected' : ''}>${v}</option>`).join('')}</select></label></div>
    ${!homes.length ? `<div class="empty card"><h2>${n ? 'Nothing fits those filters' : 'No homes here yet'}</h2><p class="mute">${n ? 'Try a wider price range or fewer must-haves.' : 'Open a site above, then add the homes you like to compare them.'}</p>${n ? '<button class="btn pri" data-act="clearfilters">Clear filters</button>' : ''}</div>`
      : ui.map ? '<div id="map"></div><div class="peek" id="peek"></div>'
      : `<div class="grid">${best && S.sort === 'best' ? card(best, sc.get(best.id), { pick: true }) : ''}${rest.map((h) => card(h, sc.get(h.id))).join('')}</div>`}`;
}
export const peekCard = (id) => { const h = getHome(id); return h ? card(h, results().sc.get(id)) : ''; };
export const pinsFor = () => { const { homes, sc } = results(); const top = [...homes].sort((a, b) => sc.get(b.id).total - sc.get(a.id).total)[0]; return homes.filter((h) => h.lat != null).map((h) => ({ id: h.id, lat: h.lat, lng: h.lng, top: h === top, title: `${title(h)}, ${gbp(h.price)}`, text: h.price >= 1e6 ? '£' + (h.price / 1e6).toFixed(2) + 'm' : h.price >= 1e4 ? '£' + Math.round(h.price / 1000) + 'k' : gbp(h.price) })); };

export const barFor = (route, ui) => {
  let b = '';
  if (route === 'explore' && S.centre && results().homes.length) b += `<button class="btn small dark" data-act="togglemap">${icon(ui.map ? 'list' : 'map')}${ui.map ? 'List' : 'Map'}</button>`;
  if (['explore', 'saved', 'home'].includes(route) && S.compare.length) b += `<a class="btn small pri" href="#/compare">${icon('scale')}Compare ${S.compare.length}</a>`;
  return b;
};

/* ---------- one home ---------- */
export function home(h) {
  const m = S.mort, cost = trueCost(h, m), cut = reduction(h), all = pool(h.mode), list = all.some((x) => x.id === h.id) ? all : [...all, h], s = scores(list).get(h.id);
  const r = depositRules(h.price), t = S.track[h.id], id = esc(h.id), c = h.contact || {}, low = Math.min(...(h.sources || []).map((x) => x.price || Infinity));
  const pts = [S.place, S.centre].filter(Boolean);
  return `<div class="top">${back('explore')}<div class="row">${h.sample ? '' : `<button class="icon" data-act="edit" data-id="${id}" aria-label="Edit">${icon('edit')}</button>`}${heart(h)}</div></div>
    <div class="hero"><div class="pics">${photos(h, true)}</div></div>
    ${h.sample ? '<div class="note" style="margin-top:12px"><b>This is a made-up sample home.</b> The address, price and pictures aren’t real. The map and nearby places are.</div>' : ''}
    <div class="stack" style="margin-top:16px"><div class="row between"><div>${priceLine(h)}</div>${s ? `<span class="score">${s.total}<small>match</small></span>` : ''}</div>
      <div><h1>${esc(title(h))}</h1><p class="mute">${esc(sub(h))}</p></div><div class="row wrap">${cutTag(h)}${(h.features || []).filter((k) => FEATURES[k]).map((k) => `<span class="tag">${FEATURES[k].label}</span>`).join('')}</div>
      <div class="row"><a class="btn pri grow" href="#/track/${encodeURIComponent(h.id)}">${icon('key')}${t ? 'Open tracker' : 'Track this home'}</a><button class="btn" data-act="compare" data-id="${id}">${icon(S.compare.includes(h.id) ? 'check' : 'scale')}${S.compare.includes(h.id) ? 'Added' : 'Compare'}</button></div></div>
    <div class="cols"><div>
    <section><h2>What it really costs</h2><div class="list">${cost.lines.map((l) => `<div><span>${l.label}${l.est ? ' <span class="mute sm">estimate</span>' : ''}</span><b class="r">${gbp(l.value)}</b></div>`).join('')}<div class="total"><span>Each month</span><b class="r">${gbp(cost.total)}</b></div></div>
      ${h.mode === 'buy' ? `<div class="card" style="margin-top:10px"><div class="two"><label class="f">Deposit %<input inputmode="decimal" data-mort="deposit" value="${esc(m.deposit)}"></label><label class="f">Interest %<input inputmode="decimal" data-mort="rate" value="${esc(m.rate)}"></label></div><p class="sm mute" style="margin-top:8px">${gbp(h.price * m.deposit / 100)} deposit, ${esc(m.years)} year repayment mortgage. An illustration, not a quote.</p></div>`
        : `<p class="sm mute" style="margin-top:8px">Most you can be asked for in England: ${gbp(r.holdingMax, 2)} holding deposit and ${gbp(r.depositMax, 2)} tenancy deposit (${r.weeks} weeks’ rent).</p>`}</section>
    <section><h2>Price on each site</h2>${h.sources?.length ? `<div class="list">${h.sources.map((x) => { const u = safeUrl(x.url); return `<div><span class="grow">${u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(x.site)}</a>` : esc(x.site)}${x.checked ? `<br><span class="mute sm">Checked ${fmtDate(x.checked)}</span>` : ''}</span><span class="r"><b>${gbp(x.price)}</b>${x.price === low && h.sources.length > 1 ? '<br><span class="good sm">Lowest</span>' : ''}</span></div>`; }).join('')}</div>` : '<p class="mute">No sites added yet.</p>'}
      <button class="btn small full" style="margin-top:10px" data-act="logprice" data-id="${id}">${icon('plus')}Add or update a price</button></section>
    <section><h2>Price history</h2>${cut ? `<p class="good"><b>Down ${gbp(cut.by)} (${cut.pct}%)</b> since it was ${gbp(cut.was)}</p>` : ''}<div class="list" style="margin-top:8px">${[...(h.history || [])].reverse().map((x) => `<div><span>${fmtDate(x.d)}</span><b class="r">${gbp(x.price)}</b></div>`).join('') || '<div>No prices logged</div>'}</div></section>
    ${s ? `<section><h2>Why it scores ${s.total}</h2><div class="list">${s.parts.map((p) => `<div><span style="width:80px">${p.label}</span><span class="meter"><i style="width:${Math.round(p.v * 100)}%"></i></span><b class="r" style="width:30px">${Math.round(p.v * 100)}</b></div>`).join('')}</div><p class="sm mute" style="margin-top:8px">Scored against the other homes in your list. Change what matters most in Filters.</p></section>` : ''}
    </div><div>
    ${h.lat != null ? `<section><h2>Where it is</h2><iframe class="gmap" loading="lazy" title="Google map" src="${esc(gEmbed(h))}"></iframe>
      <div class="list" style="margin-top:10px">${pts.map((p) => { const d = miles(p, h); return `<div><span class="grow"><b>${fmtMiles(d)}</b> from ${esc(p.label)}<br><span class="mute sm">Straight line, about ${walkMins(d)} min on foot</span></span><a class="btn small" href="${esc(gDirections(p, h))}" target="_blank" rel="noopener">Route</a></div>`; }).join('')}${S.place ? '' : '<div><span>How far from work or uni?</span><button class="btn small" data-act="place">Add a place</button></div>'}</div>
      <div class="row" style="margin-top:10px"><a class="btn small grow" href="${esc(gOpen(h))}" target="_blank" rel="noopener">Google Maps</a><a class="btn small grow" href="${esc(gStreet(h))}" target="_blank" rel="noopener">Street View</a></div></section>
    <section><h2>What’s nearby</h2><div id="amen" data-id="${id}"><p class="mute">Looking up nearby places…</p></div></section>` : `<section><h2>Where it is</h2><div class="note">Add a postcode to see the map, distances and what’s nearby. <button class="btn small" data-act="edit" data-id="${id}">Add postcode</button></div></section>`}
    ${h.postcode && h.mode === 'buy' ? `<section><h2>Sold prices in ${esc(h.postcode)}</h2><div id="sold" data-pc="${esc(h.postcode)}"><p class="mute">Checking HM Land Registry…</p></div></section>` : ''}
    ${h.sample ? '' : `<section><h2>Contact</h2>${contact(h, c)}</section>`}
    <section><h2>Good to know</h2><div class="list">${[['Bedrooms', h.beds], ['Bathrooms', h.baths], ['Size', h.sqm && `${h.sqm} m²`], ['EPC rating', h.epc], ['Available', h.available && fmtDate(h.available)], ['Minimum stay', h.minTerm && `${h.minTerm} month${h.minTerm === 1 ? '' : 's'}`]].filter(([, v]) => v).map(([k, v]) => `<div><span>${k}</span><b class="r">${esc(v)}</b></div>`).join('') || '<div class="mute">No details added</div>'}</div>${h.notes ? `<p class="card" style="margin-top:10px;white-space:pre-wrap">${esc(h.notes)}</p>` : ''}</section>
    </div></div>${h.sample ? '' : `<button class="btn danger full" style="margin-top:28px" data-act="delete" data-id="${id}">Delete this home</button>`}`;
}
function contact(h, c) {
  const tel = (c.phone || '').replace(/[^\d+]/g, ''), wa = tel.replace(/^0/, '44').replace(/^\+/, '');
  if (!c.name && !tel && !c.email) return `<button class="btn small full" data-act="contact" data-id="${esc(h.id)}">${icon('plus')}Add the agent, landlord or seller</button>`;
  return `<div class="card stack"><div class="row between"><div><h3>${esc(c.name || 'Contact')}</h3><p class="mute sm">${esc([c.role, c.phone, c.email].filter(Boolean).join(' · '))}</p></div><button class="icon" data-act="contact" data-id="${esc(h.id)}" aria-label="Edit contact">${icon('edit')}</button></div>
    <div class="row wrap">${tel ? `<a class="btn small grow" href="tel:${esc(tel)}">Call</a><a class="btn small grow" href="https://wa.me/${esc(wa)}" target="_blank" rel="noopener">WhatsApp</a>` : ''}${c.email ? `<a class="btn small grow" href="mailto:${esc(encodeURIComponent(c.email).replace('%40', '@'))}?subject=${encodeURIComponent('Viewing: ' + title(h))}">Email</a>` : ''}</div></div>`;
}
export function amenityList(h, a) {
  const rows = AMENITIES.filter(([k]) => a[k]).map(([k, label]) => `<div><span class="grow">${label}${a[k].name ? `<br><span class="mute sm">${esc(a[k].name)}</span>` : ''}</span><a class="r" href="${esc(gDirections(h, { ...a[k], address: '' }, 'walking'))}" target="_blank" rel="noopener"><b>${fmtMiles(a[k].m)}</b><br><span class="sm">${walkMins(a[k].m)} min walk</span></a></div>`).join('');
  return (rows ? `<div class="list">${rows}</div>` : '<p class="mute">Nothing mapped close by.</p>') + '<p class="sm mute" style="margin-top:8px">Nearest of each, from OpenStreetMap. Times are estimates.</p>';
}
export const soldList = (rows) => (rows.length ? `<div class="list">${rows.slice(0, 6).map((x) => `<div><span class="grow">${esc(x.addr)}<br><span class="mute sm">${new Date(x.date).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })}</span></span><b class="r">${gbp(x.price)}</b></div>`).join('')}</div>` : '<p class="mute">No recorded sales in this postcode.</p>') + '<p class="sm mute" style="margin-top:8px">Contains HM Land Registry data © Crown copyright and database right. Open Government Licence v3.0.</p>';

/* ---------- saved ---------- */
export function saved() {
  const homes = S.saved.map(getHome).filter(Boolean), sc = new Map();
  for (const m of Object.keys(MODES)) { const g = homes.filter((h) => h.mode === m); if (g.length) for (const [k, v] of scores(g)) sc.set(k, v); }
  const cuts = homes.filter(reduction), old = homes.filter((h) => !h.sample && h.sources?.length && h.sources.every((s) => !s.checked || daysBetween(s.checked, today()) >= 7));
  return `<div class="row between"><h1>Saved</h1><button class="btn small" data-act="add">${icon('plus')}Add</button></div>
    ${homes.length ? `${cuts.length ? `<div class="note" style="margin-top:14px"><b>${cuts.length} price ${cuts.length === 1 ? 'drop' : 'drops'}:</b> ${cuts.map((h) => `${esc(title(h))} is down ${gbp(reduction(h).by)}`).join(', ')}.</div>` : ''}
      ${old.length ? `<div class="note" style="margin-top:10px"><b>Time to recheck:</b> ${old.map((h) => `<a href="#/home/${encodeURIComponent(h.id)}">${esc(title(h))}</a>`).join(', ')}. You last checked the price over a week ago.</div>` : ''}
      <div class="grid" style="margin-top:16px">${homes.map((h) => card(h, sc.get(h.id), { saved: true })).join('')}</div>`
    : `<div class="empty">${icon('heart')}<h2>No saved homes yet</h2><p class="mute">Tap the heart on any home to keep it here, compare it and track price drops.</p><a class="btn pri" href="#/explore">Start searching</a></div>`}`;
}

/* ---------- compare ---------- */
export function compare() {
  const homes = S.compare.map(getHome).filter(Boolean);
  const head = `<div class="top">${back('saved')}${homes.length ? '<button class="btn small" data-act="clearcompare">Clear</button>' : ''}</div><h1>Compare</h1>`;
  if (homes.length < 2) return head + `<div class="empty"><p class="mute">Choose ${homes.length ? 'one more home' : 'at least two homes'} to see them side by side.</p><a class="btn pri" href="#/explore">Choose homes</a></div>`;
  const mixed = new Set(homes.map((h) => h.mode)).size > 1, sc = scores(homes), costs = homes.map((h) => trueCost(h, S.mort).total);
  const win = homes.reduce((a, b) => (sc.get(b.id).total > sc.get(a.id).total ? b : a)), cheap = homes[costs.indexOf(Math.min(...costs))], dearest = Math.max(...costs);
  const d = homes.map((h) => miles(anchor(), h)), near = d.every((x) => x == null) ? null : homes[d.indexOf(Math.min(...d.map((x) => x ?? 1e9)))];
  const row = (label, vals, show, best) => {
    const ok = vals.filter((v) => v != null && v !== ''), top = best && new Set(ok).size > 1 ? Math[best](...ok) : null;
    return ok.length ? `<tr><th scope="row">${label}</th>${vals.map((v) => `<td class="${top != null && v === top ? 'win' : ''}">${v == null || v === '' ? '<span class="mute">Not known</span>' : show(v)}</td>`).join('')}</tr>` : '';
  };
  const feats = Object.keys(FEATURES).filter((k) => homes.some((h) => h.features?.includes(k)));
  return head + `<div class="card" style="margin-top:14px;border:3px solid var(--board)"><h2>${esc(title(win))} is the best match</h2><p style="margin-top:6px">${cheap === win ? `It also costs the least each month, at ${gbp(Math.min(...costs))} all in${dearest - costs[homes.indexOf(win)] > 5 ? `, which saves ${gbp((dearest - Math.min(...costs)) * 12)} a year over the dearest` : ''}.` : `${esc(title(cheap))} is ${gbp(costs[homes.indexOf(win)] - Math.min(...costs))} a month cheaper all in, if price matters most.`}${near && near !== win ? ` ${esc(title(near))} is the closest to ${esc(anchorName())}.` : ''}</p>${mixed ? '<p class="sm mute" style="margin-top:6px">You’re mixing rooms, rentals or homes to buy, so treat the match scores with care.</p>' : ''}</div>
    <div class="tablewrap"><table class="vs"><thead><tr><th></th>${homes.map((h) => `<th scope="col"><a class="thumb" href="#/home/${encodeURIComponent(h.id)}" aria-label="Open ${esc(title(h))}">${h.photos?.length ? `<img data-photo="${esc(h.photos[0])}" alt="">` : h.sample ? art(h.art, 0) : ''}</a>${esc(title(h))}${h.sample ? '<br><span class="tag sample">Sample</span>' : ''}</th>`).join('')}</tr></thead><tbody>
    ${row('Match', homes.map((h) => sc.get(h.id).total), (v) => v, 'max')}${row('Price', homes.map((h) => h.price), (v) => gbp(v), 'min')}${row('All in, monthly', costs.map(Math.round), (v) => gbp(v), 'min')}
    ${row('Reduced by', homes.map((h) => reduction(h)?.by), (v) => gbp(v), 'max')}${row('Sites listed', homes.map((h) => h.sources?.map((s) => `${s.site} ${gbp(s.price)}`).join('\n')), (v) => esc(v).replace(/\n/g, '<br>'))}
    ${row('Distance', d, (v) => fmtMiles(v), 'min')}${row('Type', homes.map((h) => h.type), esc)}${row('Bedrooms', homes.map((h) => h.beds), esc, 'max')}${row('Size', homes.map((h) => h.sqm), (v) => esc(v) + ' m²', 'max')}${row('EPC', homes.map((h) => h.epc), esc)}
    ${row('Your rating', homes.map((h) => S.track[h.id]?.rating), (v) => '★'.repeat(Number(v)), 'max')}${row('Most upfront', homes.map((h) => (h.mode === 'buy' ? h.price * S.mort.deposit / 100 : depositRules(h.price).depositMax + h.price)), (v) => gbp(v), 'min')}
    ${feats.map((k) => `<tr><th scope="row">${FEATURES[k].label}</th>${homes.map((h) => `<td>${h.features?.includes(k) ? '<b class="good">Yes</b>' : '<span class="mute">No</span>'}</td>`).join('')}</tr>`).join('')}
    <tr><td></td>${homes.map((h) => `<td><button class="btn small" data-act="compare" data-id="${esc(h.id)}">Remove</button></td>`).join('')}</tr></tbody></table></div><p class="sm mute" style="margin-top:12px">Most upfront is the first month’s rent plus the highest legal deposit in England, or your mortgage deposit if buying.</p>`;
}

/* ---------- scan ---------- */
export function scan(ui) {
  const r = ui.scan;
  let body;
  if (!r) body = `<div class="drop">${icon('scan')}<p>Photograph a To Let, For Sale or room poster. Doorstep reads the postcode, price and phone number, then finds homes around it.</p><label class="btn pri full">Take a photo<input class="vh" type="file" accept="image/*" capture="environment" data-change="scan"></label><label class="btn full">Choose from photos<input class="vh" type="file" accept="image/*" data-change="scan"></label></div><p class="sm mute" style="margin-top:12px">The picture is read on your phone and never uploaded. The first scan downloads the reader, about 7 MB.</p>`;
  else if (r.busy) body = `<img class="shot" src="${r.src}" alt="Your poster"><div class="card stack" style="margin-top:16px"><h2 id="scanmsg">${esc(r.msg)}</h2><progress id="scanbar" max="1" value="${r.p}"></progress></div>`;
  else if (r.error) body = `<img class="shot" src="${r.src}" alt="Your poster"><div class="card warn" style="margin:16px 0">${esc(r.error)}</div><button class="btn pri full" data-act="rescan">Try another photo</button>`;
  else {
    const f = r.found, got = f.postcode || f.price || f.phone || f.beds, link = safeUrl(f.qr) || safeUrl(f.url ? 'https://' + f.url.replace(/^https?:\/\//, '') : '');
    const q = [f.phone, f.url, f.beds && `${f.beds} bedroom`, f.postcode || S.centre?.label, f.mode === 'buy' ? 'for sale' : 'to let'].filter(Boolean).join(' ');
    body = `<img class="shot" src="${r.src}" alt="Your poster"><div class="stack" style="margin-top:16px"><div><h2>${got ? 'Check what we read' : 'We couldn’t read much from that'}</h2><p class="mute">${got ? 'Fix anything that looks wrong.' : 'Fill in what you can see, or try a closer, straighter photo.'}</p></div>
      ${modeSeg('scanmode', f.mode || S.mode)}
      <form data-form="scan" class="stack" id="scanform"><label class="f">Postcode or area<input name="postcode" value="${esc(f.postcode)}" placeholder="e.g. M14 5TQ" autocapitalize="characters"></label><button type="button" class="btn small" data-act="scanhere">${icon('pin')}I’m standing by it</button>
        <div class="two"><label class="f">Price ${f.weekly ? '<small>converted to monthly</small>' : ''}<input name="price" inputmode="decimal" value="${esc(f.price)}"></label><label class="f">Bedrooms<input name="beds" inputmode="numeric" value="${esc(f.beds)}"></label></div>
        <label class="f">Phone<input name="phone" type="tel" value="${esc(f.phone)}"></label>
        <button class="btn pri full" name="go" value="search">${icon('search')}Find similar homes here</button><button class="btn full" name="go" value="add">${icon('plus')}Add this home</button></form>
      <div class="row wrap">${link ? `<a class="btn small grow" href="${esc(link)}" target="_blank" rel="noopener">Open ${esc(new URL(link).hostname)}</a>` : ''}<a class="btn small grow" href="https://www.google.com/search?${new URLSearchParams({ q })}" target="_blank" rel="noopener">Search Google for it</a></div>
      ${r.text ? `<details class="card"><summary><b>All the text we found</b></summary><p style="white-space:pre-wrap;margin-top:8px" class="sm">${esc(r.text)}</p></details>` : ''}<button class="btn full" data-act="rescan">Scan another</button></div>`;
  }
  return `<h1 style="margin-bottom:16px">Scan a poster</h1>${body}`;
}

/* ---------- tracker ---------- */
export const paidTotal = (h) => stepsFor(h.mode).filter((s) => s.amount && !s.notPaid && s.key !== 'offer' && S.track[h.id]?.steps?.[s.key]?.done).reduce((a, s) => a + (num(S.track[h.id].steps[s.key].amount) || 0), 0);
export function tracker() {
  const homes = Object.keys(S.track).map(getHome).filter(Boolean), now = Date.now();
  const up = homes.filter((h) => Date.parse(S.track[h.id].when) > now - 36e5 && !S.track[h.id].steps?.viewed?.done).sort((a, b) => Date.parse(S.track[a.id].when) - Date.parse(S.track[b.id].when));
  const line = (h, extra) => `<a class="card row" style="text-decoration:none;color:inherit" href="#/track/${encodeURIComponent(h.id)}"><div class="grow stack" style="gap:7px">${extra}</div></a>`;
  return `<h1>Tracker</h1>${homes.length ? `${up.length ? `<section><h2>Coming up</h2><div class="stack">${up.map((h) => line(h, `<b>${fmtDate(S.track[h.id].when)}, ${fmtTime(S.track[h.id].when)}</b><span>View ${esc(title(h))}</span>`)).join('')}</div></section>` : ''}
    <section><h2>Your homes</h2><div class="stack">${homes.map((h) => line(h, `<div class="row between"><h3>${esc(title(h))}</h3><b>${gbp(h.price)}</b></div>${progress(h)}${paidTotal(h) ? `<p class="sm mute">${gbp(paidTotal(h), 2)} paid so far</p>` : ''}`)).join('')}</div></section>`
    : `<div class="empty">${icon('key')}<h2>Nothing to track yet</h2><p class="mute">Open a home and tap Track this home. You’ll get each step from first call to moving in, with deposits and documents.</p><a class="btn pri" href="#/${S.saved.length ? 'saved' : 'explore'}">${S.saved.length ? 'Choose a saved home' : 'Find a home'}</a></div>`}`;
}
/** Warnings and deadlines under a step; refreshed on their own so typing isn't interrupted. */
export function hint(h, s) {
  const t = S.track[h.id], x = t.steps[s.key] || {}, r = depositRules(h.price), amt = num(x.amount), out = [], seen = t.steps.viewed?.done;
  const note = (txt, warn) => out.push(`<p class="note${warn ? ' warn' : ''}">${txt}</p>`);
  if (s.tip) note(s.tip);
  if (s.holding) {
    note(`A holding deposit takes the home off the market while checks are done. In England the most is one week’s rent: <b>${gbp(r.holdingMax, 2)}</b>. If they don’t want one, tap Not needed.`);
    if (!seen && !x.skip) note('You haven’t marked a viewing yet. Don’t pay for a home you or someone you trust hasn’t seen.', true);
    if (amt > r.holdingMax) note(`${gbp(amt, 2)} is ${gbp(amt - r.holdingMax, 2)} over the limit in England. Ask for the extra back.`, true);
    if (x.done) { const dl = holdingDeadline(x.done); note(`Agree the tenancy by <b>${fmtDate(dl)}</b> (${dueText(dl, today())}), unless you settled on another date in writing. If the landlord pulls out, you should get this back.`); }
  }
  if (s.deposit) {
    note(`The most in England is ${r.weeks} weeks’ rent: <b>${gbp(r.depositMax, 2)}</b>. Any holding deposit is usually taken off this or the first month’s rent.`);
    if (amt > r.depositMax) note(`${gbp(amt, 2)} is over the limit. Query it before you pay.`, true);
    if (x.done) { const dl = protectDeadline(x.done); note(`It must be in a protection scheme, and you must have the details, by <b>${fmtDate(dl)}</b> (${dueText(dl, today())}). This doesn’t apply if you lodge with your landlord.`); }
  }
  return out.join('');
}
export function track(h, ui) {
  const t = S.track[h.id], id = esc(h.id), steps = stepsFor(h.mode), next = nextStep(h), openKey = ui.step ?? next?.key, paid = paidTotal(h);
  const docs = docsFor(h.mode), recv = receiveFor(h.mode), have = docs.filter((d) => t.docs?.[d]).length;
  const box = (d, set) => `<label class="check"><input type="checkbox" data-tick="${set}" data-k="${esc(d)}" ${t[set]?.[d] ? 'checked' : ''}><span>${esc(d)}</span></label>`;
  return `<div class="top">${back('track')}<button class="btn small" data-act="untrack" data-id="${id}">Stop tracking</button></div>
    <h1>${esc(title(h))}</h1><p class="mute">${gbp(h.price)}${h.mode === 'buy' ? '' : ' a month'} · <a href="#/home/${encodeURIComponent(h.id)}">See details</a></p>${h.sample ? '<p class="note" style="margin-top:12px">This is a made-up sample home, so you can try the tracker.</p>' : ''}
    <div class="card stack" style="margin:16px 0">${progress(h)}<div class="row between"><span>Paid so far</span><b class="num" id="paid">${gbp(paid, 2)}</b></div></div>
    <ol class="steps">${steps.map((s, i) => {
      const x = t.steps[s.key] || {}, state = x.done ? 'done' : x.skip ? 'skip' : s === next ? 'now' : '';
      const fin = x.done || x.skip;
      return `<li class="${state}"><span class="dot">${x.done ? icon('check') : i + 1}</span><details data-step="${s.key}" ${openKey === s.key ? 'open' : ''}><summary><span>${esc(s.title)}</span><span class="sm mute">${x.skip ? 'Not needed' : x.done ? fmtDate(x.done) : s.viewing && t.when ? fmtDate(t.when) : ''}</span></summary><div class="d">
        <div class="stack" data-hint="${s.key}">${hint(h, s)}</div>
        ${s.key === 'contact' ? (h.sample ? '' : contact(h, h.contact || {})) : ''}
        ${s.viewing ? `<label class="f">Date and time<input type="datetime-local" data-when value="${esc(t.when)}"></label><div class="row wrap"><button class="btn small grow" data-act="ics" data-id="${id}">Add to calendar</button>${h.lat != null ? `<a class="btn small grow" href="${esc(gDirections(null, h))}" target="_blank" rel="noopener">Directions</a>` : ''}</div>` : ''}
        ${s.visit ? `<div><b>How was it?</b><div class="stars" role="group" aria-label="Rating">${[1, 2, 3, 4, 5].map((n) => `<button data-act="rate" data-v="${n}" class="${(t.rating || 0) >= n ? 'on' : ''}" aria-label="${n} star${n > 1 ? 's' : ''}" aria-pressed="${t.rating === n}">${icon('star')}</button>`).join('')}</div></div><div>${VIEW_CHECKS.map((d) => box(d, 'checks').replace('class="check"', 'class="check on"')).join('')}</div>${h.sample ? '' : `<label class="btn small">Add photos from the viewing<input class="vh" type="file" accept="image/*" multiple data-change="photos" data-id="${id}"></label>`}` : ''}
        ${s.viewing ? '' : `<div class="two">${s.amount ? `<label class="f">${s.amount}<input inputmode="decimal" placeholder="£" data-s="${s.key}" data-k="amount" value="${esc(x.amount)}"></label>` : ''}<label class="f">Date<input type="date" data-s="${s.key}" data-k="date" value="${esc(x.done || x.date || '')}"></label></div>`}
        <label class="f">Notes<textarea data-s="${s.key}" data-k="note" rows="2">${esc(x.note)}</textarea></label>
        <div class="row">${fin ? `<button class="btn small grow" data-act="undo" data-v="${s.key}">Undo</button>` : `<button class="btn small pri grow" data-act="done" data-v="${s.key}">${icon('check')}${s.visit ? 'I’ve been' : 'Mark as done'}</button>${s.optional ? `<button class="btn small" data-act="skip" data-v="${s.key}">Not needed</button>` : ''}`}</div></div></details></li>`;
    }).join('')}</ol>
    <section><h2>Documents you’ll need</h2><p class="mute sm"><span id="have">${have}</span> of ${docs.length} ready</p><div class="card" style="margin-top:8px">${docs.map((d) => box(d, 'docs')).join('')}</div></section>
    <section><h2>Documents to get from them</h2><div class="card">${recv.map((d) => box(d, 'recv')).join('')}</div></section>
    <section><h2>Useful links</h2><div class="list">${(h.mode === 'buy' ? [['How to buy a home', 'https://www.gov.uk/government/publications/how-to-buy-a-home'], ['Stamp duty calculator', 'https://www.tax.service.gov.uk/calculate-stamp-duty-land-tax/'], ['Compare home insurance at GoCompare', 'https://www.gocompare.com/home-insurance/']] : [['How to rent: GOV.UK guide', 'https://www.gov.uk/government/publications/how-to-rent'], ['Renters’ Rights Act for tenants', 'https://www.gov.uk/guidance/renters-rights-act-overview-for-tenants'], ['Deposit protection', 'https://www.gov.uk/tenancy-deposit-protection'], ['Compare contents insurance at GoCompare', 'https://www.gocompare.com/home-insurance/']]).map(([a, b]) => `<div><a href="${b}" target="_blank" rel="noopener">${a}</a></div>`).join('')}</div><p class="sm mute" style="margin-top:10px">Steps and limits are for England and are general guidance, not legal advice. Scotland, Wales and Northern Ireland have different rules.</p></section>`;
}

/* ---------- more ---------- */
export function more() {
  return `<h1>More</h1><section><h2>Your places</h2><div class="list"><div><span class="grow">Work, uni or family<br><span class="mute sm">${S.place ? esc(S.place.label) : 'Used for distances and match scores'}</span></span><button class="btn small" data-act="place">${S.place ? 'Change' : 'Add'}</button></div></div></section>
    <section><h2>Sample homes</h2><div class="list"><label class="check on"><span class="grow">Show made-up homes in search</span><input type="checkbox" data-change="samples" ${S.samples ? 'checked' : ''}></label></div></section>
    <section><h2>Google Maps pins</h2><div class="card stack"><p class="sm">Maps and directions on each home already use Google. To show the price-pin map on Google too, paste your own Maps JavaScript API key. Without one, pins use OpenStreetMap.</p><form data-form="gkey" class="row"><label class="grow"><span class="vh">Google Maps key</span><input name="key" value="${esc(S.gkey)}" placeholder="API key" autocomplete="off" autocapitalize="off" spellcheck="false"></label><button class="btn">Save</button></form><p class="sm mute">Restrict the key to this website in Google Cloud. It stays on this device.</p></div></section>
    <section><h2>Your data</h2><div class="card stack"><p class="sm">Your homes, photos, notes and payments are kept on this device only. Postcodes and map positions are sent to the lookup and map services below. iPhone can clear website data you haven’t used for a while, so add Doorstep to your Home Screen and back up now and then.</p><div class="row wrap"><button class="btn small grow" data-act="export">Back up</button><label class="btn small grow">Restore<input class="vh" type="file" accept="application/json,.json" data-change="import"></label></div><button class="btn small danger" data-act="wipe">Delete everything</button></div></section>
    <section><h2>Put it on your iPhone</h2><div class="card">In Safari, tap Share, then Add to Home Screen.</div></section>
    <section><h2>Where the information comes from</h2><div class="card stack sm"><p><b>Homes:</b> the ones you add, plus labelled samples. Rightmove, Zoopla, SpareRoom and the others don’t offer a public listings feed, so Doorstep opens their searches for you and can’t watch their prices by itself.</p><p><b>Postcodes:</b> postcodes.io. Contains OS, Royal Mail and ONS data © Crown copyright and database right.</p><p><b>Nearby places and pin map:</b> © OpenStreetMap contributors.</p><p><b>Sold prices:</b> HM Land Registry, for England and Wales.</p><p>Doorstep isn’t connected to any of the sites it links to.</p></div></section>`;
}

/* ---------- sheets ---------- */
export const sheet = (name, body, foot = '') => `<div class="head"><h2>${name}</h2><button type="button" class="icon" data-act="close" aria-label="Close">${icon('x')}</button></div><div class="in">${body}</div>${foot ? `<div class="foot">${foot}</div>` : ''}`;
const opts = (list, cur, any, show) => `<option value="">${any}</option>` + list.map((v) => `<option value="${esc(v)}"${String(cur ?? '') === String(v) ? ' selected' : ''}>${show(v)}</option>`).join('');

export function filterSheet() {
  const f = S.filters[S.mode], m = S.mode, steps = PRICE_STEPS[m], chips = (name, list, cur) => `<div class="row wrap">${list.map(([v, l]) => `<label class="chip"><input type="checkbox" name="${name}" value="${esc(v)}" ${cur.includes(v) ? 'checked' : ''}>${l}</label>`).join('')}</div>`;
  const w = (k, l) => `<label class="f"><span class="row between"><span>${l}</span><small>Not much to a lot</small></span><input type="range" name="w_${k}" min="0" max="3" step="1" value="${S.weights[k]}"></label>`;
  return `<form data-form="filters">${sheet('Filters', `<fieldset><legend>Price${m === 'buy' ? '' : ' a month'}</legend><div class="two"><label class="f">Lowest<select name="min">${opts(steps, f.min, 'No min', gbp)}</select></label><label class="f">Highest<select name="max">${opts(steps, f.max, 'No max', gbp)}</select></label></div></fieldset>
    <div class="two"><label class="f">Distance<select name="radius">${opts([0.5, 1, 2, 3, 5, 10, 20], f.radius, 'Any', (v) => `${v} mile${v > 1 ? 's' : ''}`)}</select></label>${m === 'room' ? `<label class="f">Shortest stay<select name="term">${opts([1, 3, 6, 12], f.term, 'Any', (v) => `${v} month${v > 1 ? 's' : ''}`)}</select></label>` : `<label class="f">Bedrooms<select name="beds">${opts([1, 2, 3, 4, 5], f.beds, 'Any', (v) => `${v} or more`)}</select></label>`}</div>
    ${m === 'buy' ? '' : `<label class="f">Available by<input type="date" name="by" value="${esc(f.by)}"></label>`}
    <fieldset><legend>Type</legend>${chips('types', TYPES[m].map((t) => [t, t]), f.types)}</fieldset><fieldset><legend>Must have</legend>${chips('features', featuresFor(m).map(([k, x]) => [k, x.label]), f.features)}</fieldset>
    <fieldset>${chips('reduced', [['1', 'Reduced homes only']], f.reduced ? ['1'] : [])}</fieldset>
    <fieldset><legend>What matters most to you?</legend><div class="stack">${w('price', 'Price')}${w('distance', `Close to ${esc(anchorName())}`)}${w('features', 'Extras')}${w('space', 'Space')}</div></fieldset>`, '<button type="button" class="btn" data-act="clearfilters">Clear</button><button class="btn pri grow">Show homes</button>')}</form>`;
}
export const placeSheet = (kind) => sheet(kind === 'centre' ? 'Where are you looking?' : 'Add a place', `${kind === 'centre' ? '' : '<p class="mute">Work, uni, school or family. Every home shows how far it is from here.</p>'}<button class="btn pri" data-act="${kind === 'centre' ? 'locate' : 'placehere'}">${icon('pin')}Use my location</button><form data-form="${kind === 'centre' ? 'place' : 'anchor'}" class="stack"><label class="f">Postcode or town<input name="q" required enterkeyhint="search" autocomplete="off"></label>${kind === 'centre' ? '' : '<label class="f">Name<input name="label" placeholder="Work" maxlength="30"></label>'}<button class="btn full">${kind === 'centre' ? 'Search here' : 'Save place'}</button></form>${kind !== 'centre' && S.place ? '<button class="btn danger" data-act="noplace">Remove place</button>' : ''}`);

export function editSheet(h) {
  const mode = h.mode, isNew = !S.homes[h.id];
  return `<form data-form="home" data-id="${esc(h.id)}">${sheet(isNew ? 'Add a home' : 'Edit home', `${isNew ? '<p class="mute">Paste the link from the listing, then copy over the price. Sites don’t let apps read listings for you.</p>' : ''}
    ${modeSeg('editmode', mode)}<label class="f">Listing link<input name="url" type="url" inputmode="url" placeholder="https://" value="${esc(h.sources?.[0]?.url)}"></label>
    <div class="two"><label class="f">Price${mode === 'buy' ? '' : ' a month'}<input name="price" inputmode="decimal" required placeholder="£" value="${esc(h.price)}"></label><label class="f">Site<input name="site" list="sites" placeholder="Rightmove" value="${esc(h.sources?.[0]?.site)}"><datalist id="sites">${SITE_NAMES.map((s) => `<option>${s}</option>`).join('')}</datalist></label></div>
    <label class="f">Address or name<input name="address" required value="${esc(h.address)}" autocomplete="off"></label><div class="two"><label class="f">Postcode<input name="postcode" autocapitalize="characters" autocomplete="off" value="${esc(h.postcode)}"></label><label class="f">Type<select name="type">${TYPES[mode].map((t) => `<option${t === h.type ? ' selected' : ''}>${t}</option>`).join('')}</select></label></div>
    <div class="two">${mode === 'room' ? '' : `<label class="f">Bedrooms<input name="beds" inputmode="numeric" value="${esc(h.beds)}"></label>`}<label class="f">Size in m²<input name="sqm" inputmode="decimal" value="${esc(h.sqm)}"></label>${mode === 'buy' ? `<label class="f">Service charge a month<input name="serviceCharge" inputmode="decimal" value="${esc(h.serviceCharge)}"></label>` : `<label class="f">Available<input type="date" name="available" value="${esc(h.available)}"></label>`}<label class="f">EPC<select name="epc">${opts([...'ABCDEFG'], h.epc, 'Not known', (v) => v)}</select></label></div>
    <fieldset><legend>It has</legend><div class="row wrap">${featuresFor(mode).map(([k, x]) => `<label class="chip"><input type="checkbox" name="features" value="${k}" ${h.features?.includes(k) ? 'checked' : ''}>${x.label}</label>`).join('')}</div></fieldset>
    <label class="f">Photos<input class="vh" type="file" name="photos" accept="image/*" multiple data-change="picked"><span class="btn small">${h.photos?.length ? `${h.photos.length} added, add more` : 'Add photos or screenshots'}</span></label>
    <label class="f">Notes<textarea name="notes">${esc(h.notes)}</textarea></label>`, `<button class="btn pri full">${isNew ? 'Add home' : 'Save changes'}</button>`)}</form>`;
}
export const contactSheet = (h) => { const c = h.contact || {}; return `<form data-form="contact" data-id="${esc(h.id)}">${sheet('Contact', `<label class="f">Name<input name="name" value="${esc(c.name)}" autocomplete="off"></label><label class="f">They are the<select name="role">${['Letting agent', 'Landlord', 'Seller', 'Estate agent', 'Housemate'].map((r) => `<option${r === c.role ? ' selected' : ''}>${r}</option>`).join('')}</select></label><label class="f">Phone<input name="phone" type="tel" value="${esc(c.phone)}" autocomplete="off"></label><label class="f">Email<input name="email" type="email" value="${esc(c.email)}" autocomplete="off"></label>`, '<button class="btn pri full">Save contact</button>')}</form>`; };
export const priceSheet = (h) => `<form data-form="price" data-id="${esc(h.id)}">${sheet('Add or update a price', `<p class="mute">Log what each site shows today. The lowest becomes this home’s price, and drops are marked as reductions.</p><div class="row wrap">${(h.sources || []).filter((s) => safeUrl(s.url)).map((s) => `<a class="chip" href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener">Check ${esc(s.site)}${icon('out')}</a>`).join('')}</div><div class="two"><label class="f">Site<input name="site" list="sites2" required value="${esc(h.sources?.[0]?.site)}"><datalist id="sites2">${SITE_NAMES.map((s) => `<option>${s}</option>`).join('')}</datalist></label><label class="f">Price today<input name="price" inputmode="decimal" required placeholder="£"></label></div><label class="f">Link <input name="url" type="url" placeholder="https:// (optional)"></label>`, '<button class="btn pri full">Save price</button>')}</form>`;
export const confirmSheet = (q, text, act, label, id = '') => sheet(q, `<p>${text}</p>`, `<button class="btn grow" data-act="close">Keep it</button><button class="btn danger grow" data-act="${act}" data-id="${esc(id)}">${label}</button>`);
