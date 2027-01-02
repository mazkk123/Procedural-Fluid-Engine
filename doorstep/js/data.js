// Everything that describes the domain: modes, features, buying/renting steps, documents, sample homes.
export const MODES = { room: 'Rooms', rent: 'Rent', buy: 'Buy' };

export const FEATURES = {
  bills: { label: 'Bills included', modes: ['room', 'rent'] },
  furnished: { label: 'Furnished', modes: ['room', 'rent'] },
  ensuite: { label: 'En-suite', modes: ['room'] },
  couples: { label: 'Couples welcome', modes: ['room'] },
  nolandlord: { label: 'No live-in landlord', modes: ['room'] },
  students: { label: 'Students welcome', modes: ['room', 'rent'] },
  pets: { label: 'Pets considered', modes: ['room', 'rent'] },
  parking: { label: 'Parking', modes: ['room', 'rent', 'buy'] },
  garden: { label: 'Garden', modes: ['room', 'rent', 'buy'] },
  freehold: { label: 'Freehold', modes: ['buy'] },
  chainfree: { label: 'Chain free', modes: ['buy'] },
  newbuild: { label: 'New build', modes: ['buy'] },
  broadband: { label: 'Fast broadband', modes: ['room', 'rent', 'buy'] },
};
export const featuresFor = (mode) => Object.entries(FEATURES).filter(([, f]) => f.modes.includes(mode));

export const TYPES = { room: ['Double room', 'Single room', 'Studio'], rent: ['Flat', 'Terraced', 'Semi-detached', 'Detached', 'Studio'], buy: ['Flat', 'Terraced', 'Semi-detached', 'Detached', 'Bungalow'] };
export const PRICE_STEPS = {
  room: [300, 400, 500, 600, 700, 800, 900, 1000, 1250, 1500],
  rent: [500, 750, 1000, 1250, 1500, 1750, 2000, 2500, 3000, 4000],
  buy: [100000, 150000, 200000, 250000, 300000, 400000, 500000, 600000, 750000, 1000000],
};

export const AMENITIES = [
  ['station', 'Train, tram or tube'], ['bus', 'Bus stop'], ['supermarket', 'Supermarket'], ['park', 'Park'],
  ['gym', 'Gym'], ['school', 'School'], ['health', 'GP or pharmacy'], ['food', 'Café or restaurant'],
];

const letSteps = [
  { key: 'contact', title: 'Contact the lister', tip: 'Ask what is included, who holds the deposit and when you can view.' },
  { key: 'booked', title: 'Viewing booked', viewing: true },
  { key: 'viewed', title: 'I’ve been to the viewing', visit: true },
  { key: 'offer', title: 'Offer made', amount: 'Rent offered per month', tip: 'In England, landlords and agents can’t invite or accept offers above the advertised rent.' },
  { key: 'holding', title: 'Holding deposit paid', amount: 'Amount paid', optional: true, holding: true },
  { key: 'refs', title: 'References and right to rent', tip: 'Your employer, previous landlord and credit file may be checked. You don’t pay for this in England.' },
  { key: 'signed', title: 'Agreement signed', tip: 'Read it first. Check the rent, deposit, notice terms and who does repairs.' },
  { key: 'deposit', title: 'Tenancy deposit paid', amount: 'Amount paid', deposit: true },
  { key: 'movein', title: 'Moved in', tip: 'Photograph every room and the meters on day one, and agree the inventory.' },
];
const buySteps = [
  { key: 'mip', title: 'Mortgage in principle', amount: 'Amount agreed', notPaid: true, optional: true, tip: 'Most agents ask for this before they take an offer seriously. Cash buyers can skip it.' },
  { key: 'booked', title: 'Viewing booked', viewing: true },
  { key: 'viewed', title: 'I’ve been to the viewing', visit: true },
  { key: 'offer', title: 'Offer made', amount: 'Offer', notPaid: true, tip: 'Offers are not binding in England and Wales until you exchange contracts.' },
  { key: 'accepted', title: 'Offer accepted', amount: 'Agreed price', notPaid: true, tip: 'Ask for the listing to be taken off the market.' },
  { key: 'holding', title: 'Reservation fee paid', amount: 'Amount paid', optional: true, tip: 'Usually only for new builds. Get the refund terms in writing.' },
  { key: 'solicitor', title: 'Solicitor and mortgage applied', amount: 'Fees paid', tip: 'Compare at least three conveyancing quotes.' },
  { key: 'survey', title: 'Survey and searches back', amount: 'Cost', tip: 'If the survey finds problems you can renegotiate.' },
  { key: 'exchange', title: 'Contracts exchanged', amount: 'Deposit paid', tip: 'You are now legally committed. You usually need buildings insurance from today.' },
  { key: 'movein', title: 'Completed', tip: 'Collect the keys and read the meters. Your solicitor files any stamp duty return.' },
];
export const stepsFor = (mode) => (mode === 'buy' ? buySteps : letSteps);

