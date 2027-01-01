"""Story-Renderer: macht aus einer Teil-Datei (JSON) ein Video mit KI-Stimme,
2D-Szenen und Wort-Untertiteln.

Aufruf: python3 gen/story.py story/teile/teil_02.json out.mp4

Teil-Datei:
{
  "serie": "The 13th Floor", "teil": 2, "voice": "en-US-AndrewMultilingualNeural",
  "held": {"name": "Mira", "farbe": "e85d4a"},
  "scenes": [ {"type": "office", "text": "Erzähltext ...", "params": {...}, "sfx": ["boom@0.2", "ding@1.0"]},
              {"type": "phone", "voice": "en-US-ChristopherNeural", "text": "Du hast es vergessen, Mira.", ...}, ... ]
Stimmen: Erzähler en-US-AndrewMultilingualNeural (Standard). Unheimliche Figur / Nachrichten /
Stimmen hinter Türen: eigene Szene mit "voice": "en-US-ChristopherNeural".
}
Szenentypen (params optional):
  office      {clock}                       Büro bei Nacht mit Fenster
  lift_outside{from_floor, open_at}         Lifttüren aussen
  lift_inside {start_floor, up, shock_at}   im Lift, Anzeige zählt
  display     {big, sub, strike, q}         grosse Zahl/Text auf Anzeige
  corridor    {}                            endloser Flur, flackernde Lampe
  phone       {time, status, sender, line1, line2, appear_at}
  wall_turn   {turn_at, vanish_at}          Held dreht sich, Lift verschwindet
  door        {sign, open_at}               einzelne Tür mit Schild
  stairs      {}                            Treppenhaus nach unten/oben
  text        {lines: [..], colors: [..]}   Textkarte
  end         {l1, l2, l3, l4}              Endkarte / Cliffhanger
Neue Szenentypen: Funktion schreiben und in DRAW eintragen.
"""
import json, math, os, random, subprocess, sys, wave, tempfile
import numpy as np
import cairocffi as cairo

PART, OUT = sys.argv[1], sys.argv[2]
P = json.load(open(PART))
random.seed(P.get("teil", 1))
W, H, FPS, SR = 1080, 1920, 30, 44100
GAP = 0.35
HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp()

# ---------- Stimme ----------
# Erzähler: Florian (natürlich). Unheimliche Figuren/Nachrichten: Szene mit "voice": STIMME_DIALOG
ERZAEHLER = "en-US-AndrewMultilingualNeural"
STIMME_DIALOG = "en-US-ChristopherNeural"
timeline = []; voice = []; t0 = 0.4
for i, s in enumerate(P["scenes"]):
    txt = os.path.join(TMP, f"s{i}.txt"); mp3 = os.path.join(TMP, f"s{i}.mp3"); js = os.path.join(TMP, f"s{i}.json")
    open(txt, "w").write(s["text"])
    for attempt in range(3):
        v = s.get("voice") or P.get("voice") or ERZAEHLER
        r = subprocess.run([sys.executable, os.path.join(HERE, "tts.py"), v, txt, mp3, js, P.get("rate", "-6%"), P.get("pitch", "-3Hz")])
        if r.returncode == 0 and os.path.getsize(mp3) > 1000: break
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", mp3, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768; words = json.load(open(js))
    dur = len(a) / SR
    timeline.append({"i": i, "scene": s, "start": t0, "end": t0 + dur + GAP, "words": [dict(w, t=w["t"] + t0) for w in words]})
    voice.append((t0, a)); t0 += dur + GAP
TOTAL = t0 + 0.8
N = int(TOTAL * SR); mix = np.zeros(N, np.float32)
for st, a in voice: i0 = int(st * SR); mix[i0:i0 + len(a)] += a[:N - i0]
tt = np.arange(N) / SR
mix += ((0.05 * np.sin(2 * np.pi * 55 * tt) + 0.035 * np.sin(2 * np.pi * 82.4 * tt + 0.5 * np.sin(2 * np.pi * 0.1 * tt))
         + 0.02 * np.sin(2 * np.pi * 110.3 * tt)) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.07 * tt)))
mix += np.convolve(np.random.randn(N), np.ones(400) / 400, "same").astype(np.float32) * 0.05
def boom(at, vol=0.5):
    L = int(2.0 * SR); t_ = np.arange(L) / SR
    sig = (np.sin(2 * np.pi * (48 - 10 * t_) * t_) * np.exp(-t_ * 2.2) + 0.3 * np.random.randn(L) * np.exp(-t_ * 9)) * vol
    i0 = int(at * SR); mix[i0:i0 + L] += sig[:N - i0]
