"""edge-tts Wrapper: nutzt das CA-Bundle des Proxys. Aufruf: tts.py VOICE TEXTFILE OUT.mp3 OUT.json"""
import sys, json, asyncio, certifi
import os
if os.path.exists("/root/.ccr/ca-bundle.crt"): certifi.where = lambda: "/root/.ccr/ca-bundle.crt"
import edge_tts
voice, txt, out_mp3, out_json = sys.argv[1:5]
rate = sys.argv[5] if len(sys.argv) > 5 else "-6%"
pitch = sys.argv[6] if len(sys.argv) > 6 else "-3Hz"
async def main():
    c = edge_tts.Communicate(open(txt).read(), voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    words = []
    with open(out_mp3, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio": f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append({"t": ch["offset"] / 1e7, "d": ch["duration"] / 1e7, "w": ch["text"]})
    json.dump(words, open(out_json, "w"), ensure_ascii=False)
asyncio.run(main())
