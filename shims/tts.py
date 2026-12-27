#!/usr/bin/env python3
"""Ersatz für Opuscars tts.py und tts_zh.py: Alle Sprecher kommen von ElevenLabs (tools/voice.py). Eingehängt von scripts/setup.sh.
Aufruf wie gehabt: tts.py lines.json out_dir  (24-kHz-WAV je Zeile, dur.json; zusätzlich words.json mit Wortzeiten)"""
import os, sys
T = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3, "tools"))
args, rest, skip = sys.argv[1:], [], False
for a in args:
    if skip: skip = False
    elif a in ("--voice", "--rate", "--pitch"): skip = True; print(f"tts: {a} gilt nur für edge-tts und wird übergangen", file=sys.stderr)
    elif a.startswith(("--voice=", "--rate=", "--pitch=")): print(f"tts: {a} wird übergangen", file=sys.stderr)
    else: rest.append(a)
os.execv(sys.executable, [sys.executable, os.path.join(T, "voice.py"), *rest, "--rate", "24000"])