def ding(at):
    L = int(1.5 * SR); t_ = np.arange(L) / SR
    sig = (np.sin(2 * np.pi * 1318 * t_) + 0.6 * np.sin(2 * np.pi * 1046 * t_)) * np.exp(-t_ * 3) * 0.12
    i0 = int(at * SR); mix[i0:i0 + L] += sig[:N - i0]
def knock(at):
    for k in range(3):
        L = int(0.25 * SR); t_ = np.arange(L) / SR
        sig = (np.sin(2 * np.pi * 120 * t_) * np.exp(-t_ * 30) + 0.4 * np.random.randn(L) * np.exp(-t_ * 60)) * 0.6
        i0 = int((at + k * 0.32) * SR); mix[i0:i0 + L] += sig[:N - i0]
SFX = {"boom": boom, "ding": ding, "knock": knock}
for tl in timeline:
    for e in tl["scene"].get("sfx", []):
        name, _, off = e.partition("@"); SFX[name](tl["start"] + float(off or 0))
mix = np.clip(mix / np.abs(mix).max() * 0.92, -1, 1)
WAV = os.path.join(TMP, "a.wav")
with wave.open(WAV, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype(np.int16).tobytes())

# ---------- Zeichnen ----------
surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); cr = cairo.Context(surf)
def rgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
def rect(x, y, w, h, c, a=1): cr.set_source_rgba(*c, a); cr.rectangle(x, y, w, h); cr.fill()
def rrect(x, y, w, h, r, c, a=1):
    cr.new_path(); cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); cr.arc(x + w - r, y + r, r, 1.5 * math.pi, 0)
    cr.arc(x + w - r, y + h - r, r, 0, 0.5 * math.pi); cr.arc(x + r, y + h - r, r, 0.5 * math.pi, math.pi); cr.close_path()
    cr.set_source_rgba(*c, a); cr.fill()
def circ(x, y, r, c, a=1): cr.new_path(); cr.arc(x, y, r, 0, 6.283); cr.set_source_rgba(*c, a); cr.fill()
def vgrad(y0, y1, c0, c1):
    g = cairo.LinearGradient(0, y0, 0, y1); g.add_color_stop_rgb(0, *c0); g.add_color_stop_rgb(1, *c1)
    cr.set_source(g); cr.rectangle(-200, y0, W + 400, y1 - y0); cr.fill()
def text(s, x, y, size, c, a=1, bold=True, center=True, font="Poppins"):
    cr.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size); e = cr.text_extents(s)
    if center and e[4] > W - 80:
        size = size * (W - 80) / e[4]; cr.set_font_size(size); e = cr.text_extents(s)
    cr.move_to(x - (e[2] / 2 + e[0] if center else 0), y); cr.set_source_rgba(*c, a); cr.show_text(s)
HERO = rgb(P.get("held", {}).get("farbe", "e85d4a")); INK = (0.06, 0.06, 0.08)

def hero(x, y, s=1.0, t=0, blink=False, eyes="normal", walk=0.0, back=False):
    bob = math.sin(t * 2.2) * 3 * s; leg = math.sin(walk * 6.283) * 14 * s
    cr.set_line_cap(cairo.LINE_CAP_ROUND); cr.set_line_width(14 * s); cr.set_source_rgb(*INK)
    cr.new_path(); cr.move_to(x - 18 * s, y - 95 * s); cr.line_to(x - 18 * s + leg, y); cr.stroke()
    cr.new_path(); cr.move_to(x + 18 * s, y - 95 * s); cr.line_to(x + 18 * s - leg, y); cr.stroke()
    rrect(x - 55 * s, y - 250 * s + bob, 110 * s, 165 * s, 40 * s, HERO)
    cr.set_line_width(12 * s); cr.set_source_rgb(*INK)
    cr.new_path(); cr.move_to(x - 52 * s, y - 220 * s + bob); cr.line_to(x - 75 * s, y - 140 * s + bob); cr.stroke()
    cr.new_path(); cr.move_to(x + 52 * s, y - 220 * s + bob); cr.line_to(x + 75 * s, y - 140 * s + bob); cr.stroke()
    hx, hy = x, y - 315 * s + bob
    circ(hx + 48 * s, hy - 30 * s, 22 * s, INK); circ(hx, hy, 68 * s, INK)
    if back: return
    if blink:
        cr.set_source_rgb(1, 1, 1); cr.set_line_width(5 * s)
        for ex in (-22, 22): cr.new_path(); cr.move_to(hx + (ex - 9) * s, hy); cr.line_to(hx + (ex + 9) * s, hy); cr.stroke()
    else:
        r_ = 13 * s if eyes == "shock" else 9 * s
        for ex in (-22, 22): circ(hx + ex * s, hy - 2 * s, r_, (1, 1, 1))
        if eyes == "shock":
            for ex in (-22, 22): circ(hx + ex * s, hy - 2 * s, 4 * s, INK)

