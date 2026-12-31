"""Hebrew voiceover via edge-tts (free, no key). Writes audio/*.mp3 and audio/voice.json (durations + word timings)."""
import asyncio, glob, json, os, subprocess, shutil
import edge_tts

def tool(name):
    p = shutil.which(name)
    if p: return p
    return glob.glob(os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\bin\{name}.exe"), recursive=True)[0]

H, A = "he-IL-HilaNeural", "he-IL-AvriNeural"
LINES = [
 ("s1", H, "-5%", "שתיים בלילה. עשרים שעות של תרגול על עיוור — ושוב טעיתי! הפתרון רק מראה תשובה סופית, בלי להסביר למה."),
 ("s2", H, "-5%", "זאת סתם טעות קטנה באתחול משתנה, או חוסר הבנה בסיסי מתחילת הסמסטר? אני מבזבזת שעות על חומר שאני כבר יודעת — ובסוף חוזרת על אותה טעות במבחן!"),
 ("s3", A, "+0%", "עצרי, נועה — אל תפתרי עוד עשרות שאלות סתם! הראי לי את דרך הפתרון. מצאתי: זו לא טעות רגעית — יש כאן פער ממוקד בהבנה."),
 ("s4a", A, "+0%", "במקום לבזבז שעות, עדכנתי את מפת הידע שלך — הנה תרגיל קצר אחד שסוגר בדיוק את הפער."),
 ("s4b", H, "+4%", "וואו... בשתי דקות הבנתי מה שלא הבנתי כל השבוע!"),
 ("s5", H, "+4%", "המערכת שלנו מחזירה לסטודנטים את הזמן והביטחון — כי לא צריך ללמוד קשה יותר, צריך ללמוד חכם!"),
]

async def one(id, voice, rate, text):
    words = []
    path = f"audio/{id}.mp3"
    with open(path, "wb") as f:
        async for c in edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary").stream():
            if c["type"] == "audio": f.write(c["data"])
            elif c["type"] == "WordBoundary":
                words.append([round(c["offset"]/1e7, 3), round((c["offset"]+c["duration"])/1e7, 3), c["text"]])
    d = float(subprocess.check_output([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]))
    return dict(id=id, voice=voice, text=text, dur=d, words=words)

async def main():
    res = await asyncio.gather(*(one(*l) for l in LINES))
    json.dump(res, open("audio/voice.json", "w", encoding="utf8"), ensure_ascii=False, indent=1)
    for r in res: print(r["id"], round(r["dur"], 2), " ".join(f"{w[2]}@{w[0]:.2f}" for w in r["words"]), "end", r["words"][-1][1])
    print("total", sum(r["dur"] for r in res))
if __name__ == "__main__": asyncio.run(main())
