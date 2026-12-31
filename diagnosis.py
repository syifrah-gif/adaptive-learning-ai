from uuid import uuid4

from course_manager import get_course_data
from llm_client import MODEL, llm_client
from models import (
    DiagnosisResult,
    GeneratedAdaptiveExercise,
    StudentProgress,
    StudentSubmission,
)
from progress_store import count_consecutive_failures
from rag_store import retrieve_concept_context


# בונה את הוראות המורה למודל, כולל רשימת הנושאים של הקורס וכללי סיווג סוג הטעות.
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
  - הגדר error_type = "none"
  - כתוב 'פתרון תקין' ב-status
  - כתוב 'אין פער ידע' ב-identified_gap
  - הגדר weak_concept_id = None
  - תן חיזוק חיובי ב-feedback והמלץ על האתגר הבא ב-recommended_step.
3. אם יש טעות או חוסר:
  - הגדר is_correct = False
  - סווג במדויק את error_type:
    * "slip" — כאשר ניכר שהסטודנט מבין את המושג והרעיון המרכזי, אך נפל בטעות נקודתית (הקלדה, תחביר קטן, שכחת מקרה קצה אחד, טעות חישוב קלה).
    * "conceptual_gap" — כאשר יש חוסר הבנה מהותי של המושג, האלגוריתם, ההגדרה או הלוגיקה הנדרשת.
  - אל תגלה לסטודנט את הפתרון המלא! הסבר בעדינות מה הבעיה כדי שיוכל לתקן בעצמו, זהה במדויק את הטעות ב-identified_gap, ובחר את מזהה הצומת המתאים ביותר מתוך הרשימה למעלה עבור weak_concept_id.
  - תן צעד קטן ומכוון לבדיקה ב-recommended_step.
4. אם מופיעה היסטוריית פערים קודמים של הסטודנט והוא חוזר על אותו קושי, התייחס לכך ברגישות ובבהירות.
5. פנה לסטודנט בשמו הפרטי בצורה מעודדת וברורה.
6. אם מצורפים קטעים מתוך חומרי ההרצאה של הקורס, בסס את ההסבר, המונחים והדוגמאות שלך עליהם.
"""


# שולח את תשובת הסטודנט למודל, ומחזיר אבחון מובנה: תקין/לא, סוג הטעות, פער ומשוב בעברית.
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
    consecutive_failures = 0
    if progress:
        consecutive_failures = count_consecutive_failures(progress, concept_id)
        if progress.history:
            recent = progress.history[-3:]
            lines = [
                f"- נושא: {rec.concept_id} | תקין: {rec.is_correct} | סוג טעות: {rec.error_type} | פער: {rec.identified_gap}"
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
        f"מספר כישלונות רצופים קודמים בנושא זה: {consecutive_failures}\n"
        f"נוסח התרגיל שניתן לסטודנט:\n{submission.exercise_prompt}\n\n"
        f"היסטוריית תרגולים אחרונה של הסטודנט:\n{history_context}"
        f"{rag_section}\n\n"
        f"הפתרון שהסטודנט הגיש:\n{submission.code_or_answer}"
    )

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "system", "content": _build_system_instructions(course_data)},
            {"role": "user", "content": user_prompt},
        ],
        response_format=DiagnosisResult,
    )

    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise ValueError("המודל לא החזיר אבחון מובנה תקין.")

    # נירמול הגנתי: שומר על עקביות בין is_correct לבין error_type.
    if parsed.is_correct:
        parsed.error_type = "none"
    elif parsed.error_type == "none":
        parsed.error_type = "slip"

    return parsed


# מייצר בזמן אמת שאלת חיזוק או פירוק ממוקדת בטעות הספציפית, על בסיס חומרי הקורס ב-RAG.
def generate_adaptive_exercise(
    course_id: str,
    concept_id: str,
    identified_gap: str,
    effective_error_type: str,
    consecutive_failures: int,
    existing_prompts: list[str],
    mode: str = "reinforcement",
    step_label: str = "",
) -> dict:
    course_data = get_course_data(course_id)
    if not course_data:
        raise ValueError(f"לא נמצא מידע עבור הקורס: {course_id}")

    concepts_by_id = {c["concept_id"]: c for c in course_data.get("concepts", [])}
    concept = concepts_by_id.get(concept_id, {})
    concept_title = concept.get("title", concept_id)
    concept_desc = concept.get("description", "")

    # שליפת הקשר רלוונטי מחומרי הקורס ב-ChromaDB סביב הנושא והטעות שזוהתה.
    rag_query = f"{concept_title}\n{concept_desc}\n{identified_gap}"
    lecture_context = retrieve_concept_context(
        course_id, concept_id, rag_query, n_results=3
    )
    rag_section = (
        f"\n\nחומרי ההרצאה הרלוונטיים מהקורס (בסס עליהם את השאלה, המונחים והדוגמאות):\n{lecture_context}"
        if lecture_context
        else "\n\n(לא הועלו עדיין חומרי הרצאה נוספים לנושא זה — בסס את השאלה על הסילבוס והפער שזוהה.)"
    )

    # רשימת שאלות שכבר הוצגו לסטודנט כדי למנוע חזרה או ניסוח כפול.
    existing_section = (
        "\n".join(f"- {p.strip()}" for p in existing_prompts if p and p.strip())
        or "אין שאלות קודמות."
    )

    # התאמת אופי ורמת קושי השאלה לסוג הטעות ולשלב החיזוק.
    if mode == "scaffold":
        pedagogical_goal = (
            "הסטודנט מתקשה לתקן את השאלה הקודמת. צור שאלת פירוק בסיסית ופשוטה יותר (רמת קושי 1) "
            "שמבודדת רק את העיקרון או הצעד שבו נפל, כדי לבנות הבנה שלב-אחרי-שלב."
        )
    elif effective_error_type == "conceptual_gap" and "שלב 1" in step_label:
        pedagogical_goal = (
            "זוהה פער עקרוני (או רצף כישלונות) והסטודנט תיקן בעזרת משוב. "
            "צור שאלת חיזוק ממוקדת ובסיסית (רמת קושי 1) שבודקת הבנה עצמאית של העיקרון עצמו ללא רמזים."
        )
    elif effective_error_type == "conceptual_gap":
        pedagogical_goal = (
            "זוהה פער עקרוני והסטודנט כבר עבר שאלת חיזוק בסיסית. "
            "צור שאלת יישום חדשה (רמת קושי 2) שבודקת שהוא יודע ליישם את אותו עיקרון בהקשר חדש בעצמו."
        )
    else:
        pedagogical_goal = (
            "זוהתה טעות נקודתית/רגעית והסטודנט תיקן אותה. "
            "צור שאלת חיזוק קצרה וממוקדת (רמת קושי 1 או 2) שבודקת בדיוק את אותה נקודה/מקרה קצה "
            "שבה הסטודנט טעה, כדי לוודא שהוא פותר אותה נקי ובאופן עצמאי."
        )

    course_type_hint = (
        "זהו קורס תכנותי — נסח משימת קוד ברורה וקצרה (בלי לצרף קוד התחלתי או פתרון)."
        if course_data.get("is_programming_course")
        else "זהו קורס תיאורטי/מתמטי — נסח שאלה ברורה וממוקדת הדורשת הסבר, חישוב או נימוק."
    )

    system_prompt = f"""
