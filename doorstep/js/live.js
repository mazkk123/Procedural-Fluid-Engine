// Real, open data sources, plus hand-off links into the big listing sites.
import { kvGet, kvSet } from './store.js';
import { miles } from './util.js';
import { findPostcode } from './logic.js';

const getJson = async (url, opt = {}) => {
  const r = await fetch(url, { ...opt, signal: AbortSignal.timeout(opt.ms || 12000) });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
};
const cached = async (key, days, fn) => {
  const hit = await kvGet('cache:' + key).catch(() => null);
  if (hit && Date.now() - hit.t < days * 864e5) return hit.v;
  const v = await fn(); kvSet('cache:' + key, { t: Date.now(), v }).catch(() => {}); return v;
};

/* ---- Location: postcodes.io (Ordnance Survey and ONS open data) ---- */
const PC = 'https://api.postcodes.io/';
export async function geocode(q) {
  const s = q.trim(); if (!s) return null;
  const full = findPostcode(s);
  if (full) { const r = (await getJson(PC + 'postcodes/' + encodeURIComponent(full)))?.result; if (r?.latitude != null) return { lat: r.latitude, lng: r.longitude, label: r.postcode, postcode: r.postcode, town: r.admin_district }; }
  if (/^[a-z]{1,2}\d[a-z\d]?$/i.test(s)) { const r = (await getJson(PC + 'outcodes/' + encodeURIComponent(s)))?.result; if (r?.latitude != null) return { lat: r.latitude, lng: r.longitude, label: r.outcode, postcode: r.outcode, town: r.admin_district?.[0] }; }
  const list = (await getJson(PC + 'places?limit=20&q=' + encodeURIComponent(s)))?.result || [];
  const rank = { City: 0, Town: 1, 'Suburban Area': 2, Village: 3 };
  const p = list.sort((a, b) => (b.name_1.toLowerCase() === s.toLowerCase()) - (a.name_1.toLowerCase() === s.toLowerCase()) || (rank[a.local_type] ?? 9) - (rank[b.local_type] ?? 9))[0];
  return p ? { lat: p.latitude, lng: p.longitude, label: p.name_1, postcode: p.outcode, town: p.name_1 } : null;
}
export async function reverse(lat, lng) {
  const r = (await getJson(`${PC}postcodes?lat=${lat}&lon=${lng}&limit=1&radius=2000&widesearch=true`))?.result?.[0];
  return r ? { lat, lng, label: r.postcode, postcode: r.postcode, town: r.admin_district } : null;
}
export const locate = () => new Promise((res, rej) => {
  if (!navigator.geolocation) return rej(new Error('Location isn’t available in this browser.'));
  navigator.geolocation.getCurrentPosition((p) => res({ lat: p.coords.latitude, lng: p.coords.longitude }),
    (e) => rej(new Error(e.code === 1 ? 'Location is turned off for this site. Allow it in Settings, Privacy, Location Services, Safari Websites, or type a postcode.' : 'Couldn’t get your location. Type a postcode instead.')),
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
});

/* ---- What's nearby: OpenStreetMap ---- */
const kind = (t) => t.railway ? 'station' : t.highway === 'bus_stop' ? 'bus' : t.shop ? 'supermarket' : t.leisure === 'park' ? 'park' : t.leisure === 'fitness_centre' ? 'gym'
  : t.amenity === 'school' ? 'school' : /doctors|pharmacy/.test(t.amenity) ? 'health' : /cafe|restaurant/.test(t.amenity) ? 'food' : null;
const OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter'];
export function amenities(h) {
  return cached(`amen:${h.lat.toFixed(4)},${h.lng.toFixed(4)}`, 30, async () => {
    const a = (m) => `(around:${m},${h.lat.toFixed(5)},${h.lng.toFixed(5)})`;
    const q = `[out:json][timeout:10];(nwr${a(2500)}[railway~"^(station|tram_stop)$"];node${a(700)}[highway=bus_stop];nwr${a(2000)}[shop=supermarket];nwr${a(1500)}[leisure=park][name];nwr${a(2500)}[leisure=fitness_centre];nwr${a(2000)}[amenity=school][name];nwr${a(2000)}[amenity~"^(doctors|pharmacy)$"];nwr${a(900)}[amenity~"^(cafe|restaurant)$"][name];);out center tags 600;`;
    let d, err;
    for (const u of OVERPASS) { try { d = await getJson(u, { method: 'POST', body: new URLSearchParams({ data: q }), ms: 12000 }); if (d) break; } catch (e) { err = e; } }
    if (!d) return photonAmenities(h, err);
    const best = {};
    for (const e of d.elements) {
      const k = kind(e.tags || {}), p = { lat: e.lat ?? e.center?.lat, lng: e.lon ?? e.center?.lon }; if (!k || p.lat == null) continue;
      const m = miles(h, p), b = (best[k] ||= { n: 0, m: 99 }); b.n++;
      if (m < b.m) Object.assign(b, p, { m, name: e.tags.name || '' });
    }
    return best;
  });
}

// The Overpass servers are often busy. Photon is a second OpenStreetMap service that finds the nearest of one kind at a time.
const PHOTON = { station: ['railway:station', 'railway:tram_stop'], bus: ['highway:bus_stop'], supermarket: ['shop:supermarket'], park: ['leisure:park'], gym: ['leisure:fitness_centre'], school: ['amenity:school'], health: ['amenity:doctors', 'amenity:pharmacy'], food: ['amenity:cafe', 'amenity:restaurant'] };
async function photonAmenities(h, err) {
  const best = {};
  await Promise.allSettled(Object.entries(PHOTON).map(async ([k, tags]) => {
    const q = new URLSearchParams({ lat: h.lat.toFixed(5), lon: h.lng.toFixed(5), radius: 2.5, limit: 5 }); tags.forEach((t) => q.append('osm_tag', t));
    for (const f of (await getJson('https://photon.komoot.io/reverse?' + q)).features || []) {
      const p = { lat: f.geometry.coordinates[1], lng: f.geometry.coordinates[0] }, m = miles(h, p);
      if (m < 1.6 && !(best[k]?.m <= m)) best[k] = { ...p, m, name: f.properties.name || '' };
    }
  }));
  if (!Object.keys(best).length) throw err || new Error('no data');
  return best;
}

/* ---- Sold prices: HM Land Registry Price Paid Data (England and Wales) ---- */
export function soldPrices(postcode) {
  return cached('sold:' + postcode, 14, async () => {
    const d = await getJson(`https://landregistry.data.gov.uk/data/ppi/transaction-record.json?propertyAddress.postcode=${encodeURIComponent(postcode)}&_pageSize=50&_sort=-transactionDate`, { ms: 20000 });
    return (d?.result?.items || []).map((x) => ({ price: x.pricePaid, date: new Date(x.transactionDate).getTime(), addr: [x.propertyAddress?.saon, x.propertyAddress?.paon, x.propertyAddress?.street].filter(Boolean).join(' ') }))
      .filter((x) => x.price && x.date).sort((a, b) => b.date - a.date);
  });
}

/* ---- Listing sites. None offers a public feed, so filters are carried into their own search pages. ---- */
const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v != null && v !== '' && v !== false)).toString();
export function siteSearches(c, mode, f) {
  const q = c.postcode || c.label, out = (q || '').split(' ')[0], rent = mode !== 'buy';
  const all = {
    SpareRoom: { modes: ['room'], url: 'https://www.spareroom.co.uk/flatshare/search.pl?' + qs({ action: 'search', flatshare_type: 'offered', location_type: 'area', search: q, miles_from_max: f.radius, min_rent: f.min, max_rent: f.max, per: 'pcm' }) },
    Rightmove: { modes: ['rent', 'buy'], url: `https://www.rightmove.co.uk/property-${rent ? 'to-rent' : 'for-sale'}/search.html?` + qs({ searchLocation: q, useLocationIdentifier: 'false', locationIdentifier: '', [rent ? 'rent' : 'buy']: rent ? 'To rent' : 'For sale' }) },
    Zoopla: { modes: ['rent', 'buy'], url: `https://www.zoopla.co.uk/${rent ? 'to-rent' : 'for-sale'}/property/?` + qs({ q, price_min: f.min, price_max: f.max, price_frequency: rent ? 'per_month' : '', beds_min: f.beds, radius: f.radius }) },
    OpenRent: { modes: ['room', 'rent'], url: 'https://www.openrent.co.uk/properties-to-rent/?' + qs({ term: q, prices_min: f.min, prices_max: f.max, bedrooms_min: mode === 'room' ? '' : f.beds }) },
    OnTheMarket: { modes: ['rent', 'buy'], url: `https://www.onthemarket.com/${rent ? 'to-rent' : 'for-sale'}/property/${encodeURIComponent(out.toLowerCase())}/?` + qs({ 'min-price': f.min, 'max-price': f.max, 'min-bedrooms': f.beds, radius: f.radius }) },
    Gumtree: { modes: ['room', 'rent'], url: 'https://www.gumtree.com/search?' + qs({ search_category: mode === 'room' ? 'property-to-share' : 'property-to-rent', search_location: q, min_price: f.min, max_price: f.max }) },
  };
  return Object.entries(all).filter(([, v]) => v.modes.includes(mode)).map(([name, v]) => ({ name, url: v.url }));
}
export const SITE_NAMES = ['SpareRoom', 'Rightmove', 'Zoopla', 'OpenRent', 'OnTheMarket', 'Gumtree'];
export function siteFromUrl(u) {
  try { const host = new URL(u).hostname.replace(/^www\./, ''); return SITE_NAMES.find((n) => host === n.toLowerCase() + '.co.uk' || host === n.toLowerCase() + '.com') || host; } catch { return ''; }
}

/* ---- Google Maps (these work without a key) ---- */
const g = (p) => `${p.lat},${p.lng}`;
const where = (h) => (h.sample || !h.address ? g(h) : [h.address, h.postcode].filter(Boolean).join(', '));
export const gEmbed = (h) => `https://www.google.com/maps?${qs({ q: where(h), z: 15, output: 'embed' })}`;
export const gOpen = (h) => `https://www.google.com/maps/search/?${qs({ api: 1, query: where(h) })}`;
export const gDirections = (from, to, mode = 'transit') => `https://www.google.com/maps/dir/?${qs({ api: 1, origin: from ? where(from) : '', destination: where(to), travelmode: mode })}`;
export const gStreet = (h) => `https://www.google.com/maps/@?${qs({ api: 1, map_action: 'pano', viewpoint: g(h) })}`;
