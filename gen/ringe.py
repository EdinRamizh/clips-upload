"""Kugel frisst Ringe: Jede Kollision zerstört Ringmaterial und spielt die
nächste Note einer gemeinfreien Melodie (Beethoven, Für Elise).
Aufruf: python3 ring_ball.py out.mp4 [seed]
"""
import math, os, random, subprocess, sys, wave
import numpy as np, cv2
import cairocffi as cairo

OUT = sys.argv[1]; SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 3
MELODY = sys.argv[3] if len(sys.argv) > 3 else "fuer_elise"
# Gemeinfreie Melodien (Komponisten > 70 Jahre tot / vor 1929 veröffentlicht)
MELODIES = {
 "fuer_elise": ("Für Elise", "E5 D#5 E5 D#5 E5 B4 D5 C5 A4 C4 E4 A4 B4 E4 G#4 B4 C5 E4 E5 D#5 E5 D#5 E5 B4 D5 C5 A4 "
                "C4 E4 A4 B4 E4 C5 B4 A4 B4 C5 D5 E5 G4 F5 E5 D5 F4 E5 D5 C5 E4 D5 C5 B4"),
 "ode_an_die_freude": ("Ode an die Freude", "E5 E5 F5 G5 G5 F5 E5 D5 C5 C5 D5 E5 E5 D5 D5 E5 E5 F5 G5 G5 F5 E5 D5 C5 C5 D5 E5 D5 C5 C5 "
                "D5 D5 E5 C5 D5 E5 F5 E5 C5 D5 E5 F5 E5 D5 C5 D5 G4 E5 E5 F5 G5 G5 F5 E5 D5 C5 C5 D5 E5 D5 C5 C5"),
 "jingle_bells": ("Jingle Bells", "E5 E5 E5 E5 E5 E5 E5 G5 C5 D5 E5 F5 F5 F5 F5 F5 E5 E5 E5 E5 D5 D5 E5 D5 G5 "
                "E5 E5 E5 E5 E5 E5 E5 G5 C5 D5 E5 F5 F5 F5 F5 F5 E5 E5 E5 G5 G5 F5 D5 C5"),
 "bergkoenig": ("In der Halle des Bergkönigs", "A4 B4 C5 D5 E5 C5 E5 D#5 B4 D#5 D5 A#4 D5 A4 B4 C5 D5 E5 C5 E5 A5 G5 E5 C5 E5 G5 "
                "E5 F#5 G#5 A5 B5 G#5 B5 C6 G#5 C6 B5 G#5 B5 E5 F#5 G#5 A5 B5 G#5 B5 C6 G#5 C6 B5"),
}
MEL_NAME, MEL_NOTES = MELODIES[MELODY]
random.seed(SEED); np.random.seed(SEED)
W, H, FPS = 1080, 1920, 60
CX, CY = 540, 960
R_IN, R_OUT = 150, 530
R_BALL, BLAST = 11, 34
MAX_S, SR = 38, 44100

# --- Ringband als Bild + Maske ---
yy, xx = np.mgrid[0:H, 0:W]
rr = np.hypot(xx - CX, yy - CY)
band = (rr >= R_IN) & (rr <= R_OUT)
alive = band.astype(np.uint8)
hue = ((rr - R_IN) / (R_OUT - R_IN) * 150 + 120) % 180          # Farbverlauf nach Radius
stripe = 0.82 + 0.18 * (np.sin(rr / 7.0) > 0)                    # feine Ringe
hsv = np.dstack([hue, np.full_like(hue, 200), np.clip(235 * stripe, 0, 255)]).astype(np.uint8)
color = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
BGc = np.array([16, 10, 10], np.uint8)
img = np.zeros((H, W, 4), np.uint8); img[..., :3] = BGc; img[..., 3] = 255
img[band, :3] = color[band]
total_alive = int(alive.sum())

# --- Physik ---
ang = random.uniform(0, 2 * math.pi)
pos = np.array([CX + 200 * math.cos(ang), CY + 200 * math.sin(ang)])
# Startposition ins Innere des Mittelkreises legen? Nein: Ball startet im Band -> Loch freimachen
cv2.circle(alive, (int(pos[0]), int(pos[1])), BLAST + 10, 0, -1)
cv2.circle(img, (int(pos[0]), int(pos[1])), BLAST + 10, (*map(int, BGc), 255), -1)
speed = 1250.0
balls = []
for k in range(3):
    d0 = random.uniform(0, 2 * math.pi)
    balls.append([pos.copy(), np.array([math.cos(d0), math.sin(d0)]) * speed, []])