def office(t, el, p):
    vgrad(0, H, (0.06, 0.08, 0.18), (0.03, 0.04, 0.09))
    rrect(130, 330, 820, 640, 18, (0.02, 0.03, 0.07)); rand = random.Random(1)
    for i in range(70):
        bx = 150 + rand.random() * 780; bh = 120 + rand.random() * 380; bw = 40 + rand.random() * 70
        rect(bx, 970 - bh, bw, bh, (0.08, 0.10, 0.2))
        for wy in range(int(970 - bh + 12), 960, 26):
            for wx in range(int(bx + 8), int(bx + bw - 8), 18):
                if rand.random() < 0.18: rect(wx, wy, 8, 12, (1, 0.85, 0.45), 0.8)
    cr.set_source_rgb(0.12, 0.14, 0.26); cr.set_line_width(14); cr.rectangle(130, 330, 820, 640); cr.stroke()
    rect(0, 1380, W, 540, (0.09, 0.09, 0.16))
    rect(560, 1230, 420, 30, (0.35, 0.24, 0.18)); rect(590, 1260, 24, 140, (0.25, 0.17, 0.13)); rect(930, 1260, 24, 140, (0.25, 0.17, 0.13))
    rrect(640, 1050, 260, 170, 10, (0.12, 0.12, 0.15)); rrect(652, 1062, 236, 140, 6, (0.35, 0.65, 0.95), 0.55 + 0.05 * math.sin(t * 3))
    rect(755, 1220, 30, 12, (0.12, 0.12, 0.15))
    rrect(400, 215, 280, 100, 16, (0.02, 0.02, 0.04)); text(p.get("clock", "23:47"), 540, 293, 70, (1, 0.25, 0.25))
    for k in range(5): circ(180 + k * 18, 1300 - k * 30, 40, (0.13, 0.4, 0.25))
    rrect(150, 1290, 80, 100, 12, (0.5, 0.3, 0.25))
    hero(420, 1420, 1.05, t, blink=(t % 3.1) < 0.12, eyes=p.get("eyes", "normal"))

def lift_doors(x, y, w, h, open_=0.0):
    rect(x - 30, y - 30, w + 60, h + 30, (0.55, 0.58, 0.64)); rect(x, y, w, h, (0.02, 0.02, 0.03))
    half = w / 2 * (1 - open_)
    for side in (0, 1):
        dx = x if side == 0 else x + w - half
        g = cairo.LinearGradient(dx, 0, dx + half, 0); g.add_color_stop_rgb(0, 0.62, 0.65, 0.7); g.add_color_stop_rgb(1, 0.78, 0.8, 0.85)
        cr.set_source(g); cr.rectangle(dx, y, half, h); cr.fill()

def lift_outside(t, el, p):
    vgrad(0, H, (0.16, 0.15, 0.22), (0.08, 0.07, 0.12)); rect(0, 1420, W, 500, (0.12, 0.1, 0.14))
    lift_doors(330, 620, 420, 800); rrect(430, 470, 220, 100, 12, (0.02, 0.02, 0.03))
    f0 = p.get("from_floor", 12); lvl = max(1, f0 - int(el * 3))
    text(str(lvl) if el < 3.5 and not p.get("arrived") else p.get("arrive", "G"), 540, 545, 64, (1, 0.6, 0.2))
    rrect(800, 950, 70, 140, 14, (0.35, 0.37, 0.42)); circ(835, 995, 18, (1, 0.6, 0.2), 0.95); circ(835, 1050, 18, (0.6, 0.6, 0.6))
    op = min(1, max(0, (el - p.get("open_at", 4.0)) / 1.0))
    if op > 0: lift_doors(330, 620, 420, 800, op)
    hero(240, 1560, 1.0, t, blink=(t % 2.7) < 0.12)

