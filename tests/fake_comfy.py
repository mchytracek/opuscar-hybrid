#!/usr/bin/env python3
"""Nachgebaute comfy-cli für die Tests: prüft Slot-Adressen gegen die echten Workflow-Dateien und liefert Testmedien."""
import json, os, subprocess, sys
from pathlib import Path
D = Path(os.environ["FAKE_COMFY_DIR"]); args = [a for a in sys.argv[1:] if a != "--json"]


def reply(ok, **kw):
    print(json.dumps({"type": "envelope", "ok": ok, **kw})); sys.exit(0 if ok else 1)


def note(**kw):
    with open(D / "log.jsonl", "a") as f: f.write(json.dumps(kw) + "\n")


if args[0] == "upload":
    assert Path(args[1]).is_file(); note(cmd="upload", file=Path(args[1]).name); reply(True)
if args[:2] == ["workflow", "set-slot"]:
    f = Path(args[2]); w = json.loads(f.read_text()); nodes = {str(n["id"]): n for n in w["nodes"]}; pairs = {}
    for p in args[3:]:
        addr, val = p.split("=", 1); nid, field = addr.split(".", 1)
        if nid not in nodes: reply(False, error=f"Node {nid} fehlt in {f.name}")
        pairs[addr] = val
    w["_slots"] = pairs; f.write_text(json.dumps(w)); note(cmd="slots", file=f.name, slots=pairs); reply(True)
if args[0] == "run":
    w = json.loads(Path(args[args.index("--workflow") + 1]).read_text()); s = w["_slots"]
    types = {n["type"] for n in w["nodes"]}; note(cmd="run", slots=s)
    n = len(list(D.glob("out_*")))
    if "320.value" in s: out, src = D / f"out_{n}.mp4", f"testsrc2=s={s['320.value_2']}x{s['320.value_3']}:r=25:d={s['320.value_4']}"
    elif "94.tags" in s: out, src = D / f"out_{n}.wav", f"sine=f=220:r=44100:d={s['98.seconds']}"
    elif "17.image" in s: out, src = D / f"out_{n}.png", "testsrc2=s=300x400,format=rgba,geq=r='r(X\\,Y)':g='g(X\\,Y)':b='b(X\\,Y)':a='255*between(X\\,60\\,240)*between(Y\\,40\\,380)'"
    else:
        W, H = (s["57.width"], s["57.height"]) if "57.width" in s else (s["459.width"], s["459.height"])
        out, src = D / f"out_{n}.png", f"testsrc2=s={W}x{H}"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", src, *(["-frames:v", "1"] if out.suffix == ".png" else []), str(out)], check=True)
    reply(True, data={"status": "completed", "outputs": [str(out)]})
reply(False, error="unbekannt: " + " ".join(args))
