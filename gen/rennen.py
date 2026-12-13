"""Kugelrennen 2.0 – Regel-Engine mit vielen Faktoren.
Jede Seite hat eine Konfiguration; ein Suchlauf wählt Paarungen + Wand-HP so,
dass das Rennen knapp wird und ca. 58 s dauert (Video >= 61 s ohne Wiederholung).

  python3 rennen2.py search N_KANDIDATEN out.json     # Paarungen suchen
  python3 rennen2.py render match.json out.mp4        # ein Rennen rendern
"""
import json, math, os, random, subprocess, sys, wave
import numpy as np

W, H, FPS, SR = 1080, 1920, 60, 44100
TOP, FIN = 540, 1720
COLS = [(100, 515), (565, 980)]
R0, G0 = 9.0, 2600.0
INTRO, TARGET = 1.5, 57.0
LEVELS = 7
MAXB = 1400

# ---------- Faktoren ----------
# Jede Regel: (Schlüssel, Beschreibung für Anzeige, Funktion zum Zufallswert)
POOL = {
    "power_mul": lambda r: r.choice([2, 3, 4]),                 # Kraft x k pro Ebene
    "power_add": lambda r: r.choice([5, 10, 25]),               # Kraft + k pro Ebene
    "balls_add": lambda r: r.choice([10, 50, 100]),             # Kugeln + k pro Ebene
    "balls_mul": lambda r: 2,                                   # Kugeln verdoppeln pro Ebene
    "crit":      lambda r: r.choice([0.1, 0.2, 0.3]),           # Chance auf x5-Schaden
    "split":     lambda r: r.choice([0.02, 0.05, 0.1]),         # Chance: Treffer erzeugt neue Kugel
    "poison":    lambda r: r.choice([5, 20, 50]),               # Gift-Schaden pro Sekunde auf Wand (x Ebene)
    "speed":     lambda r: r.choice([1.3, 1.6]),                # schnellere Kugeln (mehr Treffer)
    "giant":     lambda r: r.choice([2.0, 3.0]),                # grössere Kugel = Schaden x Grösse
}
def label(k, v):
    return {"power_mul": f"KRAFT ×{v} PRO EBENE", "power_add": f"KRAFT +{v} PRO EBENE",
            "balls_add": f"+{v} KUGELN PRO EBENE", "balls_mul": "KUGELN ×2 PRO EBENE",
            "crit": f"{int(v*100)}% KRIT (×5)", "split": f"{int(v*100)}% TEILUNG",
            "poison": f"GIFT {v}/S", "speed": f"TEMPO ×{v}", "giant": f"RIESENKUGEL ×{v}"}[k]

def random_side(r):
    base = {"n": r.choice([1, 1, 3, 10, 50, 100]), "power": r.choice([1, 2, 5, 10])}
    growth = r.choice(["power_mul", "power_add", "balls_add", "balls_mul"])
    rules = {growth: POOL[growth](r)}
    for k in r.sample(["crit", "split", "poison", "speed", "giant"], r.choice([1, 1, 2])):
        rules[k] = POOL[k](r)
    return {"n": base["n"], "power": base["power"], "rules": rules}

