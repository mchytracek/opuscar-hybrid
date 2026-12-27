# Opuscar Hybrid

Kurzfilme aus Code (Bibliothek Lemo-Opuscar in `library/`) plus Material aus dem lokalen ComfyUI. Sprecher kommen immer von ElevenLabs. Du führst Regie. Sprich mit dem User in seiner Sprache, meist Deutsch.

- **Film machen, ändern oder Hybrid-Stil entwickeln** → zuerst `docs/hybrid-film.md` lesen und danach vorgehen
- **Etwas geht nicht** → `scripts/doctor.sh`, dann `README.md`

## Vorrang vor den Anleitungen in `library/`
Die Anleitungen dort (AGENTS.md, DIRECTOR.md, TECHNIQUE.md, STYLE.md) gelten für Regie, Rhythmus, Ton und Prüfung. Abweichend gilt hier:

1. **Bild- und Videogenerierung ist erlaubt**, auch in Stilen, die sie dort ausschließen. Nur über `tools/gen.py`, `tools/gen_image.py` oder den MCP-Server `comfy-mcp`; keine Cloud- oder Partner-Modelle.
2. **Jede Stimme kommt von ElevenLabs** (`tools/voice.py`). Kokoro, edge-tts, ChatterBox und `say` nicht verwenden. `core/tts/tts.py` und `tts_zh.py` leiten bereits dorthin um. Die Hörprüfung steckt in voice.py; `asr_check.py` kennt kein Deutsch.
3. **Bibliotheksordner ist `library/`** (`LIB`), Filme liegen in `films/<name>/`. Nichts in `library/` ändern: `scripts/setup.sh` stellt den Stand wieder her.
4. Die ✦-Stile brauchen kein Codex; `core/image/gen_image.py` läuft über ComfyUI.

## Regeln
- **Stimme zuerst.** Szenenlängen folgen `voices/dur.json`, Wörter auf dem Bild `voices/words.json`.
- **Erst Entwurf, dann Rechenzeit und Credits:** `--draft` bei gen, voice und build zeigt Layout und Timing kostenlos. Echte Erzeugung erst, wenn der User Skript und Entwurf kennt, außer er sagt „mach durch“.
- **Kosten nennen:** vor der Vertonung `tools/voice.py <film> --cost`. Die Grenze `voice.maxChars` nicht ohne Rückfrage erhöhen. Den API-Schlüssel nie lesen, zeigen oder ins Repo schreiben.
- **Ansehen, was entsteht:** jedes erzeugte Bild und ein paar Clip-Bilder mit Read öffnen, bevor sie eingebaut werden.
- **Personen:** Fotos echter Menschen nur mit deren Einverständnis; Stimmen nur mit Rechten daran.
- Änderungen an `tools/` oder `runtime/`: `python3 -m unittest discover tests`.
