// Beispielfilm der Druckkollage. ComfyUI liefert Bilder, Figuren und den Clip; Bühne, Schrift, Licht,
// Diagramm, Kamera und Schnitt zeichnet dieser Code. Für den eigenen Film: Szenen ersetzen, Werkzeuge behalten.
import { load, paper, rng } from './hybrid.js';

const W = 1920, H = 1080, C = { nacht: '#12233d', rot: '#c4452f', creme: '#f1e6cc', ocker: '#e0a63a', tinte: '#14161c' };
const DRUCK = { map: [C.nacht, '#7d5a5a', C.creme], mix: .55, contrast: 1.12, dots: { cell: 7, amount: .38, angle: .42 } };
const NACHT = { map: ['#0a1526', '#2c4a72', '#e9ddc0'], mix: .85, contrast: 1.2, dots: { cell: 8, amount: .45, angle: .42 } };

const g = document.getElementById('c').getContext('2d');
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), seg = (t, a, b) => clamp((t - a) / (b - a));
const eo = t => 1 - (1 - t) ** 3, eio = t => t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
const back = t => 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2;
const hold = (t, n = 12) => Math.floor(t * n + 1e-6) / n;        // gelegtes Papier bewegt sich in 12 Bildern/s

const json = async u => { const r = await fetch(u); if (!r.ok) throw new Error(`${u} fehlt: erst tools/voice.py laufen lassen (zum Probieren mit --draft)`); return r.json(); };
const [M, dur, words, lines] = await Promise.all([load(), json('voices/dur.json'), json('voices/words.json'), json('lines.json')]);
await Promise.all(['80px Titel', '40px Text', '700 40px Text'].map(f => document.fonts.load(f, 'Äß')));

// --- Zeitplan: Die Stimme gibt die Szenenlängen vor ---
const CUT = .55, LEAD = { s1: 1.0, s2: .7, s3: .6, s4: .7 }, TAIL = { s1: .8, s2: 1.0, s3: 1.0, s4: 2.6 };
let T = 0;
const S = Object.fromEntries(lines.map(L => {
  const len = LEAD[L.id] + dur[L.id] + TAIL[L.id], s = { id: L.id, t: T, len, say: LEAD[L.id], words: words[L.id] };
  T += len; return [L.id, s];
}));
const LIST = Object.values(S), END = T;
const TAKT = 3.2, BLITZE = [.35, .95];                           // zwei Blitze je Umlauf
const blitz = t => { const p = ((t % TAKT) + TAKT) % TAKT; return Math.max(...BLITZE.map(b => p < b ? 0 : Math.exp(-(p - b) * 9))); };

const EV = [];
for (const s of LIST) { EV.push({ t: s.t + s.say, type: 'voice', id: s.id }); if (s.t) EV.push({ t: s.t - .08, type: 'slide' }); }
for (let t = S.s2.t; t < S.s4.t; t += TAKT) for (const b of BLITZE) if (t + b < S.s4.t) EV.push({ t: t + b, type: 'flash' });
EV.push({ t: S.s4.t + .55, type: 'stamp' });
window.DUR = END; window.EV = EV.sort((a, b) => a.t - b.t);

// --- Bausteine ---
const sheet = { nacht: paper(W, H, C.nacht, 1), creme: paper(W, H, C.creme, 2), rot: paper(W, H, C.rot, 3) };
const strips = new Map();
function strip(w, h, color, seed) {                              // gerissener Papierstreifen
  const k = `${w}/${h}/${color}/${seed}`; if (strips.has(k)) return strips.get(k);
  const c = document.createElement('canvas'); c.width = w; c.height = h; const q = c.getContext('2d'), r = rng(seed);
  q.beginPath(); q.moveTo(4, 6);
  for (let x = 4; x < w - 4; x += 9) q.lineTo(x, 5 + r() * 5);
  for (let y = 8; y < h - 8; y += 8) q.lineTo(w - 4 - r() * 7, y);
  for (let x = w - 4; x > 4; x -= 9) q.lineTo(x, h - 5 - r() * 5);
  for (let y = h - 8; y > 8; y -= 8) q.lineTo(4 + r() * 7, y);
  q.closePath(); q.clip(); q.drawImage(paper(w, h, color, seed), 0, 0); strips.set(k, c); return c;
}
function put(c, x, y, rot = 0, sh = 14) { g.save(); g.translate(x, y); g.rotate(rot); g.shadowColor = 'rgba(8,10,18,.45)'; g.shadowBlur = sh; g.shadowOffsetY = sh * .5; g.shadowOffsetX = sh * .3; g.drawImage(c, -c.width / 2, -c.height / 2); g.restore(); }

