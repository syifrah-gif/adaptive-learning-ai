"""Timeline (timeline.js) + soundtrack: voice, synthesized SFX and a soft pad -> audio/mix.wav"""
import json, subprocess, wave
import numpy as np
from tts import tool
SR, DUR = 48000, 57.5
START = dict(s1=.6, s2=11.0, s3=23.5, s4a=35.8, s4b=43.2, s5=48.0)
V = json.load(open("audio/voice.json", encoding="utf8"))
# subtitle chunks: (first word index, text)
SUB = dict(
 s1=[(0,"שתיים בלילה."),(2,"עשרים שעות של תרגול על עיוור — ושוב טעיתי!"),(10,"הפתרון רק מראה תשובה סופית, בלי להסביר למה.")],
 s2=[(0,"זאת סתם טעות קטנה באתחול משתנה,"),(6,"או חוסר הבנה בסיסי מתחילת הסמסטר?"),(12,"אני מבזבזת שעות על חומר שאני כבר יודעת"),(20,"ובסוף חוזרת על אותה טעות במבחן!")],
 s3=[(0,"עצרי, נועה — אל תפתרי עוד עשרות שאלות סתם!"),(8,"הראי לי את דרך הפתרון."),(13,"מצאתי: זו לא טעות רגעית"),(18,"יש כאן פער ממוקד בהבנה.")],
 s4a=[(0,"במקום לבזבז שעות, עדכנתי את מפת הידע שלך"),(8,"הנה תרגיל קצר אחד שסוגר בדיוק את הפער.")],
 s4b=[(0,"וואו... בשתי דקות הבנתי מה שלא הבנתי כל השבוע!")],
 s5=[(0,"המערכת שלנו מחזירה לסטודנטים את הזמן והביטחון"),(7,"כי לא צריך ללמוד קשה יותר, צריך ללמוד חכם!")])
subs = []
for v in V:
    c, w, s = SUB[v["id"]], v["words"], START[v["id"]]
    for i, (k, txt) in enumerate(c):
        # guard against word-index drift: subtitle's first word must be the spoken word
        assert txt.split()[0].strip(".,!?—:") == w[k][2].strip(".,!?—:"), (txt, w[k][2])
        end = w[c[i+1][0]][0]-.05 if i+1 < len(c) else w[-1][1]+.3
        subs.append([round(s+w[k][0]-.08, 3), round(s+end, 3), txt])
open("timeline.js", "w", encoding="utf8").write("window.TL=" + json.dumps(dict(dur=DUR, start=START, subs=subs, voice=V), ensure_ascii=False))

n = int(SR*DUR); T = np.arange(n)/SR
voice = np.zeros(n); fx = np.zeros(n); pad = np.zeros(n)
def add(buf, at, x, g=1.):
    i = int(at*SR); x = x[:n-i]; buf[i:i+len(x)] += x*g
