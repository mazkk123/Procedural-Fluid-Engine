// Pure calculations. No DOM and no network, so tests/logic.test.mjs can run them in Node.
import { clamp, median, miles, addDays, daysBetween } from './util.js';

export const has = (h, f) => (h.features || []).includes(f);

/** Monthly mortgage repayment. */
export function mortgage(price, { deposit = 10, rate = 4.75, years = 30 } = {}) {
  const loan = price * (1 - deposit / 100), r = rate / 1200, n = years * 12;
  return r ? (loan * r) / (1 - (1 + r) ** -n) : loan / n;
}

/** What a home costs each month once the extras the advert leaves out are added. */
export function trueCost(h, mort) {
  const lines = [];
  if (h.mode === 'buy') lines.push({ label: 'Mortgage', value: mortgage(h.price, mort), est: true });
  else lines.push({ label: 'Rent', value: h.price });
  if (h.mode === 'room') {
    if (!has(h, 'bills')) lines.push({ label: 'Share of bills and council tax', value: 90, est: true });
  } else {
    if (!has(h, 'bills')) {
      lines.push({ label: 'Energy, water, broadband', value: 130 + 35 * (h.beds || 1), est: true });
      lines.push({ label: 'Council tax', value: h.councilTax ?? 110 + 20 * (h.beds || 1), est: h.councilTax == null });
    }
    if (h.serviceCharge) lines.push({ label: 'Service charge', value: h.serviceCharge });
  }
  return { lines, total: lines.reduce((a, l) => a + l.value, 0), est: lines.some((l) => l.est) };
}

/** The latest fall in price, measured from the highest price seen before it. */
export function reduction(h) {
  const hist = h.history || [];
  if (hist.length < 2) return null;
  const was = Math.max(...hist.slice(0, -1).map((x) => x.price)), now = hist.at(-1).price;
  return now < was ? { was, by: was - now, pct: Math.round(((was - now) / was) * 100), since: hist.at(-1).d } : null;
}

/** Record one site's current price; the home's own price follows the cheapest site. */
export function recordPrice(h, site, price, today, url) {
  const sources = [...(h.sources || [])], i = sources.findIndex((s) => s.site === site);
  const src = { ...(sources[i] || { site }), price, checked: today, ...(url ? { url } : {}) };
  if (i < 0) sources.push(src); else sources[i] = src;
  const best = Math.min(...sources.map((s) => s.price).filter((p) => p > 0));
  const history = [...(h.history || [])];
  if (history.at(-1)?.price !== best) {
    if (history.at(-1)?.d === today && history.length > 1) history.pop();
    history.push({ d: today, price: best });
  }
  return { ...h, sources, price: best, history };
}

export function applyFilters(homes, f, centre) {
  return homes.filter((h) => {
    const d = miles(centre, h);
    return !(f.min && h.price < f.min) && !(f.max && h.price > f.max) && !(f.beds && (h.beds || 0) < f.beds)
      && !(f.radius && d != null && d > f.radius) && !(f.types?.length && !f.types.includes(h.type))
      && !(f.features || []).some((x) => !has(h, x)) && !(f.reduced && !reduction(h))
      && !(f.by && h.available && h.available > f.by) && !(f.term && h.minTerm && h.minTerm > f.term);
  });
}

/** Score 0-100 against the other homes in view, with the reasons, weighted by what the user cares about. */
export function scoreHomes(homes, { anchor, weights, mort }) {
  const costs = homes.map((h) => trueCost(h, mort).total), mid = median(costs);
  const dists = homes.map((h) => miles(anchor, h));
  const space = homes.map((h) => h.sqm ?? null), midSpace = median(space.filter((x) => x != null));
  return new Map(homes.map((h, i) => {
    const parts = [{ key: 'price', label: 'Price', v: mid ? clamp(0.5 + ((mid - costs[i]) / mid) * 1.4) : 0.5 }];
    if (dists[i] != null) parts.push({ key: 'distance', label: 'Distance', v: clamp(1 - dists[i] / 4) });
    parts.push({ key: 'features', label: 'Extras', v: clamp((h.features || []).length / 6) });
    if (space[i] != null && midSpace) parts.push({ key: 'space', label: 'Space', v: clamp(0.5 + ((space[i] - midSpace) / midSpace) * 0.8) });
    let sum = 0, tot = 0;
    for (const p of parts) { const w = weights?.[p.key] ?? 1; sum += p.v * w; tot += w; }
    return [h.id, { total: Math.round((tot ? sum / tot : 0.5) * 100), parts, cost: costs[i], vsMid: mid ? costs[i] - mid : 0, dist: dists[i] }];
  }));
}

