# Hybrid-Film

Läuft `scripts/doctor.sh` nicht sauber durch, zuerst das klären. ComfyUI startet der User.

## 1. Auftrag
Einmal gebündelt fragen, nur was fehlt: Thema und Kernaussage, Länge, Format, Stil, eigenes Material (Fotos, Logo, Musik), Stimme. Vorgaben: 30–60 s, 1920×1080, `druckkollage`, Stimme aus `voice.json`.

**Stil wählen**
- `styles/druckkollage`: fertiger Hybrid-Stil mit lauffähigem Beispiel.
- Ein Stil aus `library/styles/`: dessen `STYLE.md` lesen und festlegen, was ComfyUI übernimmt (Tabelle unten).
- ✦-Stile der Bibliothek: nach deren `STYLE.md`, Bilder über `library/core/image/gen_image.py`.

## 2. Treatment
`python3 tools/new_film.py "<Titel>"`, dann in `films/<name>/TREATMENT.md` drei Bögen, die Wahl und die Tabelle „Wer zeichnet was“. Die Vorlage enthält den Beispielfilm: Szenen, Texte und Assets vollständig ersetzen, Bausteine behalten.

**Aufteilung**
| Nimm ComfyUI für | Nimm Code für |
|---|---|
| Landschaft, Räume, Material, Gesichter | Schrift, Zahlen, Diagramme, Karten, Logos |
| organische Bewegung ohne genauen Takt | alles, was auf ein Wort oder einen Schlag fällt |
| Figuren, die mehrfach vorkommen (`refs`) | Kamera, Schnitt, Licht, Partikel |

Faustregel: höchstens ein Drittel der Laufzeit aus Clips. Der Film darf nicht wie aneinandergereihte Modellvideos wirken.

## 3. Skript und Entwurf (kostenlos)
`lines.json` schreiben: ein Eintrag je Szene, Zahlen für die Stimme in `say` ausschreiben. `film.json` → `assets`. Dann:

```bash
python3 tools/gen.py <film> --draft
python3 tools/voice.py <film> --draft
python3 tools/build.py <film> --stills 1,4,8
python3 tools/build.py <film> --draft          # out/entwurf.mp4, Platzhalter sind markiert
```
Dem User Skript, Assetliste und Kosten (`voice.py <film> --cost`) zeigen. **Zustimmung abwarten**, außer er wollte es am Stück.

## 4. Stimme
`python3 tools/voice.py <film>`. Meldet das Werkzeug „Bitte anhören“, den Satz umformulieren oder `--only <id> --force`. Aussprache dauerhaft lösen: `voice.lexicon` (`{"DNS": "Deh-Enn-Ess"}`). Mehrere Rollen: `voice.cast`, dann `"voice": "<rolle>"` in der Zeile.

## 5. Material
`python3 tools/gen.py <film>`, zuerst nur Bilder (`--only`), ansehen, dann Clips. Auf dem Mac dauert ein Clip mehrere Minuten: im Hintergrund starten.
- Passt ein Bild nicht: Prompt schärfen oder `seed` ändern. Abhängige Clips werden von selbst neu erzeugt.
- Wiederkehrende Figur: erst ein Referenzbild, dann `"refs": ["<id>"]`.
- Clip: höchstens 7,5 s, eine Bewegung und eine Kamerabewegung im `motion`-Text. Dauert die Szene länger: `loop: 'pendel'` (Wasser, Rauch) oder Szene teilen, sonst bleibt das letzte Bild stehen.
- Anker auf den Bildern (Lampe, Hand) messen und im Code eintragen.

## 6. Szenen
`film.js`: `render(t)` hängt nur von `t` ab, `H.clip` braucht `await`. Zeitplan aus `dur.json`. Geräusche über `window.EV`, wichtige Texte über `window.TEXTS`. API: Kopf von `hybrid.js`. Alle Modellbilder mit demselben `tone`.

## 7. Prüfen und abgeben
`python3 tools/build.py <film>` bricht bei Platzhaltern und veralteten Assets ab. Vorher Kontaktbogen (alle 1–2 s) und Schnitte ansehen, danach `library/DIRECTOR.md` §11 durchgehen. Abgabe: `films/<name>/<slug>.mp4` und `untertitel_<sprache>.srt`.

## Neuer Hybrid-Stil
Nach `library/MY-STYLES.md` vorgehen, zusätzlich im `STYLE.md` festhalten: Tabelle „Wer zeichnet was“, `look`-Text, `tone`-Werte, erlaubte Clip-Verwendung. Ablage: `styles/<name>/`.