SUB = 6; dt = 1 / FPS / SUB
hits = []; frames = []; t = 0.0; trail = []
offs = [(dx, dy) for dx in range(-R_BALL, R_BALL + 1) for dy in range(-R_BALL, R_BALL + 1) if dx * dx + dy * dy <= R_BALL * R_BALL]
offs = np.array(offs)

surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
buf = np.ndarray((H, W, 4), np.uint8, buffer=surf.get_data())
cr = cairo.Context(surf)
ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
                       "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                       "-pix_fmt", "yuv420p", f"/tmp/_rv_{os.getpid()}.mp4"], stdin=subprocess.PIPE)

def text_c(txt, x, y, size, rgba, weight=cairo.FONT_WEIGHT_BOLD):
    cr.select_font_face("Poppins", cairo.FONT_SLANT_NORMAL, weight); cr.set_font_size(size)
    e = cr.text_extents(txt); cr.move_to(x - e[2] / 2 - e[0], y); cr.set_source_rgba(*rgba); cr.show_text(txt)

def score(): return int(alive.sum() / 120)

end_frame = None
for fr in range(MAX_S * FPS):
    if fr > 0 and fr % (7 * FPS) == 0 and len(balls) < 8:
        src = balls[len(balls) % len(balls)][0].copy(); d0 = random.uniform(0, 2 * math.pi)
        balls.append([src, np.array([math.cos(d0), math.sin(d0)]) * speed, []])
    for _ in range(SUB):
      t += dt
      for b in balls:
        pos, vel = b[0], b[1]
        new = pos + vel * dt
        d = math.hypot(new[0] - CX, new[1] - CY)
        if d < R_IN + R_BALL:                                     # Mittelkreis
            n = (new - [CX, CY]) / d
            if np.dot(vel, n) < 0: vel = vel - 2 * np.dot(vel, n) * n
            new = pos + vel * dt
        elif d > R_OUT + 4 - R_BALL:                             # Aussenwand
            n = -(new - [CX, CY]) / d
            if np.dot(vel, n) < 0: vel = vel - 2 * np.dot(vel, n) * n
            new = pos + vel * dt
        else:
            px = (offs + new.astype(int))
            ok = (px[:, 0] >= 0) & (px[:, 0] < W) & (px[:, 1] >= 0) & (px[:, 1] < H)
            px = px[ok]; on = alive[px[:, 1], px[:, 0]] > 0
            if on.any():
                c = px[on].mean(0)
                n = new - c; nn = np.linalg.norm(n); n = n / max(nn, 1e-6)
                if np.dot(vel, n) < 0: vel = vel - 2 * np.dot(vel, n) * n
                rot = random.uniform(-0.12, 0.12)
                vel = np.array([vel[0] * math.cos(rot) - vel[1] * math.sin(rot), vel[0] * math.sin(rot) + vel[1] * math.cos(rot)])
                cxy = (int(c[0]), int(c[1]))
                cv2.circle(alive, cxy, BLAST, 0, -1)
                cv2.circle(img, cxy, BLAST, (*map(int, BGc), 255), -1)
                hits.append((t, c[0], c[1]))
                new = pos + vel * dt
        b[0], b[1] = new, vel
    for b in balls:
        b[2].append(b[0].copy()); b[2] = b[2][-10:]
    # --- Zeichnen ---
    buf[:] = img
    cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.35); cr.set_line_width(3); cr.arc(CX, CY, R_OUT + 6, 0, 6.283); cr.stroke()
    # Mittelkreis
    g = cairo.RadialGradient(CX, CY, R_IN - 30, CX, CY, R_IN + 25)
    g.add_color_stop_rgba(0, 1, 1, 1, 0); g.add_color_stop_rgba(0.55, 1, 1, 1, 0.9); g.add_color_stop_rgba(1, 1, 1, 1, 0)
    cr.set_source(g); cr.arc(CX, CY, R_IN + 25, 0, 6.283); cr.fill()
    cr.set_source_rgb(0.05, 0.04, 0.08); cr.arc(CX, CY, R_IN - 6, 0, 6.283); cr.fill()
    text_c(f"{score()}", CX, CY + 30, 84, (1, 1, 1, 1))
    for (ht, hx, hy) in hits[-30:]:
        age = t - ht
        if 0 <= age < 0.3:
            cr.set_source_rgba(1, 1, 1, 0.9 * (1 - age / 0.3)); cr.set_line_width(4)
            cr.new_path(); cr.arc(hx, hy, BLAST * (0.6 + age * 3), 0, 6.283); cr.stroke()
    for b in balls:
      pos, tr = b[0], b[2]
      for i, q in enumerate(tr):
        a = (i + 1) / len(tr)
        cr.new_path(); cr.set_source_rgba(0.5, 1, 0.7, 0.3 * a); cr.arc(q[0], q[1], R_BALL * a, 0, 6.283); cr.fill()
      g = cairo.RadialGradient(pos[0], pos[1], 0, pos[0], pos[1], 45)
      g.add_color_stop_rgba(0, 0.6, 1, 0.75, 0.7); g.add_color_stop_rgba(1, 0.3, 1, 0.6, 0)
      cr.new_path(); cr.set_source(g); cr.arc(pos[0], pos[1], 45, 0, 6.283); cr.fill()
      cr.new_path(); cr.set_source_rgb(0.9, 1, 0.95); cr.arc(pos[0], pos[1], R_BALL, 0, 6.283); cr.fill()
    text_c("Warte auf das Finale", W / 2, 300, 52, (1, 1, 1, 0.92))
    text_c(f"Jeder Treffer = eine Note · {MEL_NAME}", W / 2, 370, 34, (1, 1, 1, 0.6), cairo.FONT_WEIGHT_NORMAL)
    ff.stdin.write(bytes(surf.get_data()))
    if score() == 0:
        end_frame = fr; break