const letDocs = ['Passport or other photo ID', 'Right to rent evidence or share code', 'Last 3 months’ payslips', 'Last 3 months’ bank statements', 'Employer reference', 'Previous landlord reference', 'Proof of current address', 'Guarantor details (if asked)', 'Student status letter (if studying)'];
const buyDocs = ['Passport or driving licence', 'Proof of address', 'Mortgage in principle', 'Last 3 months’ payslips', 'Last 3 months’ bank statements', 'P60 or 2 years’ accounts', 'Proof of where the deposit came from', 'Gifted deposit letter (if family helped)', 'Solicitor’s details', 'Buildings insurance from exchange'];
export const docsFor = (mode) => (mode === 'buy' ? buyDocs : letDocs);
export const receiveFor = (mode) => (mode === 'buy'
  ? ['EPC', 'Title register and plan', 'Property information form (TA6)', 'Lease and service charge accounts (leasehold)']
  : ['Written tenancy agreement', 'Deposit scheme details', 'Gas safety record', 'Electrical safety report', 'EPC', 'Inventory with photos']);

export const VIEW_CHECKS = ['No damp or mould', 'Good water pressure', 'Phone signal works', 'Heating works', 'Windows and locks shut', 'Quiet enough', 'Enough storage and sockets', 'Looks like the advert'];

/* ---------- Sample homes: invented, seeded from the search centre, always labelled as samples ---------- */
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const STREETS = ['Alder Road', 'Maple Street', 'Station View', 'Canal Walk', 'Hawthorn Avenue', 'Mill Lane', 'Orchard Close', 'Victoria Terrace', 'Chapel Street', 'Elm Grove', 'Park Crescent', 'Foundry Yard'];
const SITES = { room: ['SpareRoom', 'OpenRent', 'Gumtree'], rent: ['Rightmove', 'Zoopla', 'OpenRent'], buy: ['Rightmove', 'Zoopla', 'OnTheMarket'] };

