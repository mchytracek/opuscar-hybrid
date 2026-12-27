#!/usr/bin/env bash
# Prüft alles, was ein Film braucht. Ändert nichts, erzeugt nichts, kostet nichts.
set -u
cd "$(dirname "$0")/.."
fail=0
ok(){ printf "  ✔ %s\n" "$*"; }; warn(){ printf "  ⚠ %s\n" "$*"; }; bad(){ printf "  ✖ %s\n" "$*"; fail=1; }
echo "System"
for b in git node python3 ffmpeg ffprobe; do command -v $b >/dev/null && ok "$b" || bad "$b fehlt"; done
python3 -c 'import sys; sys.exit(sys.version_info < (3,9))' || bad "Python 3.9 oder neuer nötig"
v=$(ffmpeg -version 2>/dev/null | sed -n '1s/^ffmpeg version n\{0,1\}\([0-9]*\)\..*/\1/p')
[ -z "$v" ] || [ "$v" -ge 7 ] || bad "ffmpeg $v ist zu alt, Opuscar braucht 7 oder neuer (brew upgrade ffmpeg)"
echo "Opuscar"
if [ -f library/AGENTS.md ]; then
  [ "$(git -C library rev-parse HEAD)" = "$(cat library.lock)" ] && ok "Version $(cut -c1-8 library.lock)" || bad "Version weicht von library.lock ab → scripts/setup.sh"
  cmp -s shims/gen_image.py library/core/image/gen_image.py && cmp -s shims/tts.py library/core/tts/tts.py && cmp -s shims/tts.py library/core/tts/tts_zh.py \
    && ok "ComfyUI und ElevenLabs eingehängt" || bad "nicht eingehängt → scripts/setup.sh"
  [ -d library/node_modules ] && [ -x library/.venv/bin/python ] && ok "Pakete" || bad "Pakete fehlen → scripts/setup.sh"
else bad "Bibliothek fehlt → scripts/setup.sh"; fi
echo "ComfyUI"
url=$(python3 tools/_common.py comfy-url)
command -v comfy >/dev/null && ok "comfy-cli" || bad "comfy-cli fehlt → uv tool install comfy-cli"
command -v comfy-mcp >/dev/null && ok "comfy-mcp" || warn "comfy-mcp fehlt (nur für direkte Steuerung aus Claude nötig)"
oi=$(mktemp); trap 'rm -f "$oi"' EXIT
if curl -sf -m 60 "$url/object_info" -o "$oi"; then
  ok "erreichbar: $url"
  for f in comfy/workflows/*.json; do
    r=$(comfy --json validate --workflow "$f" --input "$oi" 2>/dev/null | python3 -c '
import json, sys
env = [json.loads(l) for l in sys.stdin if l.startswith("{")]
d = next((e for e in reversed(env) if e.get("type") == "envelope"), {})
errs = (d.get("data") or {}).get("errors") or ([d["error"]] if d.get("error") else [])
media = (".wav", ".mp3", ".png", ".jpg", ".jpeg", ".webp")   # Eingabedateien kommen erst zur Laufzeit
errs = [e for e in errs if not (e.get("code") == "unknown_enum_value" and any(m in e.get("message", "") for m in media))]
print("ok" if d and not errs else (errs[0].get("message", "?")[:110] if errs else "nicht prüfbar"))' 2>/dev/null)
    [ "$r" = ok ] && ok "$(basename "$f" .json)" || warn "$(basename "$f" .json): ${r:-nicht prüfbar}"
  done
else bad "antwortet nicht auf $url → ComfyUI starten"; fi
echo "Stimme"
if python3 -c 'import sys; sys.path.insert(0,"tools"); import elevenlabs as e; sys.exit(not e.has_key())'; then
  python3 tools/elevenlabs.py quota 2>/dev/null | sed 's/^/  ✔ /' | grep . || warn "Schlüssel da, Kontingent nicht lesbar (offline oder Berechtigung „User: Lesen“ fehlt)"
else bad "kein ElevenLabs-Schlüssel (~/.config/vidgen/elevenlabs.env)"; fi
python3 -c 'import sys; sys.path.insert(0,"tools"); import speech_check as s; sys.exit(not s.stt_available())' && ok "whisper-cli (Hörprüfung)" || warn "whisper-cli oder Modell fehlt: Aufnahmen werden nicht auf Vollständigkeit geprüft"
exit $fail
