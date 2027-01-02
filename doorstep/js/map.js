// Price-pin map. Uses Google Maps when the user has added their own key, otherwise OpenStreetMap through Leaflet.
import { esc } from './util.js';
const script = (src) => new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = res; s.onerror = () => rej(new Error('Map failed to load')); document.head.append(s); });
let leaflet, google_;

export async function drawMap(el, { centre, pins, key, onPick }) {
  if (key) { try { return await googleMap(el, centre, pins, key, onPick); } catch (e) { console.warn(e); } }
  leaflet ||= script('vendor/leaflet/leaflet.js').catch((e) => { leaflet = null; throw e; });
  await leaflet; if (!el.isConnected) return;
  const L = window.L, map = L.map(el, { zoomControl: false }).setView([centre.lat, centre.lng], 13);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
  L.circleMarker([centre.lat, centre.lng], { radius: 8, color: '#fff', weight: 3, fillColor: '#1f3fd6', fillOpacity: 1 }).addTo(map);
  for (const p of pins) {
    const m = L.marker([p.lat, p.lng], { title: p.title, alt: p.title, icon: L.divIcon({ className: '', iconSize: [0, 0], html: `<span class="pin${p.top ? ' top' : ''}">${esc(p.text)}</span>` }) }).addTo(map);
    m.on('click', () => { el.querySelectorAll('.pin.on').forEach((x) => x.classList.remove('on')); m.getElement().firstChild.classList.add('on'); onPick(p.id); });
  }
  if (pins.length) map.fitBounds(L.latLngBounds([...pins.map((p) => [p.lat, p.lng]), [centre.lat, centre.lng]]), { padding: [44, 44], maxZoom: 15 });
}

async function googleMap(el, centre, pins, key, onPick) {
  google_ ||= new Promise((res, rej) => {
    window.__gmapsReady = res; window.gm_authFailure = () => { el.innerHTML = '<p class="mapmsg">Google rejected that Maps key. Check it in More, or remove it to use the standard map.</p>'; };
    script(`https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}&callback=__gmapsReady&loading=async`).catch(rej);
  }).catch((e) => { google_ = null; throw e; });
  await google_; if (!el.isConnected) return;
  const G = window.google.maps, map = new G.Map(el, { center: centre, zoom: 13, disableDefaultUI: true, clickableIcons: false, gestureHandling: 'greedy' });
  class Pin extends G.OverlayView {
    constructor(p) { super(); this.p = p; this.setMap(map); }
    onAdd() {
      const b = (this.el = document.createElement('button')); b.className = 'pin' + (this.p.top ? ' top' : ''); b.textContent = this.p.text; b.title = this.p.title;
      b.onclick = () => { el.querySelectorAll('.pin.on').forEach((x) => x.classList.remove('on')); b.classList.add('on'); onPick(this.p.id); };
      this.getPanes().overlayMouseTarget.append(b);
    }
    draw() { const q = this.getProjection().fromLatLngToDivPixel(new G.LatLng(this.p.lat, this.p.lng)); this.el.style.left = q.x + 'px'; this.el.style.top = q.y + 'px'; }
    onRemove() { this.el.remove(); }
  }
  const box = new G.LatLngBounds(); box.extend(centre);
  for (const p of pins) { new Pin(p); box.extend({ lat: p.lat, lng: p.lng }); }
  if (pins.length) map.fitBounds(box, 44);
}