// Sprechtext auf Papierstreifen: Jedes Wort erscheint, wenn es gesprochen wird
const lay = new Map();
function setLines(s, size, maxW) {
  const k = s.id + size; if (lay.has(k)) return lay.get(k);
  g.font = `${size}px Titel`; const rows = [[]]; let x = 0; const sp = size * .32;
  for (const [w, a] of s.words) { const ww = g.measureText(w).width; if (x && x + ww > maxW) { rows.push([]); x = 0; } rows.at(-1).push({ w, a, x, ww }); x += ww + sp; }
  lay.set(k, rows); return rows;
}
function caption(s, t, { x, y, size = 58, maxW = 900, paperColor = C.creme, ink = C.tinte, rot = -.012, align = 0 }) {
  setLines(s, size, maxW).forEach((row, i) => {
    const w = row.at(-1).x + row.at(-1).ww, p = eo(seg(t, s.say + row[0].a - .28, s.say + row[0].a)); if (!p) return;
    const X = x + (align === .5 ? 0 : w / 2), Y = y + i * size * 1.62;
    g.save(); g.translate(X, Y); g.rotate(rot * (i % 2 ? -1 : 1)); g.beginPath(); g.rect(-w / 2 - 60, -size * 1.2, (w + 120) * p, size * 2.6); g.clip();
    put(strip(Math.ceil(w + size), Math.ceil(size * 1.46), paperColor, 20 + i), 0, 0, 0, 10);
    g.fillStyle = ink; g.font = `${size}px Titel`; g.textBaseline = 'middle';
    for (const q of row) if (t >= s.say + q.a - .04) g.fillText(q.w, -w / 2 + q.x, size * .1);
    g.restore();
  });
}
function lamp(x, y, t) {                                         // Leuchtfeuer: gezeichnetes Licht über gedrucktem Bild
  const b = blitz(t); if (b < .01) return;
  g.save(); g.globalCompositeOperation = 'screen';
  for (const d of [-1, 1]) {
    const q = g.createLinearGradient(x, y, x + d * 1300, y); q.addColorStop(0, `rgba(255,226,150,${.85 * b})`); q.addColorStop(1, 'rgba(255,226,150,0)');
    g.fillStyle = q; g.beginPath(); g.moveTo(x, y - 8); g.lineTo(x + d * 1300, y - 190); g.lineTo(x + d * 1300, y + 150); g.lineTo(x, y + 8); g.fill();
  }
  const r = g.createRadialGradient(x, y, 0, x, y, 260); r.addColorStop(0, `rgba(255,244,210,${b})`); r.addColorStop(.2, `rgba(255,220,130,${.6 * b})`); r.addColorStop(1, 'rgba(255,200,90,0)');
  g.fillStyle = r; g.fillRect(x - 260, y - 260, 520, 520); g.restore();
}

// Kennungsband: Zeitachse mit Blitzen
const ROWS = [['Blz. (2) 10 s', s => (s % 10 > .4 && s % 10 < 1) || (s % 10 > 1.6 && s % 10 < 2.2)], ['Glt. 4 s', s => s % 4 < 2], ['Fkl.', s => s % 1 < .45]];   // s = Sekunden, 16 je Zeile
function band(x, y, w, h, fn, from, to, ink) {
  g.fillStyle = ink; g.fillRect(x, y + h, w, 3);
  const n = 400; let a = -1;
  for (let i = 0; i <= n; i++) { const on = i < n && fn(i / n * 16) && i / n >= from && i / n <= to; if (on && a < 0) a = i; if (!on && a >= 0) { g.fillRect(x + a / n * w, y, (i - a) / n * w, h); a = -1; } }
}

