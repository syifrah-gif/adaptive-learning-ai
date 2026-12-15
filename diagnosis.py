import os
from dotenv import load_dotenv
from openai import OpenAI
from models import StudentSubmission, DiagnosisResult, StudentProgress
from course_manager import get_course_data
from rag_store import retrieve_concept_context

load_dotenv()

client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL"),
    api_key=os.getenv("OPENAI_API_KEY"),
)
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")


# בונה את הוראות המורה למודל, כולל רשימת הנושאים של הקורס.
# בונה את הוראות המורה למודל, כולל רשימת הנושאים של הקורס.
def _build_system_instructions(course_data: dict) -> str:
    concepts_list = "\n".join(
        f"- {c['concept_id']}: {c['title']} ({c['description']})"
        for c in course_data.get("concepts", [])
    )
    return f"""
אתה מורה פרטי אקדמי אדפטיבי בקורס "{course_data['course_title']}".
תפקידך לנתח את הפתרון שהסטודנט כתב עבור התרגיל שניתן לו, ולהחזיר אבחון מובנה ומדויק בעברית.

צמתי הידע בקורס זה (השתמש במזהים המדויקים עבור weak_concept_id):
{concepts_list}

כללים מחייבים:
1. בדוק שהפתרון אכן עונה על דרישות התרגיל הספציפי שניתן לסטודנט במלואן (כולל תנאי קצה, דיוק לוגי ונימוק).
2. אם הפתרון נכון לחלוטין:
  - הגדר is_correct = True
  - כתוב 'פתרון תקין' ב-status
  - כתוב 'אין פער ידע' ב-identified_gap
  - הגדר weak_concept_id = None
  - תן חיזוק חיובי ב-feedback והמלץ על האתגר הבא ב-recommended_step.
3. אם יש טעות או חוסר:
  - הגדר is_correct = False
  - אל תגלה לסטודנט את הפתרון המלא! הסבר בעדינות מה הבעיה, זהה את מושג היסוד החסר ב-identified_gap, ובחר את מזהה הצומת המתאים ביותר מתוך הרשימה למעלה עבור weak_concept_id.
  - תן צעד קטן ומכוון לבדיקה ב-recommended_step.
4. אם מופיעה היסטוריית פערים קודמים של הסטודנט והוא חוזר על אותו קושי, התייחס לכך ברגישות ובבהירות.
5. פנה לסטודנט בשמו הפרטי בצורה מעודדת וברורה.
6. אם מצורפים קטעים מתוך חומרי ההרצאה של הקורס, בסס את ההסבר, המונחים והדוגמאות שלך עליהם.
"""


# שולח את תשובת הסטודנט למודל, ומחזיר אבחון: נכון או לא, מה הפער, ומשוב בעברית.
# שולח את תשובת הסטודנט למודל, ומחזיר אבחון: נכון או לא, מה הפער, ומשוב בעברית.
def diagnose_submission(
    submission: StudentSubmission,
    course_id: str,
    concept_id: str,
    progress: StudentProgress | None = None,
) -> DiagnosisResult:
    course_data = get_course_data(course_id)
    if not course_data:
        raise ValueError(f"לא נמצא מידע עבור הקורס: {course_id}")

    history_context = "אין היסטוריית הגשות קודמות."
    if progress and progress.history:
        recent = progress.history[-3:]
        lines = [
            f"- נושא: {rec.concept_id} | תקין: {rec.is_correct} | פער: {rec.identified_gap}"
            for rec in recent
        ]
        history_context = "\n".join(lines)

    query = f"{submission.exercise_prompt}\n{submission.code_or_answer}"
    lecture_context = retrieve_concept_context(course_id, concept_id, query)
    rag_section = (
        f"\n\nקטעים רלוונטיים מתוך חומרי ההרצאה בקורס:\n{lecture_context}"
        if lecture_context
        else ""
    )

    user_prompt = (
        f"שם הסטודנט: {submission.student_name}\n"
        f"קורס: {course_data['course_title']}\n"
        f"נושא התרגול: {submission.topic}\n"
        f"נוסח התרגיל שניתן לסטודנט:\n{submission.exercise_prompt}\n\n"
        f"היסטוריית תרגולים אחרונה של הסטודנט:\n{history_context}"
        f"{rag_section}\n\n"
        f"הפתרון שהסטודנט הגיש:\n{submission.code_or_answer}"
    )

    response = client.beta.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "developer", "content": _build_system_instructions(course_data)},
            {"role": "user", "content": user_prompt},
        ],
        response_format=DiagnosisResult,
    )

    return response.choices[0].message.parsed