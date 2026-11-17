from pydantic import BaseModel, Field


class ConceptNode(BaseModel):
    id: str = Field(..., description="מזהה ייחודי של צומת הידע (למשל: base_case)")
    title: str = Field(..., description="שם הנושא בעברית להצגה לסטודנט")
    description: str = Field(..., description="תיאור קצר של המושג הנלמד")
    prerequisites: list[str] = Field(default_factory=list, description="רשימת מזהי צמתים נדרשים כידע קודם")


class Exercise(BaseModel):
    id: str = Field(..., description="מזהה ייחודי של התרגיל")
    concept_id: str = Field(..., description="מזהה צומת הידע שאליו שייך התרגיל")
    difficulty: int = Field(..., ge=1, le=3, description="רמת קושי: 1=בסיסי, 2=בינוני, 3=אתגר")
    title: str = Field(..., description="כותרת התרגיל")
    prompt: str = Field(..., description="תיאור המשימה / השאלה לסטודנט")
    starter_code: str = Field(..., description="קוד התחלתי שייטען לתיבת הקוד")


class StudentSubmission(BaseModel):
    student_name: str = Field(..., description="שם הסטודנט")
    topic: str = Field(..., description="נושא התרגול")
    exercise_id: str = Field(..., description="מזהה התרגיל שנפתר")
    exercise_prompt: str = Field(..., description="תיאור התרגיל שניתן לסטודנט")
    code_or_answer: str = Field(..., description="קוד הרקורסיה או הפתרון שהוזן")


class DiagnosisResult(BaseModel):
    is_correct: bool = Field(..., description="האם הפתרון נכון לחלוטין (True) או שיש בו טעות/פער (False)")
    status: str = Field(..., description="סטטוס האבחון (למשל: 'פתרון תקין' או 'נדרש שיפור')")
    identified_gap: str = Field(..., description="זיהוי פער הידע (או 'אין פער ידע' אם תקין)")
    weak_concept_id: str | None = Field(
        default=None,
        description="מזהה צומת הידע שבו זוהה הקושי מתוך: base_case, recursive_step, call_tree, tree_traversal, bst_search (או None אם תקין)"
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