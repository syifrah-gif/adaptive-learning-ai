import os
from dotenv import load_dotenv
from openai import OpenAI
from models import StudentSubmission, DiagnosisResult, StudentProgress
from knowledge_graph import KNOWLEDGE_GRAPH

load_dotenv()

client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL"),
    api_key=os.getenv("OPENAI_API_KEY"),
)
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")

CONCEPTS_LIST = "\n".join(
    f"- {cid}: {node.title} ({node.description})"
    for cid, node in KNOWLEDGE_GRAPH.items()
)

SYSTEM_INSTRUCTIONS = f"""
אתה מורה פרטי אדפטיבי למדעי המחשב המתמחה ברקורסיה ועצי חיפוש.
תפקידך לנתח את הקוד שהסטודנט כתב עבור התרגיל שניתן לו, ולהחזיר אבחון מובנה ומדויק בעברית.

צמתי הידע במערכת (השתמש במזהים המדויקים עבור weak_concept_id):
{CONCEPTS_LIST}

כללים מחייבים:
1. בדוק שהקוד אכן פותר את דרישות התרגיל הספציפי שניתן לסטודנט במלואן (כולל תנאי עצירה, מקרי קצה והחזרת ערכים).
2. אם הפתרון נכון לחלוטין:
   - הגדר is_correct = True
   - כתוב 'פתרון תקין' ב-status
   - כתוב 'אין פער ידע' ב-identified_gap
   - הגדר weak_concept_id = None
   - תן חיזוק חיובי ב-feedback והמלץ על האתגר הבא ב-recommended_step.
3. אם יש טעות או חוסר:
   - הגדר is_correct = False
   - אל תגלה לסטודנט את הפתרון המלא! הסבר בעדינות מה הבעיה הלוגית, זהה את מושג היסוד החסר ב-identified_gap, ובחר את מזהה הצומת המתאים ביותר מתוך הרשימה למעלה עבור weak_concept_id.
   - תן צעד קטן ומכוון לבדיקה ב-recommended_step.
4. אם מופיעה היסטוריית פערים קודמים של הסטודנט והוא חוזר על אותו קושי, התייחס לכך ברגישות ובבהירות.
5. פנה לסטודנט בשמו הפרטי בצורה מעודדת וברורה.
"""


def diagnose_submission(
    submission: StudentSubmission,
    progress: StudentProgress | None = None,
) -> DiagnosisResult:
    history_context = "אין היסטוריית הגשות קודמות."
    if progress and progress.history:
        recent = progress.history[-3:]
        lines = [
            f"- נושא: {rec.concept_id} | תקין: {rec.is_correct} | פער: {rec.identified_gap}"
            for rec in recent
        ]
        history_context = "\n".join(lines)

    user_prompt = (
        f"שם הסטודנט: {submission.student_name}\n"
        f"נושא התרגול: {submission.topic}\n"
        f"נוסח התרגיל שניתן לסטודנט:\n{submission.exercise_prompt}\n\n"
        f"היסטוריית תרגולים אחרונה של הסטודנט:\n{history_context}\n\n"
        f"הקוד שהסטודנט הגיש:\n{submission.code_or_answer}"
    )

    response = client.beta.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "developer", "content": SYSTEM_INSTRUCTIONS},
            {"role": "user", "content": user_prompt},
        ],
        response_format=DiagnosisResult,
    )

    return response.choices[0].message.parsed