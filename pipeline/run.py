"""Vollautomatische Pipeline: aufräumen -> Videos erzeugen -> hochladen -> in Buffer einreihen.

Umgebung:  BUFFER_API_KEY (Pflicht)
Aufruf:    python3 pipeline/run.py [--max N] [--dry]

Ablauf
 1. Bereits gepostete Videos (alle Kanäle 'sent'/'error') aus state + media-Branch entfernen
 2. Pro Kanal zählen, wie viele Posts geplant sind -> bis auf ZIEL (10, Gratis-Limit) auffüllen
 3. Zuerst offene Clips aus state/clips.json (Dateien auf Branch "clips"); erst wenn keine mehr offen sind:
    Formate im Wechsel erzeugen, fälliger Story-Teil (story/teile/teil_NN.json) kommt zuerst
 4. Jedes Video auf >= 61 s bringen (gen/mindestlaenge.py)
 5. media-Branch neu schreiben (nur noch offene Videos), Force-Push -> öffentliche Raw-Links
 6. Pro Video und Kanal createPost(addToQueue) -> Buffer postet zu den Slot-Zeiten
 7. state/state.json auf main committen
"""
import json, os, re, random, subprocess, sys, time, urllib.request, datetime, shutil, glob

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GEN = os.path.join(REPO, "gen")
STATE_P = os.path.join(REPO, "state", "state.json")
OWNER_REPO = "EdinRamizh/clips-upload"
RAW = f"https://raw.githubusercontent.com/{OWNER_REPO}/media/"
RAW_CLIPS = f"https://raw.githubusercontent.com/{OWNER_REPO}/clips/"
CLIPS_P = os.path.join(REPO, "state", "clips.json")
ORG = "6b1ef59cf4d9d5b488299753"
ZIEL = 10
KEY = os.environ.get("BUFFER_API_KEY", "").strip()
DRY = "--dry" in sys.argv
MAXN = int(sys.argv[sys.argv.index("--max") + 1]) if "--max" in sys.argv else 99
ROTATION = ["rennen", "land", "ringe", "flagge"]
MELODIES = ["fuer_elise", "jingle_bells", "ode_an_die_freude", "bergkoenig"]

def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def sh(cmd, **kw):
    r = subprocess.run(cmd, cwd=kw.pop("cwd", REPO), capture_output=True, text=True, **kw)
    if r.returncode != 0: raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout

def gql(q, v=None):
    for attempt in range(4):
        try:
            req = urllib.request.Request("https://api.buffer.com", data=json.dumps({"query": q, "variables": v or {}}).encode(),
                                         headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=120))
            if "errors" in d: raise RuntimeError(d["errors"])
            return d["data"]
        except Exception as e:
            if attempt == 3: raise
            time.sleep(5 * (attempt + 1))

def load_state():
    if os.path.exists(STATE_P): return json.load(open(STATE_P))
    return {"pending": {}, "used": {"land": [], "flagge": []}, "counter": 0, "story_posted": [], "history": []}
def load_clips():
    return json.load(open(CLIPS_P)) if os.path.exists(CLIPS_P) else {"clips": []}
def save_clips(c):
    json.dump(c, open(CLIPS_P, "w"), ensure_ascii=False, indent=1)
def save_state(s):
    os.makedirs(os.path.dirname(STATE_P), exist_ok=True); json.dump(s, open(STATE_P, "w"), ensure_ascii=False, indent=1)

def channels():
    d = gql('query($o: OrganizationId!){ channels(input:{organizationId:$o}) { id name service isQueuePaused } }', {"o": ORG})
    return [c for c in d["channels"] if c["service"] in ("tiktok", "instagram", "youtube") and not c["isQueuePaused"]]

def post_status(pid):
    try:
        d = gql('query($id: PostId!){ post(input:{id:$id}) { status } }', {"id": pid})
        return d["post"]["status"] if d.get("post") else "missing"
    except Exception as e:
        return "missing" if "not found" in str(e).lower() else "unknown"

def scheduled_count(cid):
    n, after = 0, None
    while True:
        d = gql('query($o: OrganizationId!, $c: ChannelId!, $a: String){ posts(first: 50, after: $a, input:{organizationId:$o, '
                'filter:{channelIds:[$c], status:[scheduled, sending]}}) { edges { node { id } } pageInfo { hasNextPage endCursor } } }',
                {"o": ORG, "c": cid, "a": after})
        n += len(d["posts"]["edges"])
        if not d["posts"]["pageInfo"]["hasNextPage"]: return n
        after = d["posts"]["pageInfo"]["endCursor"]

