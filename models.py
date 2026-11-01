from pydantic import BaseModel, Field

class StudentSubmission(BaseModel):
    student_name: str = Field(..., description="שם הסטודנט")
    topic: str = Field(..., description="נושא התרגול (למשל: תנאי עצירה ברקורסיה)")
    code_or_answer: str = Field(..., description="קוד הרקורסיה או הפתרון שהוזן")

class DiagnosisResult(BaseModel):
    status: str = Field(..., description="סטטוס האבחון")
    identified_gap: str = Field(..., description="זיהוי פער הידע")
    feedback: str = Field(..., description="משוב מילולי ממוקד")
    recommended_step: str = Field(..., description="מה הצעד הבא שכדאי לבדוק")
