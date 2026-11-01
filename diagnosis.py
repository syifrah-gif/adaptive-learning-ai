from models import StudentSubmission, DiagnosisResult

def diagnose_submission(submission: StudentSubmission) -> DiagnosisResult:
    """
    Stub implementation for diagnosing recursion/search tree submissions.
    """
    return DiagnosisResult(
        status="זוהתה שגיאה לוגית בבסיס הרקורסיה",
        identified_gap="היעדר טיפול במקרה קצה (Base Case)",
        feedback=f"שלום {submission.student_name}, בניתוח הקוד בנושא {submission.topic} נראה שהפונקציה אינה עוצרת כאשר הקלט ריק או 0.",
        recommended_step="הוסיפי בדיקת תנאי עצירה בתחילת הפונקציה: if n <= 0: return base_value"
    )