// --- Szenen (u = Sekunden seit Szenenbeginn) ---
const SC = {
  s1(u, s) {
    M.plate(g, 'kueste', [0, 0, W, H], { zoom: 1.16 - .09 * eio(u / s.len), focus: [.2 + .6 * u / s.len, .45], tone: NACHT });
    caption(s, u, { x: W / 2, y: 330, size: 78, maxW: 1200, align: .5 });
  },
  s2(u, s, t) {
    g.drawImage(sheet.nacht, 0, 0);
    const p = back(seg(hold(u), 0, .7)), cx = 560;
    g.save(); g.translate(cx, 560); g.scale(p, p); g.fillStyle = C.rot; g.beginPath(); g.arc(0, 0, 400, 0, 7); g.fill(); g.restore();
    const h = 940, y = 1050 + (1 - eo(seg(hold(u), .1, .8))) * 900;
    M.figure(g, 'turm', { x: cx, y, h, rot: Math.sin(hold(u, 6) * 1.3) * .006, rim: 11, shadow: 26, tone: DRUCK });
    // .86 = Höhe der Laterne in der Figur: nach dem Erzeugen am echten Bild nachmessen
    if (u > .8) lamp(cx, y - h * .86, t - S.s2.t);
    caption(s, u, { x: 1010, y: 400, size: 60, maxW: 800 });
  },
  async s3(u, s, t) {
    g.drawImage(sheet.creme, 0, 0);
    const k = eo(seg(hold(u), 0, .6)), fx = 90 - (1 - k) * 300;
    g.save(); g.translate(fx + 560, 370); g.rotate(-.014); g.shadowColor = 'rgba(8,10,18,.5)'; g.shadowBlur = 26; g.shadowOffsetY = 12; g.fillStyle = '#fbf6e8'; g.fillRect(-560, -310, 1120, 620); g.restore();
    g.save(); g.translate(fx + 560, 370); g.rotate(-.014);
    await M.clip(g, 'wellen', u, [-538, -288, 1076, 576], { step: 12, loop: 'pendel', zoom: 1.04, tone: NACHT });
    lampDot(300, -40, t - S.s2.t); g.restore();
    M.figure(g, 'matrose', { x: 1560, y: 1100 + (1 - eo(seg(hold(u), .25, .95))) * 900, h: 900, rot: Math.sin(hold(u, 6)) * .008, rim: 11, shadow: 26, tone: DRUCK });
    caption(s, u, { x: 100, y: 745, size: 42, maxW: 1120, paperColor: C.nacht, ink: C.creme });
  },
  s4(u, s) {
    g.drawImage(sheet.rot, 0, 0);
    const p = seg(u, .4, .58), z = 1 + (1 - eo(p)) * .5;
    if (p) { g.save(); g.translate(W / 2, 330); g.rotate(-.02); g.scale(z, z); g.globalAlpha = p; put(strip(1240, 290, C.creme, 41), 0, 0, 0, 22); g.fillStyle = C.nacht; g.font = '196px Titel'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('Kennung', 0, 12); g.restore(); }
    ROWS.forEach(([name, fn], i) => {
      const a = seg(u, .9 + i * .18, 1.7 + i * .18); if (!a) return; const y = 600 + i * 130;
      g.fillStyle = C.creme; g.globalAlpha = clamp(a * 4); g.font = '700 46px Text'; g.textBaseline = 'middle'; g.fillText(name, 330, y + 28); g.globalAlpha = 1;
      band(760, y, 830, 56, fn, 0, eio(a), C.creme);
    });
  },
};
function lampDot(x, y, t) { const b = blitz(t); g.save(); g.globalCompositeOperation = 'screen'; const q = g.createRadialGradient(x, y, 0, x, y, 120); q.addColorStop(0, `rgba(255,236,180,${b})`); q.addColorStop(.12, `rgba(255,214,120,${.7 * b})`); q.addColorStop(1, 'rgba(255,200,90,0)'); g.fillStyle = q; g.fillRect(x - 120, y - 120, 240, 240); g.restore(); }

window.TEXTS = t => t >= S.s4.t + .6 ? [{ id: 'titel', text: 'Kennung', x0: 350, y0: 190, x1: 1570, y1: 470 },
  ...ROWS.map(([name], i) => t >= S.s4.t + 1.2 + i * .18 && { id: 'zeile' + i, text: name, x0: 330, y0: 600 + i * 130, x1: 740, y1: 656 + i * 130 }).filter(Boolean)] : [];

const nurPruefen = new URLSearchParams(location.search).has('check');   // readcheck braucht nur TEXTS, kein Bild
window.render = async t => {
  if (nurPruefen) return;
  g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.textAlign = 'left';
  const i = Math.max(0, LIST.findLastIndex(s => t >= s.t)), s = LIST[i], n = LIST[i + 1];
  await SC[s.id](t - s.t, s, t);
  if (n && t > n.t - CUT) {                                      // Schnitt: Der nächste Bogen schiebt sich darüber
    const x = W * (1 - eio(seg(t, n.t - CUT, n.t)));
    g.save(); g.fillStyle = '#000'; g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 50; g.fillRect(x, 0, W, H); g.restore();
    g.save(); g.beginPath(); g.rect(x, 0, W, H); g.clip(); g.translate(x, 0); await SC[n.id](0, n, n.t); g.restore();
  }
  if (M.draft) { g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.textAlign = 'left'; g.fillStyle = '#ff2d7e'; g.fillRect(24, 24, 246, 48); g.fillStyle = '#fff'; g.font = '700 30px Text'; g.textBaseline = 'middle'; g.fillText('PLATZHALTER', 46, 50); }
};
window.READY = true;
