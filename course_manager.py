import base64
import json
import mimetypes
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from pptx import Presentation
from pypdf import PdfReader

load_dotenv()

DATA_DIR = Path("data")
COURSES_DIR = DATA_DIR / "courses"
CATALOG_FILE = DATA_DIR / "courses_catalog.json"

llm_client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL"),
    api_key=os.getenv("OPENAI_API_KEY"),
)
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")


# --- מודלים מובנים לבניית קורס מתוך סילבוס (Pydantic) ---

class GeneratedExercise(BaseModel):
    id: str = Field(description="מזהה ייחודי באנגלית, למשל ex_1")
    concept_id: str = Field(description="מזהה המושג שאליו התרגיל שייך")
    title: str = Field(description="כותרת קצרה לתרגיל בעברית")
    difficulty: int = Field(ge=1, le=3, description="רמת קושי: 1=בסיסי, 2=בינוני, 3=אתגר")
    prompt: str = Field(description="נוסח השאלה או המשימה המלאה לסטודנט בעברית")
    starter_code: str = Field(
        default="",
        description="קוד התחלתי אם זה קורס תכנותי, או תבנית תשובה/ריק אם זה קורס תיאורטי או מתמטי",
    )


class GeneratedConcept(BaseModel):
    concept_id: str = Field(description="מזהה באנגלית באותיות קטנות וקו תחתון, למשל recursion_basics")
    title: str = Field(description="שם הנושא בעברית כפי שמופיע בסילבוס")
    description: str = Field(description="תיאור קצר של מטרות הלמידה בנושא זה")
    difficulty_level: int = Field(ge=1, le=3, description="1=התחלת הסמסטר/בסיסי, 2=אמצע, 3=מתקדם")
    prerequisites: list[str] = Field(
        default_factory=list,
        description="רשימת מזהי concept_id קודמים שצריך לשלוט בהם לפני נושא זה",
    )


class GeneratedCourseStructure(BaseModel):
    course_title: str = Field(description="שם הקורס הרשמי כפי שמופיע בסילבוס")
    is_programming_course: bool = Field(
        description="האם הקורס כולל כתיבת קוד (True) או שהוא תיאורטי/מתמטי (False)"
    )
    concepts: list[GeneratedConcept] = Field(
        description="רשימת הנושאים של הקורס מסודרת מהקל לכבד לפי סדר הסילבוס"
    )
    exercises: list[GeneratedExercise] = Field(
        description="2 תרגילים לכל מושג (אחד בסיסי ואחד בינוני/מתקדם) המותאמים לסילבוס"
    )


# --- ניהול קטלוג הקורסים המשותף ---

# הופך שם קורס למזהה תיקייה: רווחים הופכים לקו תחתון, ותווים לא תקינים נמחקים.
# הופך שם קורס למזהה תיקייה: רווחים הופכים לקו תחתון, ותווים לא תקינים נמחקים.
def _slugify_course_id(name: str) -> str:
    clean = re.sub(r"\s+", "_", name.strip())
    clean = re.sub(r"[^\w\u0590-\u05FF_-]", "", clean)
    return clean.lower() or "course_default"


# קורא את רשימת כל הקורסים מהקטלוג. אם אין קובץ, מחזיר רשימה ריקה.
# קורא את רשימת כל הקורסים מהקטלוג. אם אין קובץ, מחזיר רשימה ריקה.
def load_courses_catalog() -> list[dict]:
    """מחזיר את רשימת כל הקורסים הקיימים במערכת (משותף לכל הסטודנטים)."""
    if not CATALOG_FILE.exists():
        return []
    return json.loads(CATALOG_FILE.read_text(encoding="utf-8"))


