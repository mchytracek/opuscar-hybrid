// hybrid.js: bringt ComfyUI-Material in einen Opuscar-Film. tools/new_film.py kopiert die Datei in jeden Film.
//
//   import { load, paper, rng } from './hybrid.js';
//   const H = await load();                       // liest gen/manifest.json, lädt alle Bilder
//   H.plate(g, 'kueste', [0, 0, 1920, 1080], { zoom: 1.1, focus: [.4, .5], tone });
//   H.figure(g, 'turm', { x: 900, y: 1000, h: 820, rot: .02, rim: 10, shadow: 18, tone });
//   await H.clip(g, 'wellen', t, [200, 180, 960, 540], { step: 12, loop: 'pendel', tone });   // render(t) muss dann async sein
//
// Alles hängt nur von den Argumenten ab: Dieselbe Zeit ergibt immer dasselbe Bild.
//
// tone = { map: ['#0e1b2e', '#c8553d', '#f3e9d2'],   Tiefen → Mitten → Lichter
//          mix: .8,                                   0 = Originalfarben, 1 = ganz umgefärbt
//          contrast: 1.1,
//          dots: { cell: 7, amount: .5, angle: .4 } } Druckraster
// Mit einem gemeinsamen tone sehen Bilder aus verschiedenen Modellen und der gezeichnete Teil nach einem Film aus.

const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mk = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; };
const rgb = h => { const n = parseInt(h.slice(1), 16); return [n >> 16, n >> 8 & 255, n & 255]; };

export function rng(seed) {            // mulberry32
  let a = seed >>> 0;
  return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

function lut(map) {
  const c = map.map(rgb), out = new Uint8ClampedArray(768);
  for (let i = 0; i < 256; i++) {
    const p = i / 255 * (c.length - 1), k = Math.min(c.length - 2, Math.floor(p)), f = p - k;
    for (let j = 0; j < 3; j++) out[i * 3 + j] = c[k][j] + (c[k + 1][j] - c[k][j]) * f;
  }
  return out;
}

export function applyTone(canvas, tone) {
  const g = canvas.getContext('2d', { willReadFrequently: true }), W = canvas.width, H = canvas.height;
  const im = g.getImageData(0, 0, W, H), d = im.data;
  const map = tone.map ? lut(tone.map) : null, mix = tone.mix ?? 1, con = tone.contrast ?? 1;
  const dots = tone.dots, cell = dots?.cell ?? 7, amt = dots?.amount ?? .5, an = dots?.angle ?? .4;
  const ca = Math.cos(an) * Math.PI * 2 / cell, sa = Math.sin(an) * Math.PI * 2 / cell;
  for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i += 4) {
    if (!d[i + 3]) continue;
    let l = (d[i] * .299 + d[i + 1] * .587 + d[i + 2] * .114) / 255;
    l = clamp((l - .5) * con + .5);
    if (dots) {                                        // Rasterpunkt: Schwelle aus zwei gekreuzten Wellen
      const s = (Math.cos(x * ca + y * sa) + Math.cos(y * ca - x * sa)) * .25 + .5;
      l = l * (1 - amt) + clamp((l - s) * 4 + .5) * amt;
    }
    const k = Math.round(l * 255) * 3;
    if (map) for (let j = 0; j < 3; j++) d[i + j] += (map[k + j] - d[i + j]) * mix;
    else { const q = l * 255; for (let j = 0; j < 3; j++) d[i + j] += (q - d[i + j]) * mix; }
  }
  g.putImageData(im, 0, 0);
  return canvas;
}