def lift_inside(t, el, p):
    g = cairo.LinearGradient(0, 0, W, 0)
    for k, c in enumerate([(0.42, 0.44, 0.48), (0.66, 0.68, 0.72), (0.5, 0.52, 0.56)]): g.add_color_stop_rgb(k / 2, *c)
    cr.set_source(g); cr.paint(); rect(0, 1500, W, 420, (0.3, 0.28, 0.27))
    for i in range(12): rect(70 + i * 82, 280, 6, 1220, (1, 1, 1), 0.06)
    rrect(780, 700, 200, 460, 16, (0.25, 0.27, 0.31))
    for i, lab in enumerate(["12", "11", "10", "9", "8", "7", "G"]):
        circ(880, 760 + i * 60, 22, (1, 0.6, 0.2) if lab == "G" else (0.55, 0.57, 0.6)); text(lab, 880, 769 + i * 60, 20, INK)
    rrect(380, 150, 320, 150, 14, (0.02, 0.02, 0.03))
    up = p.get("up", True); s0 = p.get("start_floor", 7)
    num = s0 + int(el * 1.4) * (1 if up else -1); num = min(num, p.get("max_floor", 12)) if up else max(num, 1)
    text("▲" if up else "▼", 455, 255, 50, (1, 0.3, 0.3), font="DejaVu Sans"); text(str(num), 580, 262, 86, (1, 0.3, 0.3))
    hero(430, 1640, 1.15, t, eyes="shock" if el > p.get("shock_at", 2.0) else "normal")

def display(t, el, p):
    cr.set_source_rgb(0.02, 0.02, 0.03); cr.paint()
    flick = 1.0 if (int(el * 13) % 7) else 0.25
    rrect(190, 560, 700, 520, 30, (0.06, 0.06, 0.08))
    g = cairo.RadialGradient(540, 820, 30, 540, 820, 500); g.add_color_stop_rgba(0, 1, 0.1, 0.1, 0.35 * flick); g.add_color_stop_rgba(1, 1, 0.1, 0.1, 0)
    cr.set_source(g); cr.paint()
    big = str(p.get("big", "13")); text(big, 540, 960, 380 if len(big) <= 2 else 200, (1, 0.18, 0.18), flick)
    if p.get("sub"):
        text(p["sub"], 540, 1300, 54, (1, 1, 1), 0.55)
        if p.get("strike", False):
            cr.set_source_rgba(1, 1, 1, 0.55); cr.set_line_width(6); cr.move_to(330, 1282); cr.line_to(750, 1282); cr.stroke()
    if p.get("q"): text(p["q"], 540, 1400, 80, (1, 0.25, 0.25), min(1, max(0, el - 2.5)))

def corridor(t, el, p):
    flick = 0.25 + 0.75 * (1 if (math.sin(el * 23) + math.sin(el * 7.3)) > -0.6 else 0)
    cr.set_source_rgb(0.03, 0.03, 0.04); cr.paint(); vx, vy = 540, 900
    for (pts, c) in [([(0, 0), (vx - 60, vy - 80), (vx - 60, vy + 80), (0, H)], (0.12, 0.1, 0.12)),
                     ([(W, 0), (vx + 60, vy - 80), (vx + 60, vy + 80), (W, H)], (0.12, 0.1, 0.12)),
                     ([(0, H), (vx - 60, vy + 80), (vx + 60, vy + 80), (W, H)], (0.16, 0.13, 0.12)),
                     ([(0, 0), (vx - 60, vy - 80), (vx + 60, vy - 80), (W, 0)], (0.07, 0.07, 0.08))]:
        cr.new_path(); cr.move_to(*pts[0]); [cr.line_to(*q) for q in pts[1:]]; cr.close_path(); cr.set_source_rgb(*c); cr.fill()
    rect(vx - 60, vy - 80, 120, 160, (0, 0, 0))
    for k in range(1, 9):
        f = 1 / (1 + k * 0.55)
        for side in (-1, 1):
            xl = (vx - (vx - 60) * f) if side < 0 else (vx + (vx - 60) * f)
            ww = 70 * f * 2.2; hh = 520 * f * 1.6
            rect(xl - ww / 2, vy - hh * 0.45, ww, hh * 0.95, (0.22, 0.16, 0.12))
    g = cairo.RadialGradient(540, 260, 10, 540, 260, 900); g.add_color_stop_rgba(0, 1, 0.92, 0.7, 0.5 * flick); g.add_color_stop_rgba(1, 1, 0.9, 0.7, 0)
    cr.set_source(g); cr.paint(); rrect(470, 230, 140, 30, 10, (1, 0.95, 0.8), flick)
    rect(0, 0, W, H, (0, 0, 0), 0.25 * (1 - flick))
    hero(540, 1820, 1.3, t, back=True, walk=el * 0.25)

