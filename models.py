from typing import Literal

from pydantic import BaseModel, Field

# סיווג מובנה של סוג הטעות: ללא טעות, טעות רגעית/נקודתית, או פער עקרוני בהבנת המושג.
ErrorType = Literal["none", "slip", "conceptual_gap"]


# מייצג הגשה אחת של סטודנט עבור תרגיל (שם, נושא, נוסח התרגיל והפתרון).
class StudentSubmission(BaseModel):
    student_name: str = Field(..., description="שם הסטודנט")
    topic: str = Field(..., description="נושא התרגול")
    exercise_id: str = Field(..., description="מזהה התרגיל שנפתר")
    exercise_prompt: str = Field(..., description="תיאור התרגיל שניתן לסטודנט")
    code_or_answer: str = Field(..., description="הפתרון או הקוד שהסטודנט הזין")


# מייצג את תוצאת האבחון המובנה שמחזיר המודל: תקין/לא, סוג טעות, פער, משוב והמלצה.
class DiagnosisResult(BaseModel):
    is_correct: bool = Field(
        ..., description="האם הפתרון נכון לחלוטין (True) או שיש בו טעות/פער (False)"
    )
    error_type: ErrorType = Field(
        default="none",
        description=(
            "סיווג הטעות: 'none' אם הפתרון תקין, "
            "'slip' לטעות רגעית/הקלדה/מקרה קצה נקודתי כשהרעיון מובן, "
            "'conceptual_gap' לפער עקרוני בהבנת המושג או הלוגיקה"
        ),
    )
    status: str = Field(..., description="סטטוס האבחון (למשל: 'פתרון תקין' או 'נדרש שיפור')")
    identified_gap: str = Field(..., description="זיהוי פער הידע (או 'אין פער ידע' אם תקין)")
    weak_concept_id: str | None = Field(
        default=None,
        description="מזהה הנושא בקורס שבו זוהה הקושי, או None אם הפתרון תקין",
    )
    feedback: str = Field(..., description="משוב מילולי ממוקד ומעודד בעברית")
    recommended_step: str = Field(..., description="מה הצעד הבא שכדאי לבדוק")


# מבנה פלט מובנה ליצירת שאלת חיזוק או פירוק בזמן אמת מהמודל.
class GeneratedAdaptiveExercise(BaseModel):
    title: str = Field(..., description="כותרת קצרה לתרגיל החיזוק בעברית")
    difficulty: int = Field(
        ge=1, le=3, description="רמת קושי: 1=פירוק/בסיסי, 2=יישום/בינוני, 3=אתגר"
    )
    prompt: str = Field(..., description="נוסח שאלת החיזוק המלאה לסטודנט בעברית")
    focus_reason: str = Field(
        ..., description="הסבר קצר בעברית על הטעות או המושג שהשאלה מחזקת"
    )


# מייצג רשומה אחת בהיסטוריית ההגשות של הסטודנט (זמן, תרגיל, תוצאה וסוג טעות).
class SubmissionRecord(BaseModel):
    timestamp: str
    exercise_id: str
    concept_id: str
    is_correct: bool
    identified_gap: str
    # ברירת מחדל "none" שומרת על תאימות לאחור עם רשומות ישנות ב-student_progress.json.
    error_type: str = Field(default="none", description="סוג הטעות שנרשם בהגשה")


# מייצג את פרופיל ההתקדמות המלא של סטודנט בקורס: ציוני שליטה, תרגילים שהושלמו והיסטוריה.
class StudentProgress(BaseModel):
    student_name: str
    mastery: dict[str, float] = Field(
        default_factory=dict, description="רמת שליטה לכל צומת ידע (0.0 עד 1.0)"
    )
    completed_exercises: list[str] = Field(
        default_factory=list, description="מזהי תרגילים שהושלמו בהצלחה"
    )
    history: list[SubmissionRecord] = Field(
        default_factory=list, description="היסטוריית הגשות"
    )
    # ברירת מחדל None שומרת על תאימות לאחור עם קובצי התקדמות ישנים.
    adaptive_state: dict | None = Field(
        default=None, description="מצב חיזוק פתוח להמשך בכניסה הבאה, או None אם אין"
    )