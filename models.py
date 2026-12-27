from pydantic import BaseModel, Field


class StudentSubmission(BaseModel):
    student_name: str = Field(..., description="שם הסטודנט")
    topic: str = Field(..., description="נושא התרגול")
    exercise_id: str = Field(..., description="מזהה התרגיל שנפתר")
    exercise_prompt: str = Field(..., description="תיאור התרגיל שניתן לסטודנט")
    code_or_answer: str = Field(..., description="הפתרון או הקוד שהסטודנט הזין")


class DiagnosisResult(BaseModel):
    is_correct: bool = Field(..., description="האם הפתרון נכון לחלוטין (True) או שיש בו טעות/פער (False)")
    status: str = Field(..., description="סטטוס האבחון (למשל: 'פתרון תקין' או 'נדרש שיפור')")
    identified_gap: str = Field(..., description="זיהוי פער הידע (או 'אין פער ידע' אם תקין)")
    weak_concept_id: str | None = Field(
        default=None,
        description="מזהה הנושא בקורס שבו זוהה הקושי, או None אם הפתרון תקין"
    )
    feedback: str = Field(..., description="משוב מילולי ממוקד ומעודד בעברית")
    recommended_step: str = Field(..., description="מה הצעד הבא שכדאי לבדוק")


class SubmissionRecord(BaseModel):
    timestamp: str
    exercise_id: str
    concept_id: str
    is_correct: bool
    identified_gap: str


class StudentProgress(BaseModel):
    student_name: str
    mastery: dict[str, float] = Field(default_factory=dict, description="רמת שליטה לכל צומת ידע (0.0 עד 1.0)")
    completed_exercises: list[str] = Field(default_factory=list, description="מזהי תרגילים שהושלמו בהצלחה")
    history: list[SubmissionRecord] = Field(default_factory=list, description="היסטוריית הגשות")