// Papierbogen mit Faser und Korn (einmal zeichnen, dann wiederverwenden)
export function paper(w, h, color, seed = 1, grain = 9) {
  const c = mk(w, h), g = c.getContext('2d'), r = rng(seed);
  g.fillStyle = color; g.fillRect(0, 0, c.width, c.height);
  g.lineWidth = .8;
  for (let i = 0; i < w * h / 2600; i++) {
    const x = r() * w, y = r() * h, a = r() * 6.28, L = 6 + r() * 26;
    g.strokeStyle = r() < .5 ? 'rgba(255,255,255,.07)' : 'rgba(0,0,0,.05)';
    g.beginPath(); g.moveTo(x, y); g.quadraticCurveTo(x + Math.cos(a) * L * .5 + r() * 6 - 3, y + Math.sin(a) * L * .5 + r() * 6 - 3, x + Math.cos(a) * L, y + Math.sin(a) * L); g.stroke();
  }
  const im = g.getImageData(0, 0, c.width, c.height), d = im.data;
  for (let i = 0; i < d.length; i += 4) { const n = (r() - .5) * grain; d[i] += n; d[i + 1] += n; d[i + 2] += n; }
  g.putImageData(im, 0, 0);
  return c;
}

class Hybrid {
  constructor(base, manifest) { this.base = base; this.m = manifest; this.src = new Map(); this.cache = new Map(); this.frames = new Map(); }

  info(id) {
    const a = this.m[id];
    if (!a) throw new Error(`Asset "${id}" fehlt in gen/manifest.json: in film.json eintragen und tools/gen.py laufen lassen`);
    return a;
  }

  get draft() { return Object.values(this.m).some(a => a.draft); }

  async preload() {
    await Promise.all(Object.entries(this.m).filter(([, a]) => a.kind === 'plate' || a.kind === 'figure').map(async ([id, a]) => {
      const im = new Image(); im.src = `${this.base}${a.src}?v=${a.fp}`;
      try { await im.decode(); } catch { throw new Error(`gen/${a.src} lässt sich nicht laden`); }
      let c = mk(im.naturalWidth, im.naturalHeight); c.getContext('2d').drawImage(im, 0, 0);
      if (a.kind === 'figure') c = crop(c, id);
      this.src.set(id, c);
    }));
  }

  // Bild in Tonung, gemerkt je Einstellung
  image(id, tone) {
    this.info(id);
    const key = id + JSON.stringify(tone ?? 0);
    if (!this.cache.has(key)) {
      const s = this.src.get(id); if (!s) throw new Error(`"${id}" ist kein Bild`);
      if (!tone) return s;
      const c = mk(s.width, s.height); c.getContext('2d').drawImage(s, 0, 0);
      this.cache.set(key, applyTone(c, tone));
    }
    return this.cache.get(key);
  }

  size(id) { const s = this.src.get(id); if (s) return [s.width, s.height]; const a = this.info(id); return [a.w, a.h]; }

  // formatfüllend in das Rechteck; zoom ≥ 1 und focus (0–1) ergeben die Kamerafahrt, ohne je den Rand zu zeigen
  plate(g, id, rect, o = {}) { cover(g, this.image(id, o.tone), rect, o); }

  async clip(g, id, t, rect, o = {}) {
    const a = this.info(id); if (a.kind !== 'clip') throw new Error(`"${id}" ist kein Clip`);
    if (o.step) t = Math.floor(t * o.step + 1e-6) / o.step;   // z. B. 12 Bilder/s, passend zu gelegten Papierteilen
    let f = Math.floor(t * a.fps + 1e-6);
    if (o.loop === 'pendel') { const n = Math.max(1, 2 * a.frames - 2); f = ((f % n) + n) % n; if (f >= a.frames) f = n - f; }   // hin und zurück: Wasser, Rauch
    else f = o.loop ? ((f % a.frames) + a.frames) % a.frames : clamp(f, 0, a.frames - 1);                                      // ohne loop bleibt das letzte Bild stehen
    cover(g, await this.#frame(id, a, f, o.tone), rect, o);
  }

  async #frame(id, a, f, tone) {
    const key = `${id}/${f}/${JSON.stringify(tone ?? 0)}`;
    let c = this.frames.get(key);
    if (c) { this.frames.delete(key); this.frames.set(key, c); return c; }
    const r = await fetch(`${this.base}${a.src}/f_${String(f + 1).padStart(4, '0')}.jpg?v=${a.fp}`);
    if (!r.ok) throw new Error(`Einzelbild ${f + 1} von "${id}" fehlt`);
    const b = await createImageBitmap(await r.blob());
    c = mk(b.width, b.height); c.getContext('2d').drawImage(b, 0, 0); b.close();
    if (tone) applyTone(c, tone);
    this.frames.set(key, c);
    if (this.frames.size > 24) this.frames.delete(this.frames.keys().next().value);
    return c;
  }