def phone(t, el, p):
    cr.set_source_rgb(0.03, 0.03, 0.05); cr.paint()
    rrect(200, 1450, 680, 600, 200, INK)
    rrect(270, 330, 540, 1100, 60, (0.08, 0.08, 0.1)); rrect(292, 355, 496, 1050, 44, (0.1, 0.12, 0.2))
    text(p.get("time", "23:58"), 540, 520, 110, (1, 1, 1)); text(p.get("status", "No signal"), 360, 410, 28, (1, 0.4, 0.4), center=False)
    at = p.get("appear_at", 2.4)
    if el > at:
        a = min(1, (el - at) / 0.3); yy = 700 - 40 * (1 - a)
        rrect(320, yy, 440, 230, 30, (0.95, 0.95, 0.97), a)
        text(f"{p.get('sender', 'UNKNOWN')} · now", 350, yy + 55, 26, (0.4, 0.4, 0.45), a, center=False)
        text(p.get("line1", ""), 350, yy + 125, 46, INK, a, center=False); text(p.get("line2", ""), 350, yy + 185, 46, INK, a, center=False)
    g = cairo.RadialGradient(540, 800, 50, 540, 800, 800); g.add_color_stop_rgba(0, 0.4, 0.5, 1, 0.12); g.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.set_source(g); cr.paint()

def wall_turn(t, el, p):
    vgrad(0, H, (0.1, 0.09, 0.12), (0.05, 0.04, 0.07)); rect(0, 1420, W, 500, (0.12, 0.1, 0.12))
    va = p.get("vanish_at", 4.2)
    if el < va: lift_doors(330, 620, 420, 800)
    else:
        rect(300, 590, 480, 830, (0.14, 0.12, 0.15))
        for i in range(6): rect(300, 620 + i * 140, 480, 4, (0, 0, 0), 0.2)
    hero(540, 1700, 1.2, t, back=el <= p.get("turn_at", 3.6), eyes="shock")
    if el > va: rect(0, 0, W, H, (1, 1, 1), max(0, 0.6 - (el - va) * 1.5))

def door(t, el, p):
    vgrad(0, H, (0.08, 0.07, 0.1), (0.03, 0.03, 0.05)); rect(0, 1450, W, 470, (0.1, 0.08, 0.08))
    op = min(1, max(0, (el - p.get("open_at", 99)) / 1.5))
    rect(330, 560, 420, 900, (0.02, 0.02, 0.02))
    g = cairo.RadialGradient(540, 1000, 10, 540, 1000, 500); g.add_color_stop_rgba(0, 1, 0.95, 0.8, 0.6 * op); g.add_color_stop_rgba(1, 1, 0.9, 0.7, 0)
    cr.set_source(g); cr.rectangle(330, 560, 420, 900); cr.fill()
    rect(330, 560, 420 * (1 - op * 0.85), 900, (0.32, 0.22, 0.16))
    rect(320, 545, 440, 15, (0.2, 0.14, 0.1))
    if op < 0.5: circ(700 - 360 * op, 1020, 14, (0.85, 0.75, 0.4))
    rrect(400, 680, 280, 90, 10, (0.85, 0.82, 0.75), 1 - op); text(p.get("sign", ""), 540, 742, 44, INK, 1 - op)
    hero(200, 1640, 1.0, t, eyes=p.get("eyes", "shock"))

def stairs(t, el, p):
    cr.set_source_rgb(0.05, 0.05, 0.07); cr.paint()
    for k in range(14):
        y = 1800 - k * 95 + (el * 40) % 95; x0 = 120 + k * 30; x1 = 960 - k * 30
        rect(x0, y, x1 - x0, 22, (0.22, 0.2, 0.22)); rect(x0, y + 22, x1 - x0, 73, (0.13, 0.12, 0.14))
    g = cairo.RadialGradient(540, 300, 10, 540, 300, 700); g.add_color_stop_rgba(0, 0.4, 1, 0.5, 0.35); g.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.set_source(g); cr.paint(); rrect(430, 250, 220, 70, 8, (0.2, 0.8, 0.35)); text(p.get("sign", "EXIT"), 540, 302, 44, (1, 1, 1))
    hero(540, 1780, 1.1, t, back=True, walk=el * 0.5)