/** Short reasons for a recommendation, strongest first. */
export function reasons(h, s, anchorLabel) {
  const out = [];
  if (s.vsMid < -10) out.push(`£${Math.round(-s.vsMid).toLocaleString('en-GB')} a month cheaper than the middle of this list`);
  if (s.dist != null && s.dist < 1.2) out.push(`${s.dist.toFixed(1)} miles from ${anchorLabel}`);
  const cut = reduction(h); if (cut) out.push(`price cut by ${cut.pct}%`);
  if (has(h, 'bills')) out.push('bills included');
  if ((h.features || []).length >= 5) out.push(`${h.features.length} of the extras people ask for`);
  return out.slice(0, 3);
}

/* ---- Deposit rules for England (Tenant Fees Act 2019) ---- */
export function depositRules(monthly) {
  const weekly = (monthly * 12) / 52, cap = (n) => Math.floor(weekly * n * 100) / 100, weeks = monthly * 12 >= 50000 ? 6 : 5;
  return { weekly, holdingMax: cap(1), weeks, depositMax: cap(weeks) };
}
export const holdingDeadline = (paid) => addDays(paid, 15);
export const protectDeadline = (paid) => addDays(paid, 30);
export const dueText = (deadline, today) => { const n = daysBetween(today, deadline); return n > 1 ? `${n} days left` : n === 1 ? '1 day left' : n === 0 ? 'due today' : `${-n} day${n === -1 ? '' : 's'} ago`; };

/* ---- Reading a To Let / For Sale board ---- */
const WORDS = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6 };
const toDigit = (c) => ({ O: '0', Q: '0', I: '1', L: '1', S: '5' }[c] || c);

const AREAS = new Set('AB AL B BA BB BD BH BL BN BR BS BT CA CB CF CH CM CO CR CT CV CW DA DD DE DG DH DL DN DT DY E EC EH EN EX FK FY G GL GU GY HA HD HG HP HR HS HU HX IG IM IP IV JE KA KT KW KY L LA LD LE LL LN LS LU M ME MK ML N NE NG NN NP NR NW OL OX PA PE PH PL PO PR RG RH RM S SA SE SG SK SL SM SN SO SP SR SS ST SW SY TA TD TF TN TQ TR TS TW UB W WA WC WD WF WN WR WS WV YO ZE'.split(' '));

export function findPostcode(text) {
  const t = text.toUpperCase();
  for (const m of t.matchAll(/\b([A-Z0-9]{2,4}) ?([0-9OILS])([ABD-HJLNP-UW-Z]{2})\b/g)) {
    // At least one real digit, so ordinary capitalised words are not read as postcodes.
    if (!/[0-9]/.test(m[0])) continue;
    // Camera text mixes up 0/O and 1/I/L, so try each way of splitting area from district.
    for (const n of [2, 1]) {
      const area = m[1].slice(0, n), d = m[1].slice(n);
      if (!AREAS.has(area) || !d || d.length > 2) continue;
      const district = toDigit(d[0]) + (d[1] ? (/[IO]/.test(d[1]) ? toDigit(d[1]) : d[1]) : '');
      if (/^[0-9][0-9A-Z]?$/.test(district)) return `${area}${district} ${toDigit(m[2])}${m[3]}`;
    }
  }
  return '';
}

export function parsePoster(raw) {
  const text = raw.replace(/[|]/g, ' ').replace(/[ \t]+/g, ' '), low = text.toLowerCase();
  const out = { postcode: findPostcode(text), price: null, weekly: false, beds: null, phone: '', url: '', email: '', mode: null };
  const prices = [...text.matchAll(/£ ?(\d[\d,]*(?:\.\d{2})?) ?(pcm|p\.c\.m|pw|p\.w|p\/w|(?:per|a) week|weekly)?/gi)]
    .map((m) => ({ v: parseFloat(m[1].replace(/,/g, '')), weekly: /w/i.test(m[2] || '') })).filter((p) => p.v >= 50);
  if (prices[0]) { out.weekly = prices[0].weekly; out.price = out.weekly ? Math.round((prices[0].v * 52) / 12) : prices[0].v; }
  const bed = low.match(/\b(\d|one|two|three|four|five|six)[ -]*(?:double |single )?bed/);
  if (bed) out.beds = WORDS[bed[1]] || Number(bed[1]);
  else if (/\bstudio\b/.test(low)) out.beds = 1;
  const phone = text.match(/(?:\+44 ?(?:\(0\) ?)?|\b0)\d(?:[ -]?\d){8,9}\b/);
  if (phone) out.phone = phone[0].trim();
  out.email = (low.match(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/) || [''])[0];
  out.url = (low.replace(out.email, '').match(/(?:https?:\/\/)?(?:www\.)?[a-z0-9-]+\.(?:co\.uk|com|org|net|london|uk)(?:\/[^\s]*)?/) || [''])[0];
  if (/for sale|guide price|offers (?:over|in)|freehold|leasehold/.test(low) || out.price > 20000) out.mode = 'buy';
  else if (/room (?:to|for|available)|spare room|house ?share|flat ?share|(?:double|single) room/.test(low)) out.mode = 'room';
  else if (/\blet\b|to rent|for rent|pcm/.test(low)) out.mode = 'rent';
  return out;
}
