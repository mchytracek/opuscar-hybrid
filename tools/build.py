#!/usr/bin/env python3
"""Baut den fertigen Film: prüfen → Bild rendern → mischen → Untertitel → <slug>.mp4

  python3 tools/build.py <film>            # bricht ab, solange Platzhalter oder veraltete Assets drin sind
  python3 tools/build.py <film> --draft    # Entwurf mit Platzhaltern → out/entwurf.mp4
  python3 tools/build.py <film> --stills 1.5,4,9     # nur Standbilder nach stills/
"""
from __future__ import annotations

import argparse
import re
import subprocess
import time
from pathlib import Path

import gen
import voice
from _common import LIBRARY, die, film_dir, load_json, run, save_json


def step(cmd: list[str], what: str, cwd: Path = LIBRARY) -> None:
    t0 = time.time()
    print(f"→ {what}", flush=True)
    if subprocess.run(cmd, cwd=cwd).returncode != 0:
        die(f"{what} fehlgeschlagen (Meldung steht darüber)")
    print(f"  {time.time() - t0:.0f} s", flush=True)


def pending(pdir: Path, film: dict) -> list[str]:
    """Was dem fertigen Film noch fehlt: Platzhalter, fehlende oder veraltete Assets und Sätze."""
    out = []
    assets, man = gen.validate(film, pdir), load_json(pdir / "gen" / "manifest.json", {})
    for aid in assets:
        m = man.get(aid)
        why = ("fehlt" if not m else "Platzhalter" if m.get("draft") else
               "veraltet" if m["fp"] != gen.fingerprint(aid, assets, film, pdir) else None)
        if why:
            out.append(f"{aid} ({why})")
    state = load_json(pdir / "voices" / "state.json", {})
    for j in voice.plan(load_json(pdir / "lines.json", []), voice.voice_config(film)):
        s = state.get(j["id"])
        why = "fehlt" if not s else "stumm" if s.get("draft") else "veraltet" if s["fp"] != j["fp"] else None
        if why:
            out.append(f"Stimme {j['id']} ({why})")
    return out


def subtitles(pdir: Path) -> list[dict]:
    """Untertitel aus den gesprochenen Wörtern: höchstens 74 Zeichen, bevorzugt an Satzzeichen getrennt."""
    ev, words, cues = load_json(pdir / "events.json"), load_json(pdir / "voices" / "words.json", {}), []
    for e in ev["ev"]:
        if e.get("type") != "voice":
            continue
        cur: list = []
        for w in words.get(e["id"], []):
            if cur and (len(" ".join(x[0] for x in cur)) + len(w[0]) > 73
                        or (cur[-1][0][-1] in ".!?:" and len(cur) > 2)):
                cues.append((e["t"], cur))
                cur = []
            cur.append(w)
        if cur:
            cues.append((e["t"], cur))
    return [{"t0": round(t + c[0][1], 3), "t1": round(t + c[-1][2] + .35, 3), "text": " ".join(x[0] for x in c)}
            for t, c in cues]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--stills", metavar="SEKUNDEN")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    pdir = film_dir(a.film)
    film = load_json(pdir / "film.json")
    py = LIBRARY / ".venv" / "bin" / "python"
    if not py.exists() or not (LIBRARY / "node_modules").is_dir():
        die("Opuscar-Bibliothek ist nicht eingerichtet: scripts/setup.sh")
    size = ["--size", "x".join(map(str, film["size"]))]
    if a.stills:
        step(["node", "core/render/still.mjs", str(pdir), *a.stills.split(","), "--out", str(pdir / "stills"), *size], "Standbilder")
        return
    ver = re.match(r"ffmpeg version n?(\d+)\.", run(["ffmpeg", "-version"]).stdout)
    if ver and int(ver[1]) < 7:                    # sonst scheitert erst der letzte Schritt nach dem langen Rendern
        die(f"ffmpeg {ver[1]} ist zu alt, nötig ist 7 oder neuer (brew upgrade ffmpeg)")
    open_ = pending(pdir, film)
    if open_ and not a.draft:
        die("Noch nicht fertig:\n  " + "\n  ".join(open_) + "\n→ tools/gen.py und tools/voice.py laufen lassen, oder --draft")
    out = pdir / "out"
    out.mkdir(exist_ok=True)
    step(["node", "core/render/events.mjs", str(pdir), *size], "Zeitplan")
    step(["node", "core/render/readcheck.mjs", str(pdir), "--q", "check=1", *size], "Lesezeiten")
    step(["node", "core/render/video.mjs", str(pdir), "--fps", str(film["fps"]), "--workers", str(a.workers),
          "--out", str(out / "video.mp4"), *size], "Bild")
    step([str(py), "mix.py", str(LIBRARY)], "Mischung", cwd=pdir)
    save_json(out / "cues.json", subtitles(pdir))
    target = out / "entwurf.mp4" if a.draft else pdir / f"{film['slug']}.mp4"
    srt = out / "entwurf.srt" if a.draft else pdir / f"untertitel_{film['language']}.srt"
    step([str(py), "core/render/srt.py", str(out / "cues.json"), str(srt)], "Untertitel")
    step(["sh", "core/render/mux.sh", str(out / "video.mp4"), str(out / "mix.wav"), str(target), str(film["fps"]), "1"], "Endfassung")
    print(f"✔ {target}" + (f"\n  Entwurf, offen: {', '.join(open_)}" if open_ else ""))


if __name__ == "__main__":
    main()
