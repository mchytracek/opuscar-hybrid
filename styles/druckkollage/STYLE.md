# Druckkollage

Ein Arbeitstisch aus farbigem Papier. Bilder liegen darauf wie aus alten Magazinen gerissen: grob gerastert, in drei Druckfarben, mit hellem Schnittrand. Licht, Schrift und Diagramme zeichnet der Code darüber.

**Passt zu:** Erklärstücken, Geschichte, Technik, Porträts, kurzen Essays. **Passt nicht zu:** Produktfilmen mit exakten Farben, Oberflächen-Demos, sehr schnellen Musikclips.

## Wer zeichnet was
| ComfyUI | Code |
|---|---|
| Landschaften, Räume (`plate`) | Papierbögen, gerissene Streifen, Rahmen |
| Figuren, Dinge (`figure`) | Schnittrand, Schatten, Bewegung der Teile |
| Natur in Bewegung: Wasser, Rauch, Wolken (`clip`) | alles, was exakt sein muss: Zahlen, Diagramme, Karten, Takt |
| | jede Schrift und jedes Licht, das auf Ton oder Handlung reagiert |

## Feste Regeln
1. **Ein gemeinsamer Druck.** Jedes erzeugte Bild geht durch `tone`: dreistufige Farbkarte plus Raster (`cell` 7–8, `amount` .38–.45). Höchstens zwei Tonungen je Film (`DRUCK` für Figuren, `NACHT` für Vollbilder und Clips). Ein ungetontes Modellbild bricht den Stil sofort.
2. **Palette:** Nacht `#12233d`, Rot `#c4452f`, Creme `#f1e6cc`, Ocker `#e0a63a` nur für Licht, Tinte `#14161c`. Eine Bogenfarbe je Szene.
3. **Figuren sind Papierteile:** Schnittrand 9–12 px, ein Schatten, Bewegung als Ganzes (kippen, schieben, heben) in 12 Bildern/s. Nie verformen, nie weich einblenden.
4. **Clips laufen nur im Rahmen** oder vollflächig, mit `step: 12`. Höchstens ein Clip gleichzeitig.
5. **Schrift:** Bowlby One auf gerissenen Streifen, Wort für Wort zur Stimme (`words.json`); Courier Prime für Angaben. Keine Schrift aus dem Bildmodell.
6. **Schnitt:** Der nächste Bogen schiebt sich von rechts darüber (0,55 s, mit Papiergeräusch). Kein Überblenden.
7. **Ton:** Papier, Stempel, ein Klang der Sache selbst (hier: ein Ton je Blitz). Musik gezupft und sparsam, sie weicht der Stimme.

## Bild-Prompts
`look` in film.json hält den Druck zusammen, etwa: *Vintage mid-century offset print illustration, bold simplified shapes, strong light and shadow, limited palette of deep navy, brick red and warm cream, slightly coarse ink texture.*
Figuren: ein Motiv, ganze Silhouette, klare Haltung. Vollbilder: ruhige Fläche dort, wo Streifen liegen sollen.

## Stolpersteine
- Feine Zeichnung geht im Raster unter: im Prompt große Formen verlangen, `contrast` 1.1–1.2.
- Anker auf erzeugten Bildern (Laterne, Hand, Mund) sitzen jedes Mal woanders: nach dem Erzeugen messen und im Code eintragen.
- Dunkle Figur auf dunklem Bogen: Schnittrand breiter oder farbige Scheibe dahinter, nicht aufhellen.

Beispiel: `templates/film/` („Kennung“, rund 25 s).
