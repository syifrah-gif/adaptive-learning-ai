"""render.py stills t1 t2 ...  -> qa/t_*.png | render.py -> final_video_1.mp4 (parallel deterministic frame capture)"""
import sys, subprocess, base64, os, tempfile, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from playwright.sync_api import sync_playwright
from tts import tool
FPS, DUR, WORKERS = 30, 57.5, 6
PAGE, OUT = os.environ.get("PAGE", "index.html"), os.environ.get("OUT", "final_video_1.mp4")
URL = Path(PAGE).resolve().as_uri()
def page_of(p):
    b = p.chromium.launch(channel="chrome", headless=True)
    pg = b.new_page(viewport=dict(width=1920, height=1080)); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL); pg.wait_for_function("window.ready===1", timeout=20000)
    if errs: raise RuntimeError(errs)
    return b, pg
def segment(a):
    i, f0, f1, out = a
    ff = subprocess.Popen([tool("ffmpeg"), "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-threads", "2", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", out], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b, pg = page_of(p); cdp = pg.context.new_cdp_session(pg)
        for f in range(f0, f1):
            pg.evaluate("t=>seek(t)", f/FPS)
            ff.stdin.write(base64.b64decode(cdp.send("Page.captureScreenshot", dict(format="jpeg", quality=96))["data"]))
        b.close()
    ff.stdin.close()
    if ff.wait(): raise RuntimeError("ffmpeg failed")
    return out
def stills(ts):
    with sync_playwright() as p:
        b, pg = page_of(p)
        for t in ts: pg.evaluate("t=>seek(t)", t); pg.screenshot(path=f"qa/t_{t:05.2f}.png")
        b.close()
if __name__ == "__main__":
    t0 = time.time()
    if sys.argv[1:2] == ["stills"]: stills([float(x) for x in sys.argv[2:]])
    else:
        n = round(FPS*DUR); chunk = 75
        with tempfile.TemporaryDirectory() as d:
            jobs = [(i, f, min(n, f+chunk), os.path.join(d, f"s{i:03}.mp4")) for i, f in enumerate(range(0, n, chunk))]
            with ProcessPoolExecutor(WORKERS) as ex: outs = list(ex.map(segment, jobs))
            lst = os.path.join(d, "l.txt"); open(lst, "w").write("".join(f"file '{os.path.basename(o)}'\n" for o in outs))
            subprocess.check_call([tool("ffmpeg"), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", "audio/mix.wav", "-c:v", "copy", "-af", "pan=stereo|c0=0.707*c0|c1=0.707*c0,volume=4dB,alimiter=limit=0.8:level=false", "-c:a", "aac", "-b:a", "192k", "-t", str(DUR), "-movflags", "+faststart", OUT])
    print(f"done in {time.time()-t0:.0f}s")