# ---------- Hashtags ----------
def tagged(text, genre):
    """Hashtags in text durch die meistgenutzten des Genres (data/hashtags.json) ersetzen."""
    H = json.load(open(os.path.join(REPO, "data", "hashtags.json")))
    body = re.sub(r"\s*#[\w\u00C0-\u017F]+", "", text).rstrip()
    tags = []
    for t in H.get(genre, []) + H.get("basis", []):
        if t.lower() not in [x.lower() for x in tags]: tags.append(t)
    return body + "\n" + " ".join(tags)

# ---------- Erzeugen ----------
def make(fmt, st, out_dir, idx):
    seed = random.randrange(10**6); stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    raw = os.path.join(out_dir, f"raw_{idx}.mp4")
    if fmt.startswith("clip:"):
        cid = fmt.split(":", 1)[1]; c = next(x for x in load_clips()["clips"] if x["id"] == cid)
        urllib.request.urlretrieve(RAW_CLIPS + cid + ".mp4", raw)
        cap = tagged(c["caption"], c.get("genre", load_clips().get("genre", "essen"))); title = (c["titel"][:90] + " #shorts"); name = f"clip_{cid}"
    elif fmt == "land":
        L = json.load(open(os.path.join(REPO, "data", "laender.json")))
        free = [x for x in L if x["iso3"] not in st["used"]["land"]] or L
        c = random.choice(free); st["used"]["land"] = (st["used"]["land"] + [c["iso3"]])[-60:]
        sh([sys.executable, os.path.join(GEN, "land.py"), c["iso3"], c.get("name_en", c["name"]), raw, str(seed)])
        cap = "Can you guess the country before it hits 100%? 🤔🌍 Drop it in the comments 👇\n#guessthecountry #geography #quiz #satisfying #maps"
        title = "Can you guess this country? 🌍 #shorts"; name = f"land_{c['iso3'].lower()}"
    elif fmt == "flagge":
        L = json.load(open(os.path.join(REPO, "data", "laender.json")))
        free = [x for x in L if x["iso2"] not in st["used"]["flagge"]] or L
        c = random.choice(free); st["used"]["flagge"] = (st["used"]["flagge"] + [c["iso2"]])[-60:]
        fl = os.path.join(out_dir, f"flag_{c['iso2']}.png")
        urllib.request.urlretrieve(f"https://flagcdn.com/w1280/{c['iso2']}.png", fl)
        sh([sys.executable, os.path.join(GEN, "flagge.py"), fl, c.get("name_en", c["name"]), raw, str(seed)])
        cap = "Which flag is this? Guess it before 100% 👀🏳️\n#flagquiz #flags #quiz #geography #satisfying"
        title = "Which flag is this? 🏳️ #shorts"; name = f"flagge_{c['iso2']}"
    elif fmt == "ringe":
        st["mel_i"] = st.get("mel_i", -1) + 1; mel = MELODIES[st["mel_i"] % len(MELODIES)]
        sh([sys.executable, os.path.join(GEN, "ringe.py"), raw, str(seed), mel])
        cap = "Wait for the finale 🎶 Every hit plays a note\n#satisfying #bouncingball #asmr #music #oddlysatisfying"
        title = "Every hit = one note 🎶 #shorts"; name = f"ringe_{mel}"
    elif fmt == "rennen":
        sh([sys.executable, os.path.join(GEN, "rennen.py"), "auto", "8", raw, str(seed)])
        m = json.load(open(raw.replace(".mp4", ".json")))
        a, b = " + ".join(m["labels"][0][:2]).lower(), " + ".join(m["labels"][1][:2]).lower()
        cap = f"White ({a}) vs. Red ({b}) – who wins? Comment your guess 👇\n#marblerace #simulation #physics #satisfying #whowins"
        title = "Who wins the ball race? ⚪🔴 #shorts"; name = "rennen"
    elif fmt.startswith("story:"):
        part = fmt.split(":", 1)[1]; P = json.load(open(part))
        sh([sys.executable, os.path.join(GEN, "story.py"), part, raw])
        cap = f"{P['serie']} – Part {P['teil']} 😳 Follow for part {P['teil'] + 1}!\n#story #mystery #animation #series #creepy"
        title = f"{P['serie']} – Part {P['teil']} 😳 #shorts"; name = f"story_teil{P['teil']:02d}"
    if not fmt.startswith("clip:"): cap = tagged(cap, fmt.split(":")[0])
    final = os.path.join(out_dir, f"{stamp}_{idx:02d}_{name}.mp4")
    sh([sys.executable, os.path.join(GEN, "mindestlaenge.py"), raw, final, "61"])
    return {"file": os.path.basename(final), "path": final, "caption": cap, "title": title, "format": fmt.split(":")[0],
            "clip_id": fmt.split(":", 1)[1] if fmt.startswith("clip:") else None}

