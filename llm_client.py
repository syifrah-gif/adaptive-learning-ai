# מגדיר חיבור מרכזי אחד ל-LLM ואת שם המודל מתוך קובץ הסביבה (.env) עבור כל קבצי הפרויקט.
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# יצירת לקוח OpenAI-compatible (כגון Gemini) המשמש את כל הקריאות למודל במערכת.
llm_client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL", "").strip() or None,
    api_key=os.getenv("OPENAI_API_KEY"),
)
# שם המודל הפעיל; אם לא הוגדר ב-.env, משתמש בברירת המחדל.
MODEL = os.getenv("MODEL", "").strip() or "gemini-3.5-flash-lite"