# שומר את רשימת הקורסים לקובץ הקטלוג.
# שומר את רשימת הקורסים לקובץ הקטלוג.
def save_courses_catalog(catalog: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_FILE.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# טוען את הנושאים והתרגילים של קורס אחד. אם הקורס לא קיים, מחזיר None.
# טוען את הנושאים והתרגילים של קורס אחד. אם הקורס לא קיים, מחזיר None.
def get_course_data(course_id: str) -> dict | None:
    """טוען את גרף הידע והתרגילים של קורס ספציפי."""
    course_file = COURSES_DIR / course_id / "course_data.json"
    if not course_file.exists():
        return None
    return json.loads(course_file.read_text(encoding="utf-8"))


# מחזיר את תיקיית החומרים של הקורס, ויוצר אותה אם היא עדיין לא קיימת.
# מחזיר את תיקיית החומרים של הקורס, ויוצר אותה אם היא עדיין לא קיימת.
def get_course_materials_dir(course_id: str) -> Path:
    path = COURSES_DIR / course_id / "materials"
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- חילוץ טקסט מסילבוס ---

# מוציא טקסט מקובץ PDF, מצגת, או קובץ טקסט. אם הסוג לא נתמך, מחזיר טקסט ריק.
# מוציא טקסט מקובץ PDF, מצגת, או קובץ טקסט. אם הסוג לא נתמך, מחזיר טקסט ריק.
def extract_text_from_file(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        return "\n\n".join(
            (page.extract_text() or "").strip()
            for page in reader.pages
            if (page.extract_text() or "").strip()
        )
    if suffix == ".pptx":
        prs = Presentation(str(file_path))
        slides = []
        for slide in prs.slides:
            texts = [
                shape.text_frame.text.strip()
                for shape in slide.shapes
                if shape.has_text_frame and shape.text_frame.text.strip()
            ]
            if texts:
                slides.append("\n".join(texts))
        return "\n\n".join(slides)
    if suffix in {".txt", ".md"}:
        return file_path.read_text(encoding="utf-8")
    return ""


# קורא סילבוס, מבקש מהמודל לבנות נושאים ותרגילים, ושומר את הקורס בקטלוג.
# קורא סילבוס, מבקש מהמודל לבנות נושאים ותרגילים, ושומר את הקורס בקטלוג.
def create_course_from_syllabus(
    course_name: str,
    syllabus_file_path: Path,
    created_by: str,
) -> dict:
    """
    שלב חובה בפתיחת קורס חדש:
    קורא את הסילבוס, בונה ממנו גרף ידע מדורג מהקל לכבד + תרגילי פתיחה,
    ורושם את הקורס בקטלוג המשותף לכל הסטודנטים.
    """
    if not syllabus_file_path or not syllabus_file_path.exists():
        raise ValueError("חובה להעלות קובץ סילבוס כדי לפתוח קורס חדש.")

    course_id = _slugify_course_id(course_name)
    course_dir = COURSES_DIR / course_id
    course_dir.mkdir(parents=True, exist_ok=True)

    # שמירת קובץ הסילבוס בתיקיית הקורס
    saved_syllabus = course_dir / f"syllabus_{syllabus_file_path.name}"
    if syllabus_file_path.resolve() != saved_syllabus.resolve():
        saved_syllabus.write_bytes(syllabus_file_path.read_bytes())

    suffix = syllabus_file_path.suffix.lower()
    image_extensions = {".png", ".jpg", ".jpeg", ".webp"}

    instructions = """
אתה מומחה לתכנון תוכניות לימודים אקדמיות ובניית גרפי ידע אדפטיביים.
קיבלת קובץ סילבוס של קורס אקדמי.
עליך לבצע את הפעולות הבאות בדייקנות:
1. חלץ את כל נושאי הלימוד המרכזיים של הקורס לפי סדר הסילבוס (מההתחלה הקלה אל הנושאים המתקדמים בסוף הסמסטר).
2. הגדר לכל נושא מזהה באנגלית (concept_id), שם ברור בעברית, תיאור קצר, רמת קושי (1 עד 3), ודרישות קדם (prerequisites) מתוך הנושאים הקודמים ברשימה.
   - לנושא הראשון (או לנושאי היסוד) רשימת prerequisites תהיה ריקה [].
   - לנושאים מתקדמים יותר ציין אילו מזהי נושאים קודמים נדרשים לפני שניתן לתרגל אותם.
3. צור 2 תרגילי תרגול לכל נושא (אחד ברמת קושי 1 ואחד ברמת קושי 2) המבוססים על הסילבוס, כדי שסטודנטים יוכלו להתחיל לתרגל מיד.
   - אם זה קורס תכנותי, ספק קוד התחלתי קצר ב-starter_code. אם זה קורס תיאורטי או מתמטי, השאר את starter_code ריק.
"""

    if suffix in image_extensions:
        mime_type, _ = mimetypes.guess_type(str(syllabus_file_path))
        b64_data = base64.b64encode(syllabus_file_path.read_bytes()).decode("utf-8")
        user_content = [
            {"type": "text", "text": f"שם הקורס: {course_name}\nנתח את הסילבוס שבתמונה:"},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type or 'image/png'};base64,{b64_data}"}},
        ]
    else:
        raw_syllabus = extract_text_from_file(syllabus_file_path)
        if not raw_syllabus.strip():
            raise ValueError("לא הצלחתי לחלץ טקסט מקובץ הסילבוס. נסה להעלות PDF, PPTX או תמונה.")
        user_content = f"שם הקורס: {course_name}\n\nתוכן הסילבוס:\n{raw_syllabus}"

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "developer", "content": instructions},
            {"role": "user", "content": user_content},
        ],
        response_format=GeneratedCourseStructure,
    )

    structure: GeneratedCourseStructure = response.choices[0].message.parsed

    course_payload = {
        "course_id": course_id,
        "course_title": course_name.strip() or structure.course_title,
        "is_programming_course": structure.is_programming_course,
        "created_by": created_by,
        "concepts": [c.model_dump() for c in structure.concepts],
        "exercises": [e.model_dump() for e in structure.exercises],
    }

    (course_dir / "course_data.json").write_text(
        json.dumps(course_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # עדכון הקטלוג המשותף לכל הסטודנטים
    catalog = [c for c in load_courses_catalog() if c["course_id"] != course_id]
    catalog.append(
        {
            "course_id": course_id,
            "course_title": course_payload["course_title"],
            "created_by": created_by,
            "concepts_count": len(structure.concepts),
        }
    )
    save_courses_catalog(catalog)

    return course_payload