# Finale: Rest wird von innen nach aussen weggesprengt (1.2 s)
t_fin = t; NF = int(1.2 * FPS)
for i in range(NF):
    rad = R_IN + (R_OUT + 10 - R_IN) * (i + 1) / NF
    cv2.circle(alive, (CX, CY), int(rad), 0, -1); cv2.circle(img, (CX, CY), int(rad), (*map(int, BGc), 255), -1)
    cv2.circle(img, (CX, CY), int(R_IN), (*map(int, BGc), 255), -1)
    if i % 4 == 0: hits.append((t_fin + i / FPS, CX, CY))
    buf[:] = img
    cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.8 * (1 - i / NF)); cr.set_line_width(10); cr.arc(CX, CY, rad, 0, 6.283); cr.stroke()
    cr.new_path(); cr.set_source_rgb(0.05, 0.04, 0.08); cr.arc(CX, CY, R_IN - 6, 0, 6.283); cr.fill()
    text_c(f"{score()}", CX, CY + 30, 84, (1, 1, 1, 1))
    ff.stdin.write(bytes(surf.get_data()))
t = t_fin + NF / FPS
# Abschluss: 2 s
for i in range(2 * FPS):
    buf[:] = img
    cr.set_source_rgb(0.05, 0.04, 0.08); cr.arc(CX, CY, R_IN - 6, 0, 6.283); cr.fill()
    text_c(f"{score()}", CX, CY + 30, 84, (1, 1, 1, 1))
    text_c("Folge für mehr", W / 2, 300, 60, (1, 1, 1, min(1, i / 20)))
    text_c("Welcher Song als nächstes?", W / 2, 370, 36, (1, 1, 1, 0.7 * min(1, i / 20)), cairo.FONT_WEIGHT_NORMAL)
    ff.stdin.write(bytes(surf.get_data()))
ff.stdin.close(); ff.wait()
print("Treffer:", len(hits), "Restscore:", score(), "Dauer:", round(t, 1))

# --- Musik: Für Elise (gemeinfrei), eine Note pro Treffer ---
def hz(n):
    names = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "G#": -1, "A": 0, "A#": 1, "B": 2}
    return 440 * 2 ** ((names[n[:-1]] + (int(n[-1]) - 4) * 12) / 12)
mel = MEL_NOTES.split()
dur = t + 2.2
audio = np.zeros(int(dur * SR))
L = int(0.9 * SR); tt = np.arange(L) / SR
last = -1
for n, (ht, _, _) in enumerate(hits):
    if ht - last < 0.085: continue                 # Doppeltreffer nicht doppelt spielen
    last = ht
    f0 = hz(mel[n % len(mel)])
    tone = sum(a * np.sin(2 * np.pi * f0 * h * tt) for h, a in ((1, 1), (2, 0.45), (3, 0.2), (4, 0.1)))
    tone *= np.exp(-tt * 4.5) * np.minimum(1, tt / 0.004) * 0.3
    i0 = int(ht * SR); seg = audio[i0:i0 + L]; seg += tone[:len(seg)]
audio = np.clip(audio / max(1e-6, np.abs(audio).max()) * 0.85, -1, 1)
with wave.open(f"/tmp/_ra_{os.getpid()}.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((audio * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/_rv_{os.getpid()}.mp4", "-i", f"/tmp/_ra_{os.getpid()}.wav", "-c:v", "copy",
                "-c:a", "aac", "-shortest", OUT], check=True)
print("fertig:", OUT)