PLAN_FEHLER = ("free plan", "upgrade your plan")
def queue(item, chans, gesperrt=None):
    url = RAW + item["file"]; ids = {}
    m = 'mutation($input: CreatePostInput!){ createPost(input:$input){ __typename ... on PostActionSuccess { post { id dueAt } } ... on MutationError { message } } }'
    for c in chans:
        meta = {"tiktok": {"isAiGenerated": False}, "instagram": {"type": "reel", "shouldShareToFeed": True},
                "youtube": {"title": item["title"][:100], "privacy": "public", "madeForKids": False, "notifySubscribers": True,
                            "categoryId": "24", "type": "short"}}[c["service"]]
        inp = {"channelId": c["id"], "text": item["caption"], "assets": [{"video": {"url": url}}], "mode": "addToQueue",
               "schedulingType": "automatic", "needsApproval": False, "metadata": {c["service"]: meta}}
        r = gql(m, {"input": inp})["createPost"]
        if r["__typename"] == "PostActionSuccess": ids[c["id"]] = r["post"]["id"]; log("  ->", c["service"], r["post"]["dueAt"])
        else:
            log("  !! ", c["service"], r)
            if gesperrt is not None and any(t in str(r.get("message", "")).lower() for t in PLAN_FEHLER):
                gesperrt[c["service"]] = time.strftime("%Y-%m-%d")   # Kanal vom Buffer-Plan blockiert
    return ids

def push_media(keep, new_files):
    d = "/tmp/media_push"; shutil.rmtree(d, ignore_errors=True)
    url = f"https://github.com/{OWNER_REPO}"
    for k in range(4):               # Netz-Aussetzer abfangen
        shutil.rmtree(d, ignore_errors=True)
        r = subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "media", url, d], capture_output=True, text=True)
        if r.returncode == 0: break
        time.sleep(15)
    if r.returncode != 0:
        # nur neu anlegen, wenn media wirklich nicht existiert – sonst gingen offene Videos verloren
        ls = subprocess.run(["git", "ls-remote", url, "media"], capture_output=True, text=True)
        if ls.returncode != 0 or ls.stdout.strip(): raise RuntimeError("Klonen von media fehlgeschlagen: " + r.stderr[-300:])
        os.makedirs(d); sh(["git", "init", "-q"], cwd=d); sh(["git", "remote", "add", "origin", url], cwd=d)
    missing = [f for f in keep if not os.path.exists(os.path.join(d, f))]
    if missing: log("!! auf media fehlen offene Videos:", missing)
    for f in glob.glob(os.path.join(d, "*")):
        if os.path.basename(f) not in keep: os.remove(f)
    for p in new_files: shutil.copy(p, d)
    sh(["git", "checkout", "-q", "--orphan", "neu"], cwd=d); sh(["git", "add", "-A"], cwd=d)
    sh(["git", "-c", "user.name=Claude", "-c", "user.email=noreply@anthropic.com", "commit", "-qm", "media", "--allow-empty"], cwd=d)
    loc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=d, capture_output=True, text=True).stdout.strip()
    for k in range(4):               # HTTP 502 / RPC failed bei großen Pushes → erneut versuchen
        r = subprocess.run(["git", "-c", "http.postBuffer=524288000", "push", "-q", "-f", "origin", "neu:media"],
                           cwd=d, capture_output=True, text=True)
        out = subprocess.run(["git", "ls-remote", "origin", "media"], cwd=d, capture_output=True, text=True).stdout
        if loc in out: return
        log("!! media-Push Versuch", k + 1, "fehlgeschlagen:", r.stderr.strip()[-200:])
        time.sleep(20 * (k + 1))
    raise RuntimeError("Push auf media-Branch fehlgeschlagen")

def commit_main(msg):
    """state/ und story/ auf main sichern (Rebase bei Konflikt)."""
    try:
        sh(["git", "add", "state", "story"])
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO).returncode == 0: return
        sh(["git", "-c", "user.name=Claude", "-c", "user.email=noreply@anthropic.com", "commit", "-qm", msg])
        r = subprocess.run(["git", "-c", "push.negotiate=true", "push", "-q", "origin", "HEAD:main"], cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            subprocess.run(["git", "pull", "-q", "--rebase", "--depth", "20", "origin", "main"], cwd=REPO)
            subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=REPO)
    except Exception as e:
        log("!! state-Commit fehlgeschlagen:", str(e)[:300])

