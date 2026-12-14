"""Pixel-Flagge: Ein Ball fliegt über eine grob verpixelte Flagge; jede Kachel,
die er trifft, zerfällt in 4 feinere Kacheln. Am Ende: Auflösung + Name.
Aufruf: python3 pixel_flagge.py flag.png "NAME" out.mp4 [seed]
"""
import math, os, random, subprocess, sys, wave
import numpy as np, cv2
import cairocffi as cairo

FLAG, NAME, OUT = sys.argv[1:4]; SEED = int(sys.argv[4]) if len(sys.argv) > 4 else 5
random.seed(SEED); np.random.seed(SEED)
W, H, FPS, SR = 1080, 1920, 60, 44100
PLAY, END = 13.0, 2.5
DMAX = 7

src = cv2.imread(FLAG)
FW = 960; FH = int(round(FW * src.shape[0] / src.shape[1]))
flag = cv2.resize(src, (FW, FH), interpolation=cv2.INTER_AREA)
X0, Y0 = (W - FW) // 2, 1000 - FH // 2
integ = cv2.integral(flag.astype(np.float64))
def mean_col(x, y, w, h):
    s = integ[y + h, x + w] - integ[y, x + w] - integ[y + h, x] + integ[y, x]
    return s / (w * h)

leaves = {}
def tile(d, ix, iy):
    w, h = FW / 2 ** d, FH / 2 ** d
    x, y = int(round(ix * w)), int(round(iy * h)); x2, y2 = int(round((ix + 1) * w)), int(round((iy + 1) * h))
    return (x, y, x2 - x, y2 - y)
for ix in range(2):
    for iy in range(2):
        leaves[(1, ix, iy)] = 0.0
def find(px, py):
    for d in range(DMAX + 1):
        k = (d, int(px / (FW / 2 ** d)), int(py / (FH / 2 ** d)))
        if k in leaves: return k
    return None

R = 13
pos = np.array([FW * random.uniform(0.3, 0.7), FH * random.uniform(0.3, 0.7)])
a0 = random.uniform(0, 2 * math.pi); speed = 820
vel = np.array([math.cos(a0), math.sin(a0)]) * speed
SUB = 6; dt = 1 / FPS / SUB; t = 0.0; last_split = -1
splits = []; frames = []; trail = []
while t < PLAY:
    for _ in range(SUB):
        t += dt; pos = pos + vel * dt
        if pos[0] < R or pos[0] > FW - R: vel[0] *= -1; pos[0] = min(max(pos[0], R), FW - R)
        if pos[1] < R or pos[1] > FH - R: vel[1] *= -1; pos[1] = min(max(pos[1], R), FH - R)
        k = find(*pos)
        if k and k[0] < DMAX and t - last_split > 0.055:
            d, ix, iy = k; del leaves[k]
            for a in range(2):
                for b in range(2): leaves[(d + 1, ix * 2 + a, iy * 2 + b)] = t
            splits.append((t, d + 1)); last_split = t
            # kleine Richtungsänderung -> Ball "prallt" an der Kachel
            r_ = random.uniform(-0.5, 0.5); c, s_ = math.cos(r_), math.sin(r_)
            vel = np.array([vel[0] * c - vel[1] * s_, vel[0] * s_ + vel[1] * c])
    trail.append(pos.copy()); trail = trail[-12:]
    frames.append((t, pos.copy(), list(trail), dict(leaves), len(splits)))
total_splits = len(splits)
print("Splits:", total_splits, "Kacheln:", len(leaves))

surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); cr = cairo.Context(surf)
buf = np.ndarray((H, W, 4), np.uint8, buffer=surf.get_data())
ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
                       "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                       "-pix_fmt", "yuv420p", f"/tmp/_pv_{os.getpid()}.mp4"], stdin=subprocess.PIPE)
# Hintergrund einmal vorbereiten
bgimg = np.zeros((H, W, 4), np.uint8)
grad = np.linspace(0, 1, H)[:, None]
bgimg[..., 0] = (40 + 30 * grad).astype(np.uint8); bgimg[..., 1] = (18 + 14 * grad).astype(np.uint8)
bgimg[..., 2] = (10 + 8 * grad).astype(np.uint8); bgimg[..., 3] = 255
for x in range(0, W, 54): bgimg[:, x, :3] = bgimg[:, x, :3] * 0.8 + 12
for y in range(0, H, 54): bgimg[y, :, :3] = bgimg[y, :, :3] * 0.8 + 12

def txt(s_, x, y, size, rgba, bold=True):
    cr.select_font_face("Poppins", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size); e = cr.text_extents(s_); cr.move_to(x - e[2] / 2 - e[0], y); cr.set_source_rgba(*rgba); cr.show_text(s_)

