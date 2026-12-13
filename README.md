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

Regel: jedes Video ≥ 61 s. Kürzere werden mit `gen/mindestlaenge.py` hintereinander wiederholt.

## Ablauf eines Laufs
```bash
./setup.sh
BUFFER_API_KEY=... python3 pipeline/run.py
```
1. Gepostete Videos aus `state/state.json` + Branch `media` entfernen
2. Buffer-Warteschlange je Kanal auf 10 auffüllen (Gratis-Limit)
3. Fälliger Story-Teil (max. 1 pro Tag) + Simulationsformate im Wechsel
4. Videos auf Branch `media` (Force-Push, keine Historie) → Raw-Links für Buffer
5. `addToQueue` → Buffer postet zu den Slot-Zeiten

## Story weiterschreiben
Vor jedem Lauf prüfen: existiert `story/teile/teil_{letzter gepostet + 2}.json`?
Wenn nicht, nächsten Teil schreiben:
- Kontext: `story/serie.json` (Zusammenfassungen, offene Fragen)
- 10–12 Szenen, zusammen ca. 170–190 Wörter Erzähltext (≈ 61–70 s)
- Erste Szene kurzer Rückblick, letzte Szene Typ `end` mit Cliffhanger-Frage
- Nur Szenentypen aus `gen/story.py` verwenden (oder dort neue ergänzen)
- Stimmen: Erzähler `de-DE-FlorianMultilingualNeural` (Feld "voice" im Teil). Unheimliche Figur, Nachrichten,
  Stimmen hinter Türen: eigene Szene mit `"voice": "de-DE-KillianNeural"` (mind. 1–2 solche Szenen pro Teil)
- Danach Zusammenfassung in `serie.json` ergänzen