def textcard(t, el, p):
    cr.set_source_rgb(0.02, 0.02, 0.03); cr.paint()
    lines = p.get("lines", []); cols = p.get("colors", [])
    for i, ln in enumerate(lines):
        c = rgb(cols[i]) if i < len(cols) else (1, 1, 1)
        text(ln, 540, 800 + i * 110, 88, c, min(1, max(0, el - i * 0.4) / 0.5))

def endcard(t, el, p):
    cr.set_source_rgb(0.02, 0.02, 0.03); cr.paint()
    text(p.get("l1", ""), 540, 760, 92, (1, 1, 1), min(1, el / 0.5))
    text(p.get("l2", ""), 540, 870, 92, (1, 0.25, 0.25), min(1, el / 0.5))
    text(p.get("l3", ""), 540, 1100, 64, (1, 1, 1), min(1, max(0, el - 1.2) / 0.5) * 0.85)
    text(p.get("l4", ""), 540, 1180, 38, (1, 1, 1), min(1, max(0, el - 1.6) / 0.5) * 0.6, bold=False)

DRAW = {"office": office, "lift_outside": lift_outside, "lift_inside": lift_inside, "display": display,
        "corridor": corridor, "phone": phone, "wall_turn": wall_turn, "door": door, "stairs": stairs,
        "text": textcard, "end": endcard}

def captions(t, words):
    cur = [w for w in words if w["t"] <= t + 0.03]
    if not cur or t > words[-1]["t"] + words[-1]["d"] + 0.4: return
    i = len(cur) - 1
    cr.select_font_face("Poppins", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    SZ, MAXW, sp = 78, 900, 22
    cr.set_font_size(SZ); groups = []; g = []; gw = 0
    for k, w in enumerate(words):
        wd = cr.text_extents(w["w"].upper())[4]
        if g and (len(g) == 3 or gw + sp + wd > MAXW): groups.append(g); g = []; gw = 0
        g.append(k); gw += (sp if len(g) > 1 else 0) + wd
    if g: groups.append(g)
    grp = next(gr for gr in groups if i in gr)
    parts = [words[k]["w"].upper() for k in grp]; size = SZ; cr.set_font_size(size)
    widths = [cr.text_extents(q)[4] for q in parts]; tot = sum(widths) + sp * (len(parts) - 1)
    if tot > MAXW:
        size = SZ * MAXW / tot; cr.set_font_size(size); widths = [cr.text_extents(q)[4] for q in parts]; tot = sum(widths) + sp * (len(parts) - 1)
    x = W / 2 - tot / 2; y = 1560
    for k, q, wd in zip(grp, parts, widths):
        cr.move_to(x, y); cr.text_path(q)
        cr.set_source_rgb(0, 0, 0); cr.set_line_width(14 * size / SZ); cr.set_line_join(cairo.LINE_JOIN_ROUND); cr.stroke_preserve()
        cr.set_source_rgb(*((1, 0.85, 0.2) if k == i else (1, 1, 1))); cr.fill(); x += wd + sp

ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS),
                       "-i", "-", "-i", WAV, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                       "-c:a", "aac", "-shortest", OUT], stdin=subprocess.PIPE)
for fi in range(int(TOTAL * FPS)):
    t = fi / FPS
    sc = next((x for x in timeline if x["start"] <= t < x["end"]), timeline[0] if t < timeline[0]["start"] else timeline[-1])
    el = t - sc["start"]; s = sc["scene"]
    cr.save(); z = 1 + 0.05 * min(1, max(0, el) / max(0.1, sc["end"] - sc["start"]))
    cr.translate(W / 2, H / 2); cr.scale(z, z); cr.translate(-W / 2, -H / 2)
    DRAW[s["type"]](t, el, s.get("params", {})); cr.restore()
    if el < 0.25: rect(0, 0, W, H, (0, 0, 0), 1 - el / 0.25)
    if s["type"] not in ("end",):
        text(P["serie"].upper(), 540, 120, 40, (1, 1, 1), 0.85); text(f"PART {P['teil']}", 540, 170, 30, (1, 0.3, 0.3), 0.9)
        captions(t, sc["words"])
    ff.stdin.write(bytes(surf.get_data()))
ff.stdin.close(); ff.wait()
print("fertig", OUT, round(TOTAL, 1), "s")
