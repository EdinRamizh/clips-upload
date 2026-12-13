"""Hängt ein Video so oft an sich selbst an, bis es mindestens 61 s lang ist.
Aufruf: python3 mindestlaenge.py in.mp4 out.mp4 [min_sekunden]"""
import math, subprocess, sys
src, dst = sys.argv[1], sys.argv[2]
MIN = float(sys.argv[3]) if len(sys.argv) > 3 else 61.0
dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                           capture_output=True, text=True).stdout)
n = 1 if dur >= MIN else math.ceil(MIN / dur)
import os
lst = f"/tmp/_concat_{os.getpid()}.txt"
open(lst, "w").write("".join(f"file '{src}'\n" for _ in range(n)))
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                "-movflags", "+faststart", dst], check=True)
out = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", dst],
                           capture_output=True, text=True).stdout)
print(f"{src.split('/')[-1]}: {dur:.1f}s x{n} = {out:.1f}s")
