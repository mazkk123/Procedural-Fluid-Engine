// Reads a poster photo on the phone itself: QR code first, then text. The picture is never uploaded.
import { toCanvas } from './store.js';
import { parsePoster } from './logic.js';
const once = {};
const script = (src) => (once[src] ||= new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = res; s.onerror = () => { delete once[src]; rej(new Error('The poster reader failed to download. Check your connection and try again.')); }; document.head.append(s); }));
const base = new URL('../vendor/tesseract/', import.meta.url).href;
let worker, report = () => {};

export async function readPoster(file, onProgress) {
  report = onProgress;
  let canvas;
  try { canvas = await toCanvas(file, 1800); } catch { throw new Error('That file couldn’t be opened as a picture.'); }
  const ctx = canvas.getContext('2d', { willReadFrequently: true }), img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  report('Looking for a QR code', 0.05);
  let qr = '';
  try { await script('vendor/jsqr/jsQR.js'); qr = window.jsQR(img.data, img.width, img.height)?.data || ''; } catch { /* text can still be read */ }

  report('Getting the text reader ready', 0.1);
  await script('vendor/tesseract/tesseract.min.js');
  worker ||= await window.Tesseract.createWorker('eng', 1, {
    workerPath: base + 'worker.min.js', corePath: base + 'tesseract-core-simd-lstm.wasm.js', langPath: base.slice(0, -1), workerBlobURL: false,
    logger: (m) => { if (m.status === 'recognizing text') report('Reading the poster', 0.3 + m.progress * 0.7); },
  });
  // Mode 11 finds scattered text, which suits a board better than paragraph layout.
  await worker.setParameters({ tessedit_pageseg_mode: '11' });
  let { data } = await worker.recognize(canvas);
  let found = parsePoster(data.text);
  if (!found.postcode && !found.price && !found.phone) {
    // Boards are often pale text on a strong colour, so try again inverted.
    for (let i = 0; i < img.data.length; i += 4) { const v = 255 - (img.data[i] * 0.3 + img.data[i + 1] * 0.59 + img.data[i + 2] * 0.11); img.data[i] = img.data[i + 1] = img.data[i + 2] = v; }
    ctx.putImageData(img, 0, 0);
    const again = (await worker.recognize(canvas)).data, f2 = parsePoster(again.text);
    if (f2.postcode || f2.price || f2.phone) { data = again; found = f2; }
  }
  return { ...found, qr, text: data.text.replace(/\n{2,}/g, '\n').trim() };
}
