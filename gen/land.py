"""Erzeugt ein 'Errate das Land'-Video: Ein Ball prallt im Landesumriss herum,
die Grenze wird nur dort sichtbar, wo der Ball sie trifft.
Aufruf: python3 border_ball.py ISO3 "Anzeigename" out.mp4 [seed]
"""
import json, math, os, random, subprocess, sys, wave
import numpy as np
import cairocffi as cairo
from shapely.geometry import shape, Point
from shapely.ops import unary_union

ISO, NAME, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
SEED = int(sys.argv[4]) if len(sys.argv) > 4 else 7
random.seed(SEED); np.random.seed(SEED)

W, H, FPS = 1080, 1920, 60
PLAY_S, END_S = 13.0, 2.5          # Spielzeit, danach Auflösung
BG = (0.035, 0.045, 0.085)
RED = (1.0, 0.16, 0.24)
SR = 44100

# ---------- Geometrie ----------
import os
feats = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "countries.geojson")))["features"]
f = next(x for x in feats if x["properties"]["ADM0_A3"] == ISO)
geom = shape(f["geometry"])
polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
main = max(polys, key=lambda p: p.area)            # Ball lebt im grössten Teil
lat0 = main.centroid.y
k = math.cos(math.radians(lat0))
def proj(x, y): return (x * k, -y)

ring = np.array([proj(*c) for c in main.exterior.coords])
minx, miny = ring.min(0); maxx, maxy = ring.max(0)
box = 860
s = min(880 / (maxx - minx), 900 / (maxy - miny))
cx, cy = W / 2, 1120
off = np.array([cx - (minx + maxx) / 2 * s, cy - (miny + maxy) / 2 * s])
pts = ring * s + off

# Ring in kurze Segmente zerlegen (gleichmässig ~5 px)
segs = []
for a, b in zip(pts[:-1], pts[1:]):
    L = np.linalg.norm(b - a); n = max(1, int(L / 5))
    for i in range(n):
        segs.append((a + (b - a) * i / n, a + (b - a) * (i + 1) / n))
A = np.array([p[0] for p in segs]); B = np.array([p[1] for p in segs])
seglen = np.linalg.norm(B - A, axis=1); total = seglen.sum()
mid = (A + B) / 2
hit_t = np.full(len(segs), -1.0)                    # Zeitpunkt der Aufdeckung

from shapely.geometry import Polygon
inner = Polygon(pts)

# ---------- Physik ----------
R_BALL, REVEAL_R = 9.0, 55.0
start = None
for _m in (60, 40, 25, 15, 10, 0):                 # schmale Länder (z. B. Chile)
    _g = inner.buffer(-_m) if _m else inner
    if not _g.is_empty:
        start = _g.representative_point(); break
pos = np.array([start.x, start.y], float)
ang = random.uniform(0, 2 * math.pi)
speed = 900.0                                        # px/s
vel = np.array([math.cos(ang), math.sin(ang)]) * speed
SUB = 8
hits = []                                            # (zeit, x, y)
trail = []

def closest(p):
    ab = B - A; t = np.clip(((p - A) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-9), 0, 1)
    c = A + ab * t[:, None]; d = np.linalg.norm(p - c, axis=1)
    i = int(d.argmin()); return i, d[i], c[i]

frames_play = int(PLAY_S * FPS)
state = []
t = 0.0; dt = 1 / FPS / SUB; last_hit = -1
done_at = None
for fr in range(frames_play):
    for _ in range(SUB):
        t += dt
        new = pos + vel * dt
        i, d, c = closest(new)
        if d < R_BALL or not inner.contains(Point(*new)):
            n = new - c; nn = np.linalg.norm(n)
            if nn < 1e-6 or not inner.contains(Point(*new)):
                n = pos - c; nn = np.linalg.norm(n)
            n = n / max(nn, 1e-6)
            if np.dot(vel, n) < 0:
                vel = vel - 2 * np.dot(vel, n) * n
                rot = random.uniform(-0.18, 0.18)          # kleine Zufallsabweichung gegen Endlosschleifen
                cr, sr = math.cos(rot), math.sin(rot)
                vel = np.array([vel[0] * cr - vel[1] * sr, vel[0] * sr + vel[1] * cr])
                speed = min(speed * 1.015, 1500); vel = vel / np.linalg.norm(vel) * speed
                near = np.linalg.norm(mid - c, axis=1) < REVEAL_R
                newly = near & (hit_t < 0)
                hit_t[newly] = t
                hits.append((t, c[0], c[1], int(newly.sum())))
            new = pos + vel * dt
            if not inner.contains(Point(*new)):
                new = pos
        pos = new
    pct = seglen[hit_t >= 0].sum() / total
    trail.append(pos.copy()); trail = trail[-14:]
    state.append((t, pos.copy(), list(trail), hit_t.copy(), pct))
    if pct >= 0.96 and done_at is None:
        done_at = fr
        break
print("Abdeckung", round(pct * 100), "% nach", round(t, 1), "s, Treffer", len(hits))

# ---------- Rendering ----------
surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
cr = cairo.Context(surf)
stars = [(random.uniform(0, W), random.uniform(0, H), random.uniform(0.3, 1.2)) for _ in range(140)]

def text_center(txt, y, size, rgb, alpha=1.0, font="Poppins"):
    cr.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    ext = cr.text_extents(txt)
    cr.move_to(W / 2 - ext[2] / 2 - ext[0], y)
    cr.set_source_rgba(*rgb, alpha); cr.show_text(txt)