class Side:
    def __init__(s, i, cfg, rng, hp):
        s.i, s.cfg, s.rng, s.HP = i, cfg, rng, hp
        s.rules = cfg["rules"]; s.level = 0; s.hp = hp[0]; s.done_t = None; s.breaks = []
        s.power = cfg["power"] * s.rules.get("giant", 1)
        s.rad = R0 * (1.8 if "giant" in s.rules else 1)
        s.vmul = s.rules.get("speed", 1.0)
        s.x = np.empty(0); s.y = np.empty(0); s.vx = np.empty(0); s.vy = np.empty(0)
        s.add(cfg["n"], TOP + 20, WALL_Y[0] - 60)
        s.crits = []
    def add(s, n, y0, y1):
        n = int(min(n, MAXB - len(s.x)))
        if n <= 0: return
        x0, x1 = COLS[s.i]
        s.x = np.concatenate([s.x, s.rng.uniform(x0 + 20, x1 - 20, n)]); s.y = np.concatenate([s.y, s.rng.uniform(y0, y1, n)])
        s.vx = np.concatenate([s.vx, s.rng.uniform(-350, 350, n)]); s.vy = np.concatenate([s.vy, s.rng.uniform(-100, 300, n)])
    def floor(s): return WALL_Y[s.level] if s.level < LEVELS else FIN
    def step(s, dt, t):
        x0, x1 = COLS[s.i]; R = s.rad
        s.vy += G0 * s.vmul ** 2 * dt; s.x += s.vx * dt; s.y += s.vy * dt
        m = s.x < x0 + R; s.x[m] = x0 + R; s.vx[m] = np.abs(s.vx[m])
        m = s.x > x1 - R; s.x[m] = x1 - R; s.vx[m] = -np.abs(s.vx[m])
        ceil = (WALL_Y[s.level - 1] if s.level > 0 else TOP)
        m = s.y < ceil + R; s.y[m] = ceil + R; s.vy[m] = np.abs(s.vy[m])
        fl = s.floor(); hit = (s.y > fl - R) & (s.vy > 0); nh = int(hit.sum())
        if s.level >= LEVELS:
            if nh and s.done_t is None: s.done_t = t
            s.y[hit] = fl - R; s.vy[hit] = -s.rng.uniform(500, 800, nh); return 0, False, 0
        s.y[hit] = fl - R; s.vy[hit] = -s.rng.uniform(1000, 1350, nh) * s.vmul; s.vx[hit] += s.rng.uniform(-120, 120, nh)
        dmg = nh * s.power; nc = 0
        if "crit" in s.rules and nh:
            nc = int(s.rng.binomial(nh, s.rules["crit"])); dmg += nc * s.power * 4
        if "split" in s.rules and nh:
            ns = int(s.rng.binomial(nh, s.rules["split"]))
            if ns: s.add(ns, fl - 80, fl - 30)
        if "poison" in s.rules: dmg += s.rules["poison"] * (s.level + 1) * dt
        s.hp -= dmg; broke = False
        if s.hp <= 0:
            s.breaks.append((t, s.level)); s.level += 1; broke = True
            if s.level < LEVELS: s.hp = s.HP[s.level]
            r = s.rules; ceil2 = WALL_Y[s.level - 1]
            if "power_mul" in r: s.power *= r["power_mul"]
            if "power_add" in r: s.power += r["power_add"] * s.rules.get("giant", 1)
            if "balls_add" in r: s.add(r["balls_add"], ceil2 - 150, ceil2 - 20)
            if "balls_mul" in r: s.add(len(s.x), ceil2 - 150, ceil2 - 20)
        return nh, broke, nc

WALL_Y = [TOP + 120 + i * (FIN - TOP - 200) / (LEVELS - 1) for i in range(LEVELS)]

def simulate(cfgs, hp, seed, record=False):
    rng = np.random.default_rng(seed)
    sides = [Side(i, c, rng, hp) for i, c in enumerate(cfgs)]
    SUB = 4; dt = 1 / FPS / SUB; t = 0.0; log = []; states = []; winner = None; t_win = None; leads = []
    while True:
        fr = [0, 0]; br = [False, False]; cr_ = [0, 0]
        for _ in range(SUB):
            t += dt
            if t < INTRO: continue
            for k, s in enumerate(sides):
                a, b, c = s.step(dt, t); fr[k] += a; br[k] |= b; cr_[k] += c
        log.append((fr, br, cr_))
        prog = [s.level - max(s.hp, 0) / s.HP[min(s.level, LEVELS - 1)] if s.level < LEVELS else LEVELS for s in sides]
        leads.append(0 if prog[0] > prog[1] else 1)
        if record:
            states.append([(s.x.copy(), s.y.copy(), s.level, max(s.hp, 0), s.power, len(s.x), s.rad) for s in sides])
        if winner is None:
            for s in sides:
                if s.done_t is not None: winner = s.i; t_win = t; break
        if winner is not None and t > t_win + 3.0 and t > 61.6: break
        if t > 120: break
    other = 1 - winner if winner is not None else None
    # Abstand: wie viele Ebenen hatte der Verlierer noch?
    lose = sides[other]; gap = LEVELS - (lose.level - max(lose.hp, 0) / hp[min(lose.level, LEVELS - 1)])
    changes = sum(1 for a, b in zip(leads, leads[1:]) if a != b)
    return dict(winner=winner, t_win=t_win, gap=gap, changes=changes, sides=sides, log=log, states=states)