  // Freigestellte Figur als ausgeschnittenes Papierteil. x, y = Lage des Drehpunkts (Vorgabe: Mitte unten)
  figure(g, id, { x, y, h, rot = 0, flip = false, rim = 0, rimColor = '#f6f0e2', shadow = 0, pivot = [.5, 1], tone, alpha = 1 }) {
    if (this.info(id).kind !== 'figure') throw new Error(`"${id}" ist keine figure`);
    const s = this.image(id, tone), k = h / s.height, w = s.width * k, pad = Math.ceil(rim + 2);
    const key = `rim${id}${JSON.stringify(tone ?? 0)}/${Math.round(h)}/${rim}/${rimColor}`;
    let c = this.cache.get(key);
    if (!c) {
      c = mk(w + 2 * pad, h + 2 * pad); const q = c.getContext('2d'); q.imageSmoothingQuality = 'high';
      if (rim) {
        const sil = mk(c.width, c.height), z = sil.getContext('2d'); z.imageSmoothingQuality = 'high';
        z.drawImage(s, pad, pad, w, h); z.globalCompositeOperation = 'source-in'; z.fillStyle = rimColor; z.fillRect(0, 0, sil.width, sil.height);
        for (let i = 0; i < 32; i++) q.drawImage(sil, Math.cos(i / 32 * 6.2832) * rim, Math.sin(i / 32 * 6.2832) * rim);
        q.drawImage(sil, 0, 0);
      }
      q.drawImage(s, pad, pad, w, h); this.cache.set(key, c);
    }
    g.save(); g.translate(x, y); g.rotate(rot); if (flip) g.scale(-1, 1); g.globalAlpha *= alpha;
    if (shadow) { g.shadowColor = 'rgba(10,12,20,.42)'; g.shadowBlur = shadow; g.shadowOffsetX = shadow * .45; g.shadowOffsetY = shadow * .6; }
    g.drawImage(c, -w * pivot[0] - pad, -h * pivot[1] - pad); g.restore();
    return { w, h };
  }
}

function cover(g, c, [x, y, w, h], { zoom = 1, focus = [.5, .5] } = {}) {
  const k = Math.max(w / c.width, h / c.height) * Math.max(1, zoom), sw = w / k, sh = h / k;
  g.save(); g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high';
  g.drawImage(c, (c.width - sw) * clamp(focus[0]), (c.height - sh) * clamp(focus[1]), sw, sh, x, y, w, h); g.restore();
}

function crop(c, id) {                 // auf den sichtbaren Teil zuschneiden, damit h und pivot die Figur selbst meinen
  const W = c.width, H = c.height, d = c.getContext('2d').getImageData(0, 0, W, H).data;
  let x0 = W, y0 = H, x1 = -1, y1 = -1, solid = 0;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (d[(y * W + x) * 4 + 3] > 24) {
    solid++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  if (x1 < 0) throw new Error(`"${id}" ist nach dem Freistellen leer: Prompt oder Seed ändern`);
  if (solid > W * H * .985) console.warn(`"${id}" wurde nicht freigestellt (kein transparenter Hintergrund)`);
  const o = mk(x1 - x0 + 1, y1 - y0 + 1); o.getContext('2d').drawImage(c, -x0, -y0); return o;
}

export async function load(base = 'gen/') {
  const r = await fetch(`${base}manifest.json`);
  if (!r.ok) throw new Error('gen/manifest.json fehlt: erst tools/gen.py laufen lassen (zum Probieren mit --draft)');
  const H = new Hybrid(base, await r.json()); await H.preload(); return H;
}