export function sampleHomes(centre, mode, today) {
  const r = rng(Math.round(centre.lat * 500) * 7919 + Math.round(centre.lng * 500) * 104729 + mode.charCodeAt(1));
  const pick = (a) => a[Math.floor(r() * a.length)];
  const nearLondon = Math.hypot(centre.lat - 51.507, (centre.lng + 0.128) * 0.62) < 0.25;
  return Array.from({ length: 12 }, (_, i) => {
    const ang = r() * 6.283, dist = 0.2 + r() * 2.6;
    const type = pick(TYPES[mode]);
    const beds = mode === 'room' || type === 'Studio' ? 1 : 1 + Math.floor(r() * 4);
    const base = mode === 'room' ? 430 + r() * 330 : mode === 'rent' ? 560 + beds * 260 + r() * 330 : 95000 + beds * 62000 + r() * 90000;
    const round = mode === 'buy' ? 5000 : 25;
    const price = Math.round(base * (nearLondon ? 1.75 : 1) / round) * round;
    const reduced = r() < 0.35;
    const was = price + Math.ceil(price * (0.04 + r() * 0.05) / round) * round;
    const sites = SITES[mode].slice(0, 1 + Math.floor(r() * 3));
    return {
      id: `sample-${mode}-${centre.lat.toFixed(3)}_${centre.lng.toFixed(3)}-${i}`, sample: true, mode, type, beds,
      baths: 1 + (beds > 2 && r() > 0.5 ? 1 : 0), sqm: mode === 'room' ? Math.round(9 + r() * 11) : Math.round(28 + beds * 17 + r() * 15),
      address: STREETS[i], postcode: '', lat: centre.lat + (dist / 69) * Math.cos(ang), lng: centre.lng + (dist / (69 * Math.cos(centre.lat * Math.PI / 180))) * Math.sin(ang),
      price, features: featuresFor(mode).filter(() => r() < 0.45).map(([k]) => k), epc: pick(['B', 'C', 'C', 'D', 'E']),
      available: mode === 'buy' ? '' : shift(today, Math.floor(r() * 50)), minTerm: mode === 'buy' ? null : pick([1, 3, 6, 12]),
      sources: sites.map((site, k) => ({ site, url: '', price: k === 0 ? price : price + Math.floor(r() * 3) * round })),
      history: reduced ? [{ d: shift(today, -30), price: was }, { d: shift(today, -4), price }] : [{ d: shift(today, -12), price }],
      contact: {}, photos: [], art: Math.floor(r() * 1e6),
    };
  });
}
function shift(iso, n) { const d = new Date(iso + 'T12:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }

/** Line-drawn stand-ins for photos, so a sample is never mistaken for a real property. */
export function art(seed, scene) {
  const s = Number(seed) || 1, walls = ['#b5533c', '#c98b5e', '#8d99a6', '#d9c7a3', '#6f8f7f', '#a65e6e'], skies = ['#bcd7ee', '#f3d9b8', '#cfe3d8', '#d9d6ee'];
  const w = walls[s % 6], sky = skies[s % 4], door = ['#1f3fd6', '#1d3b2f', '#c22f2f', '#26262b'][(s >> 3) % 4], n = 2 + (s % 2);
  let b = '';
  if (scene === 0) {
    const win = (x, y) => `<rect x="${x}" y="${y}" width="44" height="46" fill="#fff"/><rect x="${x + 4}" y="${y + 4}" width="36" height="38" fill="#3f5873"/><path d="M${x + 22} ${y}v46" stroke="#fff" stroke-width="3"/>`;
    b = `<rect width="400" height="260" fill="${sky}"/><circle cx="${60 + (s % 280)}" cy="52" r="20" fill="#fff" opacity=".65"/><rect y="222" width="400" height="38" fill="#7d8a80"/>`;
    for (let i = 0; i < n; i++) {
      const x = 200 - n * 62 + i * 124;
      b += `<path d="M${x} 92l62-44 62 44z" fill="#3b424d"/><rect x="${x}" y="92" width="124" height="132" fill="${i % 2 ? w : walls[(s + 1) % 6]}"/>${win(x + 12, 106)}${win(x + 68, 106)}${win(x + 12, 168)}<rect x="${x + 74}" y="166" width="32" height="58" fill="${door}"/><circle cx="${x + 100}" cy="196" r="2" fill="#ffd23f"/>`;
    }
  } else if (scene === 1) {
    b = `<rect width="400" height="260" fill="#eee9df"/><rect y="196" width="400" height="64" fill="#b98f65"/><rect x="40" y="36" width="96" height="96" fill="#fff"/><rect x="46" y="42" width="84" height="84" fill="${sky}"/><path d="M88 42v84M46 84h84" stroke="#fff" stroke-width="4"/><rect x="160" y="136" width="190" height="52" rx="12" fill="${door}"/><rect x="148" y="156" width="214" height="44" rx="12" fill="${door}" opacity=".85"/><rect x="206" y="44" width="64" height="48" fill="#fff" stroke="#3b424d" stroke-width="3"/><path d="M212 86l18-24 14 14 8-8 12 18z" fill="${w}"/><ellipse cx="240" cy="226" rx="120" ry="14" fill="${w}" opacity=".5"/><path d="M60 200v-34" stroke="#6b4a2e" stroke-width="5"/><circle cx="60" cy="156" r="20" fill="#5e8a63"/>`;
  } else {
    b = `<rect width="400" height="260" fill="#e3e9ec"/><rect y="204" width="400" height="56" fill="#8a7a6b"/><rect x="250" y="40" width="90" height="84" fill="#fff"/><rect x="256" y="46" width="78" height="72" fill="${sky}"/><rect x="56" y="104" width="150" height="60" rx="8" fill="#6b4a2e"/><rect x="48" y="150" width="200" height="48" rx="8" fill="#fff"/><rect x="98" y="150" width="150" height="48" rx="8" fill="${w}"/><rect x="60" y="138" width="46" height="22" rx="8" fill="#fff" stroke="#d5d9dd"/><rect x="280" y="160" width="56" height="44" fill="#6b4a2e"/><path d="M308 160v-22" stroke="#3b424d" stroke-width="3"/><path d="M292 140l6-20h20l6 20z" fill="#ffd23f"/>`;
  }
  return `<svg viewBox="0 0 400 260" preserveAspectRatio="xMidYMid slice" role="img" aria-label="Illustration, not a photo">${b}</svg>`;
}