def scale_hp(cfgs, seed):
    base = np.array([1.0, 3.2, 9, 25, 70, 190, 520])
    k = 80.0
    for _ in range(14):                         # HP-Skalierung so, dass Sieg bei ~TARGET s
        res = simulate(cfgs, (base * k).round().astype(int).tolist(), seed)
        if res["t_win"] is None: k *= 0.6; continue
        f = (TARGET - INTRO) / (res["t_win"] - INTRO)
        if abs(f - 1) < 0.04: break
        k *= f ** 1.1
    return (base * k).round().astype(int).tolist(), res

def signed_gap(res):
    return res["gap"] if res["winner"] == 0 else -res["gap"]

def apply_mult(cfgs, m):
    c = json.loads(json.dumps(cfgs))
    if m >= 1: c[1]["power"] = max(1, round(c[1]["power"] * m))
    else: c[0]["power"] = max(1, round(c[0]["power"] / m))
    return c

def balance(cfgs, seed):
    hp, res = scale_hp(cfgs, seed)
    lo, hi = math.log(1 / 64), math.log(64)
    best = (abs(signed_gap(res)), cfgs, hp, res)
    for _ in range(9):                                  # Bisektion auf Startkraft-Faktor
        mid = (lo + hi) / 2; c = apply_mult(cfgs, math.exp(mid))
        r_ = simulate(c, hp, seed)
        if r_["t_win"] is None: break
        g = signed_gap(r_)
        if abs(g) < best[0]: best = (abs(g), c, hp, r_)
        if g > 0: lo = mid       # Seite 0 gewinnt -> Seite 1 stärker machen
        else: hi = mid
    c = best[1]
    hp, res = scale_hp(c, seed)
    return c, hp, res

if __name__ == "__main__" and sys.argv[1] == "search":
    n, out = int(sys.argv[2]), sys.argv[3]
    r = random.Random(int(sys.argv[4]) if len(sys.argv) > 4 else 1)
    found = []
    for c in range(n):
        cfgs = [random_side(r), random_side(r)]
        seed = r.randrange(10**6)
        try: cfgs, hp, res = balance(cfgs, seed)
        except Exception as e: print("skip", e); continue
        if res["t_win"] is None: continue
        score = (res["gap"] < 0.6) * 2 + min(res["changes"], 6) * 0.3 - res["gap"] - abs(res["t_win"] - TARGET) / 10
        print(f"{c}: {[label(k, v) for k, v in cfgs[0]['rules'].items()]} n{cfgs[0]['n']} p{cfgs[0]['power']} VS "
              f"{[label(k, v) for k, v in cfgs[1]['rules'].items()]} n{cfgs[1]['n']} p{cfgs[1]['power']} | "
              f"sieg {res['winner']} t={res['t_win']:.1f} gap={res['gap']:.2f} wechsel={res['changes']} score={score:.2f}", flush=True)
        found.append({"cfgs": cfgs, "hp": hp, "seed": seed, "score": score, "t": res["t_win"], "gap": res["gap"], "changes": res["changes"]})
    found.sort(key=lambda x: -x["score"])
    json.dump(found, open(out, "w"), indent=1)

if __name__ == "__main__" and sys.argv[1] == "auto":
    # auto N OUT SEED: N Paarungen ausgleichen, die spannendste rendern
    n, out, sd = int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    r = random.Random(sd); best = None
    for c in range(n):
        cfgs = [random_side(r), random_side(r)]; seed = r.randrange(10**6)
        try: cfgs, hp, res = balance(cfgs, seed)
        except Exception: continue
        if res["t_win"] is None: continue
        score = (res["gap"] < 0.6) * 2 + min(res["changes"], 6) * 0.3 - res["gap"] - abs(res["t_win"] - TARGET) / 10
        if best is None or score > best["score"]:
            best = {"cfgs": cfgs, "hp": hp, "seed": seed, "score": score}
    mj = out.replace(".mp4", ".json"); json.dump(best, open(mj, "w"))
    best["labels"] = [[label(k, v) for k, v in c["rules"].items()] for c in best["cfgs"]]
    json.dump(best, open(mj, "w"), ensure_ascii=False)
    sys.argv = [sys.argv[0], "render", mj, out]

