#!/usr/bin/env python3
"""Erzeugt die Bilder, Figuren, Clips und Musik eines Films im lokalen ComfyUI.

  python3 tools/gen.py <film>                   # alles, was fehlt oder sich geändert hat
  python3 tools/gen.py <film> --only turm,wellen
  python3 tools/gen.py <film> --force --only turm   # neu, obwohl unverändert
  python3 tools/gen.py <film> --dry-run         # nur zeigen, was liefe
  python3 tools/gen.py <film> --draft           # Platzhalter statt ComfyUI (Layout und Timing prüfen)

Liest `assets` aus film.json und schreibt gen/<id>.png|jpg, Clip-Einzelbilder gen/<id>/f_0001.jpg …
und gen/manifest.json (das liest die Filmseite über hybrid.js). Arten:

  plate   Bild                      prompt, aspect ("16:9"), seed, refs [ids]
  figure  freigestelltes Bild       prompt, aspect ("3:4"), seed, refs [ids]
  clip    bewegtes Bild             from (id einer plate/figure), motion, seconds (max. 7,5), seed
  music   Musik                     tags, bpm, seconds, seed

`refs`: Das neue Bild zeigt dieselbe Figur bzw. dasselbe Objekt wie die genannten Assets (Qwen Edit).
`source` statt `prompt`: eigenes Material (Pfad im Filmordner); figure stellt es frei, clip nimmt ein Video.
`look` aus film.json hängt an jedem Bild-Prompt; `"look": false` am Asset schaltet das ab.

Ein Asset wird nur neu erzeugt, wenn sich seine Angaben oder die eines Vorgängers geändert haben.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import comfy as cu
from _common import die, ffmpeg, film_dir, load_json, media_duration, run, save_json

KINDS = {
    "plate": {"prompt", "aspect", "seed", "refs", "look", "source"},
    "figure": {"prompt", "aspect", "seed", "refs", "look", "source"},
    "clip": {"from", "motion", "seconds", "seed", "source"},
    "music": {"tags", "bpm", "seconds", "seed", "source"},
}
NO_TEXT = "no text, no letters, no logo, no watermark"
FIGURE_SUFFIX = ("Isolated single subject, completely visible with space on all sides, nothing cropped, "
                 "plain flat light grey studio background, no floor, no cast shadow.")


def deps(spec: dict) -> list[str]:
    return list(spec.get("refs") or []) + ([spec["from"]] if spec.get("from") else [])


def validate(film: dict, pdir: Path) -> dict[str, dict]:
    """Alle Fehler auf einmal melden, bevor Rechenzeit fließt."""
    assets, errs = film.get("assets") or {}, []
    for aid, s in assets.items():
        def bad(msg, aid=aid):
            errs.append(f"{aid}: {msg}")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", aid):
            bad("ID nur aus Kleinbuchstaben, Ziffern, - und _")
        kind = s.get("kind")
        if kind not in KINDS:
            bad(f"kind '{kind}' unbekannt ({', '.join(KINDS)})")
            continue
        extra = set(s) - KINDS[kind] - {"kind", "note"}
        if extra:
            bad(f"unbekannte Angaben: {', '.join(sorted(extra))}")
        if s.get("source"):
            if not (pdir / s["source"]).is_file():
                bad(f"source nicht gefunden: {s['source']}")
        elif kind in ("plate", "figure") and not s.get("prompt"):
            bad("prompt oder source fehlt")
        elif kind == "clip" and not (s.get("from") and s.get("motion")):
            bad("from und motion (oder source) nötig")
        elif kind == "music" and not s.get("tags"):
            bad("tags oder source fehlt")
        for d in deps(s):
            if d not in assets:
                bad(f"verweist auf unbekanntes Asset '{d}'")
            elif assets[d].get("kind") not in ("plate", "figure"):
                bad(f"'{d}' ist kein Bild")
        if kind in ("clip", "music") and not (isinstance(s.get("seconds"), (int, float)) and s["seconds"] > 0):
            bad("seconds fehlt")
        elif kind == "clip" and not s.get("source") and s["seconds"] > 7.5:
            bad(f"seconds {s['seconds']}: höchstens 7,5 (LTX blendet danach ab) – Clip teilen")
    if errs:
        die("film.json, assets:\n  " + "\n  ".join(errs))
    return assets


def ordered(assets: dict[str, dict]) -> list[str]:
    done: list[str] = []

    def visit(aid: str, path: tuple = ()):
        if aid in path:
            die("Kreis in refs/from: " + " → ".join((*path, aid)))
        if aid in done:
            return
        for d in deps(assets[aid]):
            visit(d, (*path, aid))
        done.append(aid)
    for aid in assets:
        visit(aid)
    return done


def fingerprint(aid: str, assets: dict, film: dict, pdir: Path) -> str:
    s = assets[aid]
    data = {"spec": {k: v for k, v in s.items() if k != "note"}, "deps": [fingerprint(d, assets, film, pdir) for d in deps(s)]}
    if s["kind"] in ("plate", "figure"):
        data["look"] = film.get("look") if s.get("look", True) else None
    if s["kind"] == "clip":
        data["fps"] = film["fps"]
    if s.get("source"):
        data["source"] = hashlib.sha256((pdir / s["source"]).read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def ref_prompt(n: int) -> str:
    """Einleitung für Bilder mit Referenz: Identität übernehmen, Bildaufbau nicht."""
    names = ", ".join(f"<image{i}>" for i in range(1, n + 1))
    each = "the reference" if n == 1 else "one reference each"
    return (f"{names}: {each}. Create a new picture that shows exactly the same character or object "
            "(same face, hair, clothes, proportions, materials and colours), but do not copy the reference's "
            "pose, framing or background. New picture: ")


def image_prompt(s: dict, film: dict) -> str:
    parts = [s["prompt"].rstrip(". ") + "."]
    if s["kind"] == "figure":
        parts.append(FIGURE_SUFFIX)
    if s.get("look", True) and film.get("look"):
        parts.append(film["look"].rstrip(". ") + ".")
    parts.append(NO_TEXT + ".")
    return (ref_prompt(len(s["refs"])) if s.get("refs") else "") + " ".join(parts)


def explode(video: Path, dst: Path, fps: float, seconds: float) -> int:
    """Clip in JPEG-Einzelbilder zerlegen: Die Seite zeichnet Bild für Bild, ein <video> wäre nicht bildgenau."""
    tmp = dst.with_name(dst.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    ffmpeg(["-i", str(video), "-t", f"{seconds:.3f}", "-an", "-vf", f"fps={fps}", "-q:v", "2",
            str(tmp / "f_%04d.jpg")], "Einzelbilder")
    n = len(list(tmp.glob("f_*.jpg")))
    if not n:
        die(f"{video.name}: keine Einzelbilder")
    shutil.rmtree(dst, ignore_errors=True)
    tmp.rename(dst)
    return n


def image_dims(path: Path) -> tuple[int, int]:
    cp = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
              "-of", "csv=p=0:s=x", str(path)])
    try:
        w, h = cp.stdout.strip().splitlines()[0].split("x")[:2]
        return int(w), int(h)
    except (ValueError, IndexError):
        die(f"Größe von {path} nicht lesbar")


# --- Platzhalter für den Entwurf ------------------------------------------------------------

def tint(aid: str, k: int) -> str:
    h = hashlib.md5(f"{aid}{k}".encode()).digest()
    return "0x%02X%02X%02X" % tuple(60 + b % 150 for b in h[:3])


def draft_asset(aid: str, s: dict, film: dict, gen: Path) -> dict:
    if s["kind"] == "music":
        out = gen / f"{aid}.wav"
        ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", str(s["seconds"]), str(out)], "Platzhalter")
        return {"src": out.name}
    if s["kind"] == "clip":
        w, h = 960, 540
        n = round(s["seconds"] * film["fps"])
        tmp = gen / f"{aid}.draft.mp4"
        ffmpeg(["-f", "lavfi", "-i", f"gradients=s={w}x{h}:r={film['fps']}:c0={tint(aid, 0)}:c1={tint(aid, 1)}:"
                f"n=2:speed=0.03:seed=7", "-frames:v", str(n), str(tmp)], "Platzhalter")
        frames = explode(tmp, gen / aid, film["fps"], s["seconds"])
        tmp.unlink()
        return {"src": aid, "frames": frames, "fps": film["fps"], "w": w, "h": h}
    w, h = cu.size_for(s.get("aspect", "3:4" if s["kind"] == "figure" else "16:9"), 0.4)
    out = gen / f"{aid}.png"
    if s["kind"] == "plate":
        ffmpeg(["-f", "lavfi", "-i", f"gradients=s={w}x{h}:c0={tint(aid, 0)}:c1={tint(aid, 1)}:n=2:seed=7",
                "-frames:v", "1", str(out)], "Platzhalter")
    else:   # ovale Silhouette mit echtem Alphakanal
        inside = "lte(pow((X-W/2)/(W*0.3)\\,2)+pow((Y-H/2)/(H*0.42)\\,2)\\,1)"
        ffmpeg(["-f", "lavfi", "-i", f"gradients=s={w}x{h}:c0={tint(aid, 0)}:c1={tint(aid, 1)}:n=2:seed=7,format=rgba,"
                f"geq=r='r(X\\,Y)':g='g(X\\,Y)':b='b(X\\,Y)':a='255*{inside}'", "-frames:v", "1", str(out)], "Platzhalter")
    return {"src": out.name, "w": w, "h": h}


# --- echte Erzeugung ------------------------------------------------------------------------

def real_asset(aid: str, s: dict, film: dict, pdir: Path, gen: Path, dry: bool) -> dict | None:
    kind, tag, seed = s["kind"], film["slug"], int(s.get("seed", 1))
    src = pdir / s["source"] if s.get("source") else None
    if kind == "music":
        out = src or cu.make_music(pdir, tag, aid, s["tags"], int(s.get("bpm", 90)), s["seconds"], seed, dry)
        if dry:
            return None
        dst = gen / f"{aid}.wav"
        ffmpeg(["-i", str(out), "-ar", "48000", "-ac", "2", str(dst)], "Musik")
        return {"src": dst.name}
    if kind == "clip":
        if src:
            out = src
        else:
            start = gen / f"{s['from']}.png"
            size = cu.clip_size(*image_dims(start)) if start.is_file() else cu.CLIP_SIZE["landscape"]
            out = cu.make_clip(pdir, tag, aid, start, s["motion"], s["seconds"], size, seed, dry)
        if dry:
            return None
        have = media_duration(out)
        if have + 0.05 < s["seconds"]:
            die(f"{aid}: Clip dauert nur {have:.1f} s, verlangt sind {s['seconds']} s")
        frames = explode(out, gen / aid, film["fps"], s["seconds"])
        w, h = image_dims(gen / aid / "f_0001.jpg")
        return {"src": aid, "frames": frames, "fps": film["fps"], "w": w, "h": h}
    if src:
        raw = pdir / ".work" / f"{aid}_source.png"
        if not dry:
            cu.fit_image(src, raw, 2048)
    else:
        size = cu.size_for(s.get("aspect", "3:4" if kind == "figure" else "16:9"))
        prompt = image_prompt(s, film)
        if s.get("refs"):
            raw = cu.make_edit(pdir, tag, aid, prompt, [gen / f"{r}.png" for r in s["refs"]], size, seed, dry)
        else:
            raw = cu.make_image(pdir, tag, aid, prompt, size, seed, dry)
    if kind == "figure":
        raw = cu.make_cutout(pdir, tag, aid, raw or Path(f"{aid}.png"), dry)
    if dry:
        return None
    dst = gen / f"{aid}.png"
    ffmpeg(["-i", str(raw), "-frames:v", "1", str(dst)], "Bild ablegen")
    w, h = image_dims(dst)
    return {"src": dst.name, "w": w, "h": h}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("film", help="Filmordner oder Name unter films/")
    ap.add_argument("--only", help="Asset-IDs, kommagetrennt (fehlende Vorgänger kommen mit)")
    ap.add_argument("--force", action="store_true", help="auch Unverändertes neu erzeugen (mit --only: nur diese)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--draft", action="store_true", help="fehlende Assets als Platzhalter, ohne ComfyUI")
    a = ap.parse_args()

    pdir = film_dir(a.film)
    film = load_json(pdir / "film.json")
    assets = validate(film, pdir)
    wanted = set(assets)
    if a.only:
        wanted = {x.strip() for x in a.only.split(",") if x.strip()}
        if wanted - set(assets):
            die(f"Unbekannte Assets: {', '.join(sorted(wanted - set(assets)))}")
    forced = set(wanted) if a.force else set()
    stack = list(wanted)
    while stack:                                   # Vorgänger mitnehmen
        for d in deps(assets[stack.pop()]):
            if d not in wanted:
                wanted.add(d)
                stack.append(d)

    gen = pdir / "gen"
    gen.mkdir(exist_ok=True)
    mpath = gen / "manifest.json"
    manifest = load_json(mpath, {}) or {}
    todo, renewed = 0, set()
    for aid in ordered(assets):
        if aid not in wanted:
            continue
        s, fp = assets[aid], fingerprint(aid, assets, film, pdir)
        cur = manifest.get(aid) or {}
        ok = cur.get("fp") == fp and (gen / cur["src"]).exists() and (a.draft or not cur.get("draft"))
        # ein neu erzeugter Vorgänger macht auch bei gleichen Angaben den Nachfolger ungültig
        if ok and aid not in forced and not (set(deps(s)) & renewed):
            continue
        if a.draft and cur.get("src") and not cur.get("draft") and (gen / cur["src"]).exists():
            print(f"  – {aid}: Angaben geändert, echtes Material bleibt im Entwurf stehen")
            continue
        todo += 1
        print(f"{aid}: {s['kind']}" + (" (Platzhalter)" if a.draft else ""))
        entry = draft_asset(aid, s, film, gen) if a.draft else real_asset(aid, s, film, pdir, gen, a.dry_run)
        if entry:
            renewed.add(aid)
            manifest[aid] = {"kind": s["kind"], **entry, "fp": fp, **({"draft": True} if a.draft else {})}
            save_json(mpath, manifest)             # nach jedem Asset: ein Abbruch kostet nur das laufende
    if a.dry_run:
        print(f"{todo} Asset(s) würden erzeugt.")
        return
    stale = [k for k in manifest if k not in assets]
    if stale:
        for k in stale:
            manifest.pop(k)
        print(f"Aus dem Manifest entfernt (nicht mehr in film.json): {', '.join(stale)}")
    save_json(mpath, manifest)
    drafts = [k for k, v in manifest.items() if v.get("draft")]
    print(f"✔ {todo} erzeugt, {len(manifest)} im Manifest" + (f" · Platzhalter: {', '.join(drafts)}" if drafts else ""))


if __name__ == "__main__":
    sys.exit(main())
