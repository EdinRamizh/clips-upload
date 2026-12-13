#!/bin/bash
# Einmal pro Sitzung: Abhängigkeiten installieren (ca. 1-2 Min.)
set -e
pip install --break-system-packages -q numpy shapely cairocffi opencv-python-headless edge-tts 2>&1 | grep -v WARNING || true
python3 -c "import cairocffi, shapely, cv2, edge_tts; print('setup ok')"
fc-list | grep -qi poppins || echo "WARNUNG: Schrift Poppins fehlt"
which ffmpeg >/dev/null || echo "WARNUNG: ffmpeg fehlt"