אתה מורה פרטי אקדמי אדפטיבי בקורס "{course_data['course_title']}".
תפקידך להמציא בזמן אמת שאלת חיזוק חדשה ומדויקת לסטודנט בעברית.

כללים מחייבים:
1. השאלה חייבת להיות ממוקדת ישירות בפער/טעות שזוהתה ובנושא "{concept_title}".
2. {pedagogical_goal}
3. {course_type_hint}
4. אסור לחזור על אף אחת מהשאלות הקודמות או רק לשנות מספרים בצורה זהה — המצא תרחיש או דוגמה חדשה.
5. אם מצורפים קטעים מחומרי ההרצאה של הקורס, השתמש במונחים וברעיונות מתוך החומרים. אל תעתיק שאלות, תרגילים או דוגמאות שמופיעים בהם, כי הסטודנט כבר פתר אותם בכיתה.
6. אל תכלול פתרון או רמזים מוגזמים בתוך נוסח השאלה.
"""

    user_prompt = (
        f"נושא בקורס: {concept_title} ({concept_id})\n"
        f"תיאור הנושא בסילבוס: {concept_desc}\n"
        f"הטעות / הפער הספציפי שזוהה: {identified_gap}\n"
        f"סוג טעות אפקטיבי: {effective_error_type} | כישלונות רצופים בנושא: {consecutive_failures}\n"
        f"שלב חיזוק: {step_label or 'שאלת חיזוק ממוקדת'}"
        f"{rag_section}\n\n"
        f"שאלות שכבר קיימות או הוצגו (אין לחזור עליהן):\n{existing_section}"
    )

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=GeneratedAdaptiveExercise,
    )

    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise ValueError("המודל לא החזיר שאלת חיזוק תקינה.")

    # החזרת מילון תואם במלואו לפורמט התרגילים של course_data.json + שדות סימון אדפטיביים.
    # הסיומת האקראית מונעת התנגשות עם מזהים מסשנים קודמים שנשמרו ב-completed_exercises.
    return {
        "id": f"adaptive_{concept_id}_{uuid4().hex[:8]}",
        "concept_id": concept_id,
        "title": parsed.title,
        "difficulty": parsed.difficulty,
        "prompt": parsed.prompt,
        "is_adaptive": True,
        "adaptive_mode": mode,
        "focus_reason": parsed.focus_reason,
        "step_label": step_label,
    }