def draw_flag(lv, tn):
    canvas = np.zeros((FH, FW, 3), np.uint8)
    for (d, ix, iy), born in lv.items():
        x, y, w, h = tile(d, ix, iy)
        col = mean_col(x, y, w, h)
        age = tn - born
        if born > 0 and age < 0.25: col = col + (255 - col) * 0.55 * (1 - age / 0.25)   # Aufblitzen
        cv2.rectangle(canvas, (x, y), (x + w - 1, y + h - 1), tuple(int(c) for c in col), -1)
        if w > 6: cv2.rectangle(canvas, (x, y), (x + w - 1, y + h - 1), tuple(int(c * 0.82) for c in col), 1)
    return canvas

def frame_base(canvas, pct, pct_col):
    buf[:] = bgimg
    buf[Y0:Y0 + FH, X0:X0 + FW, :3] = canvas
    cr.new_path(); cr.set_source_rgba(1, 1, 1, 0.25); cr.set_line_width(3); cr.rectangle(X0 - 2, Y0 - 2, FW + 4, FH + 4); cr.stroke()
    txt(f"{int(round(pct * 100))}%", W / 2, 520, 120, (*pct_col, 1))
    txt("PIXEL FLAG: WHICH COUNTRY?", W / 2, 590, 38, (1, 0.3, 0.35, 1))
    txt("Guess it before 100%", W / 2, 400, 36, (1, 1, 1, 0.65), False)

for (tn, p, tr, lv, ns) in frames:
    frame_base(draw_flag(lv, tn), ns / total_splits * 0.97, (0.85, 0.88, 0.95))
    for i, q in enumerate(tr):
        a = (i + 1) / len(tr)
        cr.new_path(); cr.set_source_rgba(0.4, 0.95, 1, 0.35 * a); cr.arc(X0 + q[0], Y0 + q[1], R * a * 0.8, 0, 6.283); cr.fill()
    gx, gy = X0 + p[0], Y0 + p[1]
    g = cairo.RadialGradient(gx, gy, 0, gx, gy, 50); g.add_color_stop_rgba(0, 0.4, 0.95, 1, 0.75); g.add_color_stop_rgba(1, 0.2, 0.8, 1, 0)
    cr.new_path(); cr.set_source(g); cr.arc(gx, gy, 50, 0, 6.283); cr.fill()
    cr.new_path(); cr.set_source_rgb(0.85, 1, 1); cr.arc(gx, gy, R, 0, 6.283); cr.fill()
    ff.stdin.write(bytes(surf.get_data()))

last_canvas = draw_flag(frames[-1][3], 99)
for i in range(int(END * FPS)):
    a = min(1, i / 25)
    canvas = cv2.addWeighted(last_canvas, 1 - a, flag, a, 0)
    frame_base(canvas, 0.97 + 0.03 * a, (0.85 + 0.15 * a * 0 - 0.55 * a, 0.88 + 0.12 * a, 0.95 - 0.4 * a))
    sc = 0.7 + 0.3 * min(1, i / 15)
    txt(NAME.upper(), W / 2, Y0 + FH + 170, 110 * sc, (1, 1, 1, a))
    ff.stdin.write(bytes(surf.get_data()))
ff.stdin.close(); ff.wait()

dur = PLAY + END + 0.3; audio = np.zeros(int(dur * SR))
L = int(0.22 * SR); tt = np.arange(L) / SR
scale = [261.63, 293.66, 329.63, 392.0, 440.0, 523.25, 587.33, 659.25, 783.99, 880.0]
for n, (ts, d) in enumerate(splits):
    f0 = scale[(d * 2 + n % 3) % len(scale)]
    tone = (np.sin(2 * np.pi * f0 * tt) + 0.4 * np.sin(4 * np.pi * f0 * tt)) * np.exp(-tt * 22) * 0.3
    i0 = int(ts * SR); seg = audio[i0:i0 + L]; seg += tone[:len(seg)]
tw = np.arange(int(2 * SR)) / SR
i0 = int(PLAY * SR); seg = audio[i0:i0 + len(tw)]
seg += (sum(np.sin(2 * np.pi * f * tw) for f in (523.25, 659.25, 783.99, 1046.5)) * np.exp(-tw * 2) * 0.15)[:len(seg)]
audio = np.clip(audio / max(1e-6, np.abs(audio).max()) * 0.9, -1, 1)
with wave.open(f"/tmp/_pa_{os.getpid()}.wav", "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((audio * 32767).astype(np.int16).tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/_pv_{os.getpid()}.mp4", "-i", f"/tmp/_pa_{os.getpid()}.wav", "-c:v", "copy",
                "-c:a", "aac", "-shortest", OUT], check=True)
print("fertig:", OUT)
