"""Tonmischung: Stimme, Geräusche aus window.EV, Musik. Aufruf durch tools/build.py:
   <library>/.venv/bin/python mix.py <library>   (im Filmordner; schreibt out/mix.wav)"""
import json, os, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.join(sys.argv[1], 'core', 'audio'))
import sfx

SR = sfx.SR
E = json.load(open('events.json', encoding='utf-8'))
N = int((E['dur'] + .5) * SR)


def stem(): return np.zeros((N, 2), np.float32)


def add(buf, x, at, gain=1.0, pan=0.0):
    i = int(at * SR)
    x = x[:max(0, N - i)]
    buf[i:i + len(x), 0] += x * gain * np.sqrt((1 - pan) / 2) * 1.414
    buf[i:i + len(x), 1] += x * gain * np.sqrt((1 + pan) / 2) * 1.414


def rms(x):
    a = np.abs(x); a = x[a > a.max() * .05] if len(x) and a.max() > 0 else x
    return float(np.sqrt((a ** 2).mean())) if len(a) else 0.


voice, fx, music = stem(), stem(), stem()
for e in E['ev']:
    if e['type'] == 'voice':
        x, sr = sf.read(f"voices/{e['id']}.wav", dtype='float32')
        assert sr == SR, f"{e['id']}.wav hat {sr} Hz: python3 tools/voice.py <film> neu laufen lassen"
        if rms(x) > 1e-4: x = sfx.compress(x); x = x * (.13 / rms(x))
        add(voice, x, e['t'])
    elif e['type'] == 'slide': add(fx, sfx.whoosh(.6), e['t'] - .5, .22, .3)
    elif e['type'] == 'flash': add(fx, sfx.ding(), e['t'], .06, -.2)
    elif e['type'] == 'stamp': add(fx, sfx.thump(), e['t'], .7)

man = json.load(open('gen/manifest.json', encoding='utf-8'))
track = next((m for m in man.values() if m['kind'] == 'music' and not m.get('draft')), None)
if track:                                  # Musik aus ComfyUI (Asset mit kind "music")
    x, sr = sf.read('gen/' + track['src'], dtype='float32')
    x = x[:N]; music[:len(x)] += x * (.05 / max(rms(x.mean(1)), 1e-4))
else:                                      # sonst im Code komponiert: gezupfte Figur über ruhigem Grundton
    beat, rng = 60 / 92, np.random.default_rng(5)
    chords = [(45, 52, 57, 60), (41, 53, 57, 60), (43, 50, 55, 59), (40, 52, 55, 59)]
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    for k in range(int(E['dur'] / beat * 2)):
        ch = chords[k // 16 % 4]; t = np.arange(int(1.2 * SR)) / SR; f = hz(ch[[1, 2, 3, 2, 1, 3, 2, 3][k % 8]] + 12)
        x = sum(a * np.sin(2 * np.pi * f * h * t) * np.exp(-t * d) for h, a, d in ((1, 1, 4), (2, .35, 7), (3.01, .15, 12)))
        x[:96] *= np.linspace(0, 1, 96)
        add(music, x.astype(np.float32), k * beat / 2, .030 * (.8 + .4 * rng.random()), .35 * np.sin(k))
        if k % 16 == 0:
            t = np.arange(int(8 * beat * SR)) / SR
            x = (np.sin(2 * np.pi * hz(ch[0]) * t) + .3 * np.sin(4 * np.pi * hz(ch[0]) * t)) * np.sin(np.pi * t / t[-1]) ** .6
            add(music, x.astype(np.float32), k * beat / 2, .035)

# Musik weicht der Stimme um rund 5 dB aus
env = np.abs(voice).max(1); w = int(.25 * SR)
env = np.convolve(env, np.ones(w) / w, 'same')
music *= (1 - .45 * np.clip(env / .03, 0, 1))[:, None]
fade = np.ones(N); n = int(1.6 * SR); end = int(E['dur'] * SR); fade[end - n:end] = np.linspace(1, 0, n) ** 1.5; fade[end:] = 0
mix = (voice + fx + music) * fade[:, None]
peak = float(np.abs(mix).max())
if peak > .95: mix *= .95 / peak
os.makedirs('out', exist_ok=True)
sf.write('out/mix.wav', mix, SR, subtype='PCM_24')
print(f"out/mix.wav {E['dur']:.1f} s, Spitze {min(peak, .95):.2f}")