def main():
    if not KEY: sys.exit("BUFFER_API_KEY fehlt")
    st = load_state(); chans = channels(); log("Kanäle:", [c["service"] for c in chans])
    # Kanäle, die Buffer wegen des Plans ablehnt, 7 Tage überspringen (danach erneut probieren)
    gesperrt = st.setdefault("gesperrt", {})
    for svc, tag in list(gesperrt.items()):
        if (time.time() - time.mktime(time.strptime(tag, "%Y-%m-%d"))) > 7 * 86400: del gesperrt[svc]
    if gesperrt:
        log("übersprungen (Buffer-Plan):", gesperrt)
        chans = [c for c in chans if c["service"] not in gesperrt]
    # 1. aufräumen
    done = []
    for f, info in list(st["pending"].items()):
        sts = [post_status(pid) for pid in info["posts"].values()]
        if all(s in ("sent", "error", "missing") for s in sts):
            done.append(f); st["history"].append({"file": f, "status": sts, "at": time.strftime("%Y-%m-%d %H:%M")})
            if info.get("format") == "clip":
                cl = load_clips()
                for c in cl["clips"]:
                    if c.get("datei") == f: c["status"] = "gepostet"
                save_clips(cl)
            del st["pending"][f]
    st["history"] = st["history"][-300:]
    log("fertig gepostet & entfernt:", len(done))
    # 2. Bedarf
    counts = {c["service"]: scheduled_count(c["id"]) for c in chans}
    # Bedarf nach dem leersten Kanal; volle Kanäle bekommen die Zusatz-Videos nicht
    need = max(0, min(MAXN, ZIEL - min(counts.values() or [ZIEL])))
    need_all = max(0, ZIEL - max(counts.values() or [0]))   # so viele passen in jeden Kanal
    log("geplant:", counts, "-> neu:", need)
    # 3. Erzeugen
    out_dir = "/tmp/pipeline_out"; shutil.rmtree(out_dir, ignore_errors=True); os.makedirs(out_dir)
    plan = []
    nxt = max(st["story_posted"] or [0]) + 1
    part = os.path.join(REPO, "story", "teile", f"teil_{nxt:02d}.json")
    today = time.strftime("%Y-%m-%d")
    clips = load_clips()
    offen = [c["id"] for c in clips["clips"] if c.get("status") == "offen"]
    plan += ["clip:" + cid for cid in offen[:need_all]]      # eigene Clips haben Vorrang (nur an alle Kanäle)
    if len(plan) < min(need, need_all) and os.path.exists(part) and st.get("story_day") != today:
        plan.append("story:" + part)
    while len(plan) < need:
        plan.append(ROTATION[st["counter"] % len(ROTATION)]); st["counter"] += 1
    items = []
    for i, fmt in enumerate(plan):
        log("erzeuge", fmt)
        try: items.append(make(fmt, st, out_dir, i))
        except Exception as e: log("!! Fehler bei", fmt, str(e)[:500])
    if DRY: log("DRY:", [x["file"] for x in items]); save_state(st); return
    # 5. hochladen
    keep = set(st["pending"].keys())
    if items or done: push_media(keep, [x["path"] for x in items])
    if items:
        for k in range(30):          # warten bis Raw-Link erreichbar
            try:
                urllib.request.urlopen(urllib.request.Request(RAW + items[-1]["file"], method="HEAD"), timeout=30); break
            except Exception: time.sleep(10)
    # 6. einreihen
    for it in items:
        ziel = [c for c in chans if counts[c["service"]] < ZIEL]
        ziel = [c for c in ziel if c["service"] not in gesperrt]
        log("Buffer:", it["file"]); ids = queue(it, ziel, gesperrt)
        for c in ziel:
            if c["id"] in ids: counts[c["service"]] += 1
        st["pending"][it["file"]] = {"posts": ids, "format": it["format"], "created": time.strftime("%Y-%m-%d %H:%M")}
        if it["format"] == "clip" and ids:
            for c in clips["clips"]:
                if c["id"] == it["clip_id"]: c["status"] = "eingereiht"; c["datei"] = it["file"]
            save_clips(clips)
        if it["format"] == "story":
            st["story_posted"].append(nxt); st["story_day"] = today
    save_state(st)
    commit_main(f"Lauf {time.strftime('%Y-%m-%d %H:%M')}: +{len(items)} Videos, -{len(done)} gepostet")
    print("ZUSAMMENFASSUNG", json.dumps({"entfernt": len(done), "neu": [x["file"] for x in items], "geplant_vorher": counts}, ensure_ascii=False))

if __name__ == "__main__":
    main()
