# ComfyUI-Workflows

Übernommen aus dem Repo `vidgen` (dort auf dem Mac Studio in Betrieb), UI-Format. `tools/comfy.py` setzt Werte über Slots `<node>.<feld>` in einer Arbeitskopie und startet sie mit comfy-cli; die Dateien hier bleiben unverändert.

| Datei | Zweck | Slots |
|---|---|---|
| `image_z_image_turbo` | Text → Bild | `57.text` `57.width` `57.height` `57.seed` · `9.filename_prefix` |
| `image_qwen_2_1_turbo_edit` | Bild ändern, 1 Eingabe | `459.prompt` `459.width` `459.height` `459.switch` `459.seed` · `470.image` · `461.filename_prefix` |
| `image_qwen_2_1_turbo_edit_ref` | mit Referenzen, bis 10 Bilder | wie oben, dazu `600.image` (weitere ergänzt das Werkzeug) |
| `image_birefnet_rmbg` | Freistellen → RGBA | `17.image` · `18.filename_prefix` |
| `video_ltx2_3_i2v` | Bild → Clip | `269.image` · `320.value` (Bewegung) `320.value_1` (Prompt erweitern) `320.value_2`/`_3` (Größe) `320.value_4` (Sekunden) `320.value_5` (fps) `320.noise_seed` · `75.filename_prefix` |
| `audio_ace_step1_5_xl_turbo` | Musik | `94.tags` `94.lyrics` `94.bpm` · `98.seconds` und `94.duration` (beide) · `109.value` (Seed) · `111.filename_prefix` |

**Eigenheiten**
- LTX-2.3 blendet die letzten rund 2 s nach Schwarz ab. Das Werkzeug erzeugt 3 s mehr und schneidet; nutzbar sind höchstens 7,5 s.
- Qwen Edit: `459.switch=true`, sonst übernimmt es die Größe des Eingabebilds und rechnet sehr lange. Bilder werden vorher auf 1536 px verkleinert.
- Mac: ComfyUI mit `--gpu-only` starten; fp8-Modelle laufen auf MPS nicht.

**Anderes Modell einsetzen:** Workflow hier ablegen, `comfy --json workflow slots <datei>`, dann die Zuordnung oben in `tools/comfy.py` ändern. `scripts/doctor.sh` prüft alle Dateien gegen das laufende ComfyUI.