def draw_borders(tnow, hit_arr, reveal_all=0.0):
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for glow, wdt, a_mul in ((1, 16, 0.10), (1, 8, 0.22), (0, 4.5, 1.0)):
        for j in range(len(segs)):
            ht = hit_arr[j]
            if ht < 0 and reveal_all <= 0: continue
            if ht < 0:
                col, a = RED, reveal_all
            else:
                age = tnow - ht
                f = min(1, age / 0.6)                        # frisch = weiss, dann rot
                col = tuple(1 * (1 - f) + RED[i] * f for i in range(3))
                a = min(1, age / 0.08)
            cr.set_source_rgba(*col, a * a_mul); cr.set_line_width(wdt)
            cr.move_to(*A[j]); cr.line_to(*B[j]); cr.stroke()

def bg():
    cr.set_source_rgb(*BG); cr.paint()
    g = cairo.RadialGradient(W / 2, cy, 50, W / 2, cy, 700)
    g.add_color_stop_rgba(0, 0.12, 0.10, 0.30, 0.35); g.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.set_source(g); cr.paint()
    for x, y, r in stars:
        cr.set_source_rgba(1, 1, 1, 0.25); cr.arc(x, y, r, 0, 6.283); cr.fill()

ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra",
                       "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                       "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", f"/tmp/_v_{os.getpid()}.mp4"],
                      stdin=subprocess.PIPE)

def header(pct, col):
    text_center("GUESS THE COUNTRY", 360, 46, (0.85, 0.85, 0.95), 0.9)
    text_center(f"{int(round(pct * 100))}%", 500, 130, col)
    text_center("HARD MODE: NO BORDERS", 580, 40, RED)

for (tn, p, tr, harr, pct) in state:
    bg(); header(pct, RED)
    draw_borders(tn, harr)
    for i, q in enumerate(tr):                              # Schweif
        a = (i + 1) / len(tr)
        cr.set_source_rgba(1, 0.3, 0.35, 0.25 * a); cr.arc(q[0], q[1], R_BALL * a, 0, 6.283); cr.fill()
    g = cairo.RadialGradient(p[0], p[1], 0, p[0], p[1], 40)
    g.add_color_stop_rgba(0, 1, 0.3, 0.35, 0.55); g.add_color_stop_rgba(1, 1, 0.2, 0.3, 0)
    cr.set_source(g); cr.arc(p[0], p[1], 40, 0, 6.283); cr.fill()
    cr.set_source_rgb(1, 0.92, 0.94); cr.arc(p[0], p[1], R_BALL * 0.7, 0, 6.283); cr.fill()
    for (ht, hx, hy, _) in hits:                            # Aufprall-Ring
        age = tn - ht
        if 0 <= age < 0.35:
            cr.set_source_rgba(1, 1, 1, 0.8 * (1 - age / 0.35)); cr.set_line_width(3)
            cr.arc(hx, hy, 12 + age * 120, 0, 6.283); cr.stroke()
    ff.stdin.write(bytes(surf.get_data()))

t_end = state[-1][0]; harr = state[-1][3]
for i in range(int(END_S * FPS)):
    a = min(1, i / 20)
    bg(); header(1.0, (0.3, 1.0, 0.55))
    draw_borders(t_end + i / FPS, harr, reveal_all=a)
    # andere Landesteile (Inseln) dazu
    for poly in polys:
        if poly is main: continue
        rp = np.array([proj(*c) for c in poly.exterior.coords]) * s + off
        cr.set_source_rgba(*RED, a); cr.set_line_width(3)
        cr.move_to(*rp[0]); [cr.line_to(*q) for q in rp[1:]]; cr.close_path(); cr.stroke()
    sc = min(1, i / 15)
    text_center(NAME.upper(), 1760, 110 * (0.6 + 0.4 * sc), (1, 1, 1), a)
    ff.stdin.write(bytes(surf.get_data()))
ff.stdin.close(); ff.wait()

# ---------- Ton: Ping pro Treffer ----------
dur = state[-1][0] + END_S + 0.2
audio = np.zeros(int(dur * SR))
base = [523.25, 587.33, 659.25, 783.99, 880.0, 987.77, 1046.5]
for n, (ht, _, _, newc) in enumerate(hits):
    f0 = base[n % len(base)] * (1.0 if newc else 0.5)
    L = int(0.25 * SR); tt = np.arange(L) / SR
    tone = (np.sin(2 * np.pi * f0 * tt) + 0.3 * np.sin(4 * np.pi * f0 * tt)) * np.exp(-tt * 18) * (0.35 if newc else 0.15)
    i0 = int(ht * SR); audio[i0:i0 + L] += tone[:len(audio) - i0]
# Auflösungs-Akkord
i0 = int(state[-1][0] * SR); L = int(1.8 * SR); tt = np.arange(L) / SR
chord = sum(np.sin(2 * np.pi * f * tt) for f in (523.25, 659.25, 783.99, 1046.5)) * np.exp(-tt * 2.2) * 0.12
audio[i0:i0 + L] += chord[:len(audio) - i0]
audio = np.clip(audio / max(1, np.abs(audio).max()) * 0.9, -1, 1)
with wave.open(f"/tmp/_a_{os.getpid()}.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((audio * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/_v_{os.getpid()}.mp4", "-i", f"/tmp/_a_{os.getpid()}.wav",
                "-c:v", "copy", "-c:a", "aac", "-shortest", OUT], check=True)
print("fertig:", OUT)
