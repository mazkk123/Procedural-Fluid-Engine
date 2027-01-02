// Network first, so updates show straight away; the last copy is used when offline.
const CACHE = 'doorstep-v1';
self.addEventListener('install', (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['./', 'css/app.css', 'vendor/leaflet/leaflet.css', 'vendor/leaflet/leaflet.js', ...['app', 'data', 'live', 'logic', 'map', 'scan', 'store', 'util'].map((f) => `js/${f}.js`)])).then(() => self.skipWaiting())));
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith('doorstep-') && k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  // The large libraries never change under the same name, so serve them from the cache.
  const keep = u.pathname.includes('/vendor/');
  e.respondWith((async () => {
    const c = await caches.open(CACHE), hit = await c.match(e.request, { ignoreSearch: true });
    if (keep && hit) return hit;
    try { const r = await fetch(e.request); if (r.ok) e.waitUntil(c.put(e.request, r.clone())); return r; } catch (err) { if (hit) return hit; throw err; }
  })());
});
