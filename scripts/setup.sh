#!/usr/bin/env bash
# Holt die Opuscar-Bibliothek in fester Version nach library/, hängt ComfyUI und ElevenLabs ein, installiert Pakete.
#   scripts/setup.sh              einrichten (wiederholbar)
#   scripts/setup.sh --music      zusätzlich numba für gezupfte Saiten
#   scripts/setup.sh --no-deps    nur Bibliothek und Einhängen
#   scripts/setup.sh --update     Bibliothek auf den neuesten Stand (schreibt library.lock, bitte committen)
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=https://github.com/lemomo-ai/lemo-opuscar.git
LIB=$PWD/library; tier=(); deps=1; update=0
for a in "$@"; do case $a in --music) tier+=(music);; --no-deps) deps=0;; --update) update=1;; *) echo "unbekannt: $a"; exit 2;; esac; done
command -v git >/dev/null || { echo "✖ git fehlt"; exit 1; }

if [ ! -d "$LIB/.git" ]; then
  git init -q "$LIB"; git -C "$LIB" remote add origin "$REPO"
fi
if [ $update = 1 ]; then want=$(git ls-remote "$REPO" refs/heads/main | cut -f1); else want=$(cat library.lock); fi
[ -n "$want" ] || { echo "✖ keine Version bekannt (library.lock leer oder offline)"; exit 1; }
if [ "$(git -C "$LIB" rev-parse -q --verify HEAD 2>/dev/null || true)" != "$want" ]; then
  echo "↓ Opuscar ${want:0:8}"
  git -C "$LIB" sparse-checkout set --no-cone '/*' '!/styles/*/demo/' '!/styleboard/' '!/docs/readme/' '!/docs/cover.jpg' '!/styles/*/poster.jpg'
  git -C "$LIB" fetch -q --depth 1 --filter=blob:none origin "$want"
  git -C "$LIB" checkout -q -f "$want"
fi
if [ $update = 1 ]; then echo "$want" > library.lock; fi

# Einhängen: Diese drei Dateien der Bibliothek leiten an tools/ weiter
for f in core/image/gen_image.py core/tts/tts.py core/tts/tts_zh.py; do
  [ -f "$LIB/$f" ] || { echo "✖ $f gibt es in dieser Opuscar-Version nicht mehr: Einhängen prüfen (shims/)"; exit 1; }
done
cp shims/gen_image.py "$LIB/core/image/gen_image.py"
cp shims/tts.py "$LIB/core/tts/tts.py"
cp shims/tts.py "$LIB/core/tts/tts_zh.py"

if [ $deps = 1 ]; then LEMO_OPUSCAR_HOME="$LIB" sh "$LIB/plugin/skills/lemo-opuscar/scripts/setup.sh" deps ${tier[@]+"${tier[@]}"}; fi
echo "✔ Bibliothek ${want:0:8} bereit. Prüfen: scripts/doctor.sh"
