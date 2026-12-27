#!/usr/bin/env python3
"""Ein Bild mit dem lokalen ComfyUI. Gleiche Aufrufe wie Opuscars core/image/gen_image.py, ohne Codex.

scripts/setup.sh hängt dieses Skript an dessen Stelle ein; die Stile mit ✦ (Manga Panels, Text Flash Cuts,
Comic History) und ihre Skripte laufen damit unverändert über ComfyUI.

  gen_image.py --check
  gen_image.py "<prompt>" [--aspect 16:9] [--ref <bild> …] [--edit] [--out <ordner>] [--name <basis>] [--seed 7]

Ohne --ref zeichnet Z-Image Turbo. Mit --ref zeichnet Qwen Image Edit dieselbe Figur neu; mit --edit ändert es
das erste --ref und lässt den Rest stehen. Ausgabe: <out>/<name>_<datum-zeit>.png, der Pfad steht auf stdout.
Exit-Codes wie im Original: 0 ok · 2 kein Bild · 4 Einrichtung (ComfyUI nicht erreichbar, falsche Angabe).
"""
from __future__ import annotations

import argparse
import contextlib
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: {message}", file=sys.stderr)
        sys.exit(4)


def check() -> int:
    from _common import comfy_api, comfy_url
    if not shutil.which("comfy"):
        print("✗ comfy-cli fehlt (uv tool install comfy-cli)", file=sys.stderr)
        return 4
    try:
        ver = comfy_api("/system_stats", timeout=5)["system"].get("comfyui_version", "?")
    except (OSError, ValueError, KeyError) as exc:
        print(f"✗ ComfyUI antwortet nicht auf {comfy_url()} ({exc}). Der User startet ComfyUI, dann erneut prüfen.",
              file=sys.stderr)
        return 4
    print(f"✓ ComfyUI {ver} auf {comfy_url()}")
    return 0


def main() -> int:
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prompt", nargs="?")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--aspect")
    ap.add_argument("--ref", action="append", default=[])
    ap.add_argument("--edit", action="store_true")
    ap.add_argument("--out", default=".")
    ap.add_argument("--name", default="image")
    ap.add_argument("--seed", type=int)
    for legacy in ("--reasoning", "--retries", "--timeout"):    # nur für Codex von Bedeutung
        ap.add_argument(legacy, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.check:
        return check()
    if not a.prompt:
        ap.error("Prompt fehlt (oder --check)")
    refs = [Path(r).resolve() for r in a.ref]
    for r in refs:
        if not r.is_file():
            ap.error(f"Referenz nicht gefunden: {r}")
    if a.edit and not refs:
        ap.error("--edit braucht das zu ändernde Bild als erstes --ref")
    if (rc := check_quiet()) != 0:
        return rc

    import comfy as cu
    from _common import ffmpeg
    from gen import image_dims, ref_prompt
    if a.aspect:
        size = cu.size_for(a.aspect)
    elif a.edit:
        w, h = image_dims(refs[0])
        size = cu.size_for(f"{w}:{h}")
    else:
        size = (1024, 1024)
    seed = a.seed if a.seed is not None else random.randrange(1, 2**31)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{a.name}_{time.strftime('%Y%m%d-%H%M%S')}.png"
    n = 2
    while target.exists():
        target = out / f"{a.name}_{time.strftime('%Y%m%d-%H%M%S')}-{n}.png"
        n += 1
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(sys.stderr):   # stdout gehört dem Pfad
        try:
            if a.edit:
                prompt = (f"Edit <image1>: {a.prompt} Keep everything not mentioned in <image1> exactly as it is."
                          + (" The further images are references for the change." if len(refs) > 1 else ""))
                raw = cu.make_edit(Path(td), "single", target.stem, prompt, refs, size, seed)
            elif refs:
                raw = cu.make_edit(Path(td), "single", target.stem, ref_prompt(len(refs)) + a.prompt, refs, size, seed)
            else:
                raw = cu.make_image(Path(td), "single", target.stem, a.prompt, size, seed)
            ffmpeg(["-i", str(raw), "-frames:v", "1", str(target)], "Bild ablegen")
        except SystemExit:
            return 2
        print(f"Seed {seed}, {size[0]}x{size[1]}")
    print(target)
    return 0


def check_quiet() -> int:
    with contextlib.redirect_stdout(sys.stderr):
        return check()


if __name__ == "__main__":
    sys.exit(main())
