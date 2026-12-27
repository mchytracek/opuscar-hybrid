# Opuscar Hybrid

> **Port von [lemomo-ai/lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar)**, gedacht für eine lokale ComfyUI-Umgebung. Unabhängiges Projekt, nicht vom Original-Team.

Kurzfilme, bei denen Claude Regie führt: Schrift, Diagramme, Kamera und Schnitt entstehen als Code mit [Lemo-Opuscar](https://github.com/lemomo-ai/lemo-opuscar), Bilder, Figuren, Clips und optional Musik im lokalen ComfyUI, alle Sprecher bei ElevenLabs.

## Einrichten (einmal)
```bash
scripts/setup.sh      # Opuscar in fester Version, Browser, Python-Pakete
scripts/doctor.sh     # prüft ffmpeg, ComfyUI, Workflows, ElevenLabs
```
Voraussetzungen: Node 20+, Python 3.11+ oder uv, ffmpeg 7+, comfy-cli, laufendes ComfyUI mit den Modellen aus `vidgen`.

Geteilt mit `vidgen`: der ElevenLabs-Schlüssel (`~/.config/vidgen/elevenlabs.env`) und die ComfyUI-Adresse (`~/.config/vidgen/env`, Vorgabe `http://127.0.0.1:8188`). Nur für dieses Repo: `.hybrid.env` mit `COMFYUI_URL=…`.

Optional, damit Claude ComfyUI auch direkt steuern kann (die Werkzeuge hier brauchen es nicht): `cp ../vidgen/.mcp.json .`

## Film machen
`claude` hier starten und sagen, worum es geht:

> Mach einen Film von 45 Sekunden darüber, wie Bienen den Weg nach Hause finden, im Stil Druckkollage.

Von Hand, mit dem mitgelieferten Beispiel:
```bash
python3 tools/new_film.py "Kennung"
python3 tools/gen.py kennung --draft && python3 tools/voice.py kennung --draft
python3 tools/build.py kennung --draft      # Entwurf mit Platzhaltern, kostenlos

python3 tools/voice.py kennung --cost       # Zeichen und Guthaben
python3 tools/voice.py kennung              # ElevenLabs
python3 tools/gen.py kennung                # ComfyUI
python3 tools/build.py kennung              # films/kennung/kennung.mp4
```

## Aufbau
| | |
|---|---|
| `films/<name>/` | ein Film: `film.json` (Assets), `lines.json` (Sprechtext), `film.js` (Szenen), `mix.py` (Ton). Medien sind nicht versioniert |
| `tools/` | `gen` ComfyUI · `voice` ElevenLabs · `build` Prüfung und Endfassung · `gen_image` Einzelbild · `elevenlabs` Stimmen suchen |
| `runtime/hybrid.js` | zeichnet Bilder, Figuren und Clips bildgenau in die Szene |
| `styles/` | eigene Hybrid-Stile |
| `docs/hybrid-film.md` | Arbeitsablauf, nach dem Claude vorgeht |
| `voice.json` | Standardstimme, Rollen, Zeichengrenze je Lauf |
| `shims/` | leiten Opuscars Codex-, Kokoro- und edge-tts-Aufrufe auf ComfyUI und ElevenLabs um |
| `library/` | Opuscar, nicht versioniert; Stand in `library.lock`, Update mit `scripts/setup.sh --update` |

Gesprochene Sätze und Assets werden nur neu erzeugt, wenn sich ihr Text, Prompt, Seed oder ein Vorgänger ändert.

## Lizenzen
Dieses Repo steht unter der [MIT-Lizenz](LICENSE). Ausgenommen sind Teile Dritter: die Schriften in `templates/film/fonts/` (OFL, Texte liegen daneben) und die Workflows in `comfy/workflows/`, die auf den offiziellen ComfyUI-Vorlagen beruhen und deren Bedingungen behalten.

Opuscars Code steht unter MIT, seine Anleitungen und Stilbeschreibungen unter CC BY-NC 4.0 (nicht kommerziell). Deshalb liegt die Bibliothek nicht in diesem Repo. Vor kommerzieller Nutzung die Lizenz dort prüfen. ElevenLabs: Aufnahmen aus dem kostenlosen Tarif sind nicht kommerziell nutzbar. Die Lizenzen der ComfyUI-Modelle gelten je Modell.
