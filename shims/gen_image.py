#!/usr/bin/env python3
"""Ersatz für Opuscars Codex-Bildgenerator: leitet an tools/gen_image.py (ComfyUI) weiter. Eingehängt von scripts/setup.sh."""
import os, sys
T = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[os.pardir] * 3, "tools"))
os.execv(sys.executable, [sys.executable, os.path.join(T, "gen_image.py"), *sys.argv[1:]])