for v in V:
    raw = subprocess.check_output([tool("ffmpeg"), "-v", "error", "-i", f"audio/{v['id']}.mp3", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
    x = np.frombuffer(raw, np.float32).astype(float)
    x = x[:int((v["words"][-1][1]+.45)*SR)].copy(); f = int(.08*SR); x[-f:] *= np.linspace(1, 0, f)
    act = x[np.abs(x) > .02]; x *= .13/np.sqrt((act**2).mean())   # equal loudness for both voices
    add(voice, START[v["id"]], x)
rng = np.random.default_rng(1)
def tt(d): return np.arange(int(d*SR))/SR
def bell(f, d=1.4): t = tt(d); return (np.sin(2*np.pi*f*t)+.35*np.sin(2*np.pi*2*f*t)*np.exp(-3*t))*np.exp(-3.4*t)*np.minimum(1, t/.004)
def noise(d, lo, hi):
    k = int(d*SR); s = np.fft.rfft(rng.normal(size=k)); fr = np.fft.rfftfreq(k, 1/SR); s[(fr < lo) | (fr > hi)] = 0
    y = np.fft.irfft(s, k); return y/np.abs(y).max()
def whoosh(d, lo=300, hi=3500): return noise(d, lo, hi)*np.sin(np.pi*tt(d)/d)**2
for i, s in enumerate(np.arange(.2, 22.8, .5)):          # ticking clock
    t = tt(.05); add(fx, s, (np.sin(2*np.pi*(2300 if i % 2 else 1800)*t)+.4*noise(.05, 1500, 7000)[:len(t)])*np.exp(-110*t), .05 if s > 2 else .1)
def err(at, g):
    t = tt(.5); add(fx, at, np.tanh(2*np.sin(2*np.pi*155*t))*np.exp(-7*t)*np.minimum(1, t/.01), g); add(fx, at+.17, np.tanh(2*np.sin(2*np.pi*116*t))*np.exp(-6*t)*np.minimum(1, t/.01), g)
err(START["s1"]+4.76, .1)
t = tt(.7); add(fx, START["s2"]+10.42, np.sin(2*np.pi*(70*t+4*(1-np.exp(-20*t))))*np.exp(-7*t), .3)
add(fx, 22.7, whoosh(1.5), .13)
for k, f in enumerate([523, 659, 784]): add(fx, 23.3+k*.09, bell(f), .05)
s3 = START["s3"]; t = tt(1.7); add(fx, s3+5.7, np.sin(2*np.pi*(420*t+140*t*t))*np.sin(np.pi*t/1.7)*(.7+.3*np.sin(2*np.pi*14*t)), .035)
for i in range(3): add(fx, s3+5.7+1.65*((i+.75)/3.5), bell(880*2**(i*2/12), .5), .05)
add(fx, s3+7.35, bell(587, 1), .08); add(fx, s3+10.1, bell(440, 1), .06)
s4 = START["s4a"]
for i in range(5): add(fx, s4-.1+i*.17, bell([523, 587, 659, 784, 440][i], .5), .035)
add(fx, s4+3.5, whoosh(.7), .07)
for i in range(5): add(fx, s4+4.72+i*.14, noise(.02, 1500, 6000)*np.exp(-150*tt(.02)), .07)
for k, f in enumerate([523.25, 659.25, 784, 1046.5]): add(fx, s4+6.5+k*.07, bell(f, 2), .075)
add(fx, START["s5"]-.6, whoosh(1.3), .08)
for i, d in enumerate([.75, 1.6, 2.4]): add(fx, START["s5"]+d, bell([659, 784, 988][i], .9), .05)
for k, f in enumerate([261.6, 392, 523.25, 659.25, 784]): add(fx, START["s5"]+5.5+k*.06, bell(f, 2.6), .05)
def chord(a, b, fs, g, fade=1.2):
    env = np.clip((T-a)/fade, 0, 1)*np.clip((b-T)/fade, 0, 1)
    for f in fs: pad[:] += g*env*(np.sin(2*np.pi*f*T)+np.sin(2*np.pi*f*1.003*T)+.3*np.sin(4*np.pi*f*T))*(.8+.2*np.sin(2*np.pi*.17*T+f))
chord(-1, 12, [55, 110, 130.8], .011); chord(10.8, 24, [55, 103.8, 130.8, 155.6], .010)
chord(22.8, 30.5, [130.8, 196, 246.9, 329.6], .008); chord(29.3, 36.8, [110, 164.8, 220, 261.6], .008)
chord(35.5, 42.8, [87.3, 174.6, 220, 329.6], .008); chord(41.8, 49, [130.8, 196, 261.6, 329.6], .010)
chord(47.8, 53.8, [98, 196, 246.9, 392], .010); chord(52.8, 59, [130.8, 196, 261.6, 329.6, 392], .011)
out = voice+fx+pad; out *= np.clip((DUR-T)/.7, 0, 1); out *= .89/np.abs(out).max()
wv = wave.open("audio/mix.wav", "wb"); wv.setparams((1, 2, SR, 0, "NONE", "")); wv.writeframes((out*32767).astype("<i2").tobytes()); wv.close()
rms = lambda x: 20*np.log10(np.sqrt((x[np.abs(x) > 1e-3]**2).mean()))
print(f"voice {rms(voice):.1f} dB  fx {rms(fx):.1f}  pad {rms(pad):.1f}"); [print(s) for s in subs]
