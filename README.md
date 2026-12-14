# clips-upload – automatische Video-Fabrik

Erzeugt selbstständig Kurzvideos (alle ≥ 61 s) und reiht sie über Buffer auf
TikTok, Instagram (Reels) und YouTube (Shorts) ein.

## Formate
| Format | Skript | Inhalt |
|---|---|---|
| Errate das Land | `gen/land.py` | Ball deckt Landesgrenze auf |
| Pixel-Flagge | `gen/flagge.py` | Ball verfeinert verpixelte Flagge |
| Ringe + Melodie | `gen/ringe.py` | Kugeln fressen Ringe, jede Kollision = Note (gemeinfreie Melodien) |
| Kugelrennen 2.0 | `gen/rennen.py` | 9 Faktoren, automatisch ausgeglichene Duelle |
| Story-Serie | `gen/story.py` | Teil-Datei `story/teile/teil_NN.json` → Video mit KI-Stimme |

Sprache: Alle selbst erzeugten Videos, Bildtexte und Post-Texte sind **englisch**. Die Clips aus eigenen YouTube-Videos bleiben deutsch.

Regel: jedes Video ≥ 61 s. Kürzere werden mit `gen/mindestlaenge.py` hintereinander wiederholt.

## Ablauf eines Laufs
```bash
./setup.sh
BUFFER_API_KEY=... python3 pipeline/run.py
```
1. Gepostete Videos aus `state/state.json` + Branch `media` entfernen
2. Buffer-Warteschlange je Kanal auf 10 auffüllen (Gratis-Limit)
3. **Zuerst offene Clips** aus `state/clips.json` (Reihenfolge der Liste). Erst wenn keiner mehr offen ist:
   fälliger Story-Teil (max. 1 pro Tag) + Simulationsformate im Wechsel
4. Videos auf Branch `media` (Force-Push, keine Historie) → Raw-Links für Buffer
5. `addToQueue` → Buffer postet zu den Slot-Zeiten

## Story weiterschreiben
Vor jedem Lauf prüfen: existiert `story/teile/teil_{letzter gepostet + 2}.json`?
Wenn nicht, nächsten Teil schreiben:
- Kontext: `story/serie.json` (Zusammenfassungen, offene Fragen)
- 10–12 Szenen, zusammen ca. 170–190 Wörter Erzähltext (≈ 61–70 s)
- Erste Szene kurzer Rückblick, letzte Szene Typ `end` mit Cliffhanger-Frage
- Nur Szenentypen aus `gen/story.py` verwenden (oder dort neue ergänzen)
- **Sprache: Englisch** (ab Teil 2, Serientitel "The 13th Floor"): Erzähltext und alle Bildtexte (params) auf Englisch,
  ca. 150–190 Wörter
- Stimmen: Erzähler `en-US-AndrewMultilingualNeural` (Feld "voice" im Teil). Unheimliche Figur, Nachrichten,
  Stimmen hinter Türen: eigene Szene mit `"voice": "en-US-ChristopherNeural"` (mind. 1–2 solche Szenen pro Teil)
- Danach Zusammenfassung in `serie.json` ergänzen

## Clips aus eigenen Videos (Vorrang)
- `state/clips.json`: Liste der Clips mit Caption und Status `offen` → `eingereiht` → `gepostet`
- Die Videodateien liegen auf Branch `clips` (`<clip_id>.mp4`, 1080×1920, 30 fps, komprimiert)
- Neue Clips (z. B. aus OpusClip): HD exportieren, komprimieren
  (`ffmpeg -i in.mp4 -vf fps=30 -c:v libx264 -preset veryfast -crf 23 -maxrate 4M -bufsize 8M -c:a aac -b:a 128k out.mp4`),
  auf Branch `clips` legen und mit Status `offen` in `state/clips.json` eintragen
- Clips unter 61 s werden wie alle Videos mit `gen/mindestlaenge.py` wiederholt

## Hashtags
Jede Caption bekommt automatisch die meistgenutzten Hashtags ihres Genres aus `data/hashtags.json`
(plus `basis`: #fyp #viral #foryou). Hashtags in Captions/`clips.json` werden dabei ersetzt.
Clips: Genre über Feld `genre` am Clip oder oben in `state/clips.json` (Standard `essen`).