if __name__ == "__main__" and sys.argv[1] == "render":
    import cairocffi as cairo
    m = json.load(open(sys.argv[2])); OUT = sys.argv[3]
    cfgs, hp = m["cfgs"], m["hp"]
    res = simulate(cfgs, hp, m["seed"], record=True)
    sides, states, log, winner, t_win = res["sides"], res["states"], res["log"], res["winner"], res["t_win"]
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); cr = cairo.Context(surf)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", f"/tmp/_r2v_{os.getpid()}.mp4"],
                          stdin=subprocess.PIPE)
    COL = [(1, 1, 1), (1, 0.22, 0.28)]
    BALLC = [(0.95, 0.95, 1), (1, 0.28, 0.33)]
    def txt(s_, x, y, size, rgb, a=1.0, bold=True):
        cr.select_font_face("Poppins", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size); e = cr.text_extents(s_); cr.move_to(x - e[2] / 2 - e[0], y); cr.set_source_rgba(*rgb, a); cr.show_text(s_)
        return e
    def fmt(v):
        v = int(v)
        for unit, d in (("Mrd", 10**9), ("Mio", 10**6)):
            if v >= d: return f"{v / d:.1f} {unit}"
        return f"{v:,}".replace(",", "'")
    labels = [[label(k, v) for k, v in c["rules"].items()] for c in cfgs]
    for fi, st in enumerate(states):
        tn = (fi + 1) / FPS
        g = cairo.LinearGradient(0, 0, 0, H); g.add_color_stop_rgb(0, 0.07, 0.03, 0.04); g.add_color_stop_rgb(1, 0.015, 0.015, 0.02)
        cr.set_source(g); cr.paint()
        txt("WER GEWINNT?", W / 2, 120, 62, (1, 1, 1)); txt("Tipp in die Kommentare", W / 2, 170, 28, (1, 1, 1), 0.6, False)
        fr_hits, fr_br, fr_cr = log[fi]
        for i, (xs, ys, lvl, hpv, power, n, rad) in enumerate(st):
            col = COL[i]; x0, x1 = COLS[i]; xm = (x0 + x1) / 2
            txt("KUGELN", xm - 95, 235, 20, (1, 1, 1), 0.6); txt(fmt(n), xm - 95, 285, 46, col)
            txt("KRAFT", xm + 95, 235, 20, (1, 1, 1), 0.6); txt(fmt(power), xm + 95, 285, 46, col)
            for li, lab in enumerate(labels[i]):
                e = txt(lab, xm, 340 + li * 40, 24, col, 0.95)
            cr.new_path(); cr.set_line_width(4); cr.set_source_rgba(*col, 0.9); cr.rectangle(x0, TOP, x1 - x0, FIN - TOP); cr.stroke()
            sq = 16
            for k in range(int((x1 - x0) / sq)):
                for r_ in range(2):
                    cr.set_source_rgb(*((1, 1, 1) if (k + r_) % 2 == 0 else (0.1, 0.1, 0.1))); cr.rectangle(x0 + k * sq, FIN + r_ * sq, sq, sq); cr.fill()
            for wi, wy in enumerate(WALL_Y):
                if wi < lvl: continue
                val = hpv if wi == lvl else hp[wi]; a = 1.0 if wi == lvl else 0.3
                cr.set_source_rgba(*col, a); cr.set_line_width(6 if wi == lvl else 2); cr.move_to(x0, wy); cr.line_to(x1, wy); cr.stroke()
                lab = fmt(val); size = 32 if wi == lvl else 20
                cr.select_font_face("Poppins", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); cr.set_font_size(size); e = cr.text_extents(lab)
                cr.set_source_rgb(0.04, 0.03, 0.03); cr.rectangle(xm - e[2] / 2 - 12, wy - e[3] / 2 - 9, e[2] + 24, e[3] + 18); cr.fill()
                txt(lab, xm, wy + e[3] / 2, size, col, a)
            if "poison" in cfgs[i]["rules"] and lvl < LEVELS:
                cr.set_source_rgba(0.3, 1, 0.3, 0.25 + 0.1 * math.sin(tn * 6)); cr.rectangle(x0 + 3, WALL_Y[lvl] - 14, x1 - x0 - 6, 10); cr.fill()
            for (bt, bl_) in sides[i].breaks:
                age = tn - bt
                if 0 <= age < 0.4:
                    cr.set_source_rgba(*col, 0.6 * (1 - age / 0.4)); cr.rectangle(x0, WALL_Y[bl_] - 30 * (1 + age * 4), x1 - x0, 60 * (1 + age * 4)); cr.fill()
            if fr_cr[i]:
                txt("KRIT!", xm, (WALL_Y[min(lvl, LEVELS - 1)] if lvl < LEVELS else FIN) - 40, 40, (1, 0.85, 0.2), 0.9)
            if n <= 30:
                for xx_, yy_ in zip(xs, ys):
                    gg = cairo.RadialGradient(xx_, yy_, 0, xx_, yy_, rad * 4); gg.add_color_stop_rgba(0, *BALLC[i], 0.5); gg.add_color_stop_rgba(1, *BALLC[i], 0)
                    cr.new_path(); cr.set_source(gg); cr.arc(xx_, yy_, rad * 4, 0, 6.283); cr.fill()
            cr.set_source_rgba(*BALLC[i], 0.92)
            rr = rad if n <= 30 else rad * 0.75
            for xx_, yy_ in zip(xs, ys): cr.new_sub_path(); cr.arc(xx_, yy_, rr, 0, 6.283)
            cr.fill()
            txt(f"EBENE {min(lvl, LEVELS)}/{LEVELS}", xm, FIN + 85, 28, col, 0.8)
        if winner is not None and tn >= t_win:
            a = min(1, (tn - t_win) / 0.3)
            cr.set_source_rgba(0, 0, 0, 0.65 * a); cr.rectangle(0, 860, W, 260); cr.fill()
            txt(f"{'WEISS' if winner == 0 else 'ROT'} GEWINNT!", W / 2, 1010, 84, COL[winner], a)
            txt("Hattest du recht?", W / 2, 1075, 34, (1, 1, 1), 0.8 * a, False)
        ff.stdin.write(bytes(surf.get_data()))
    ff.stdin.close(); ff.wait()
    dur = len(states) / FPS + 0.3; audio = np.zeros(int(dur * SR))
    def add(i0, sig): seg = audio[i0:i0 + len(sig)]; seg += sig[:len(seg)]
    tk = np.arange(int(0.05 * SR)) / SR
    for fi, (fr, br, crt) in enumerate(log):
        i0 = int((fi + 1) / FPS * SR)
        for k, f0 in ((0, 1400), (1, 900)):
            if fr[k]: add(i0, np.sin(2 * np.pi * f0 * tk) * np.exp(-tk * 90) * min(0.3, 0.05 * math.log1p(fr[k]) + 0.08))
            if crt[k]: add(i0, np.sin(2 * np.pi * 2200 * tk) * np.exp(-tk * 40) * 0.25)
            if br[k]:
                tb = np.arange(int(0.6 * SR)) / SR; f1 = 660 if k == 0 else 520
                add(i0, (np.sin(2 * np.pi * f1 * tb) + 0.5 * np.sin(2 * np.pi * f1 * 1.5 * tb)) * np.exp(-tb * 6) * 0.35 + np.sin(2 * np.pi * 70 * tb) * np.exp(-tb * 10) * 0.5)
    tw = np.arange(int(2 * SR)) / SR
    add(int(t_win * SR), sum(np.sin(2 * np.pi * f * tw) for f in (523.25, 659.25, 783.99, 1046.5)) * np.exp(-tw * 1.8) * 0.15)
    audio = np.clip(audio / max(1e-6, np.abs(audio).max()) * 0.9, -1, 1)
    with wave.open(f"/tmp/_r2a_{os.getpid()}.wav", "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((audio * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/_r2v_{os.getpid()}.mp4", "-i", f"/tmp/_r2a_{os.getpid()}.wav", "-c:v", "copy", "-c:a", "aac", "-shortest", OUT], check=True)
    print("fertig:", OUT, "Dauer", round(dur, 1))
