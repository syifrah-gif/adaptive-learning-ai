import copy
import shutil
from pathlib import Path

import gradio as gr

from course_manager import (
    create_course_from_syllabus,
    get_course_data,
    get_course_materials_dir,
    load_courses_catalog,
)
from diagnosis import diagnose_submission, generate_adaptive_exercise
from models import StudentProgress, StudentSubmission
from progress_store import (
    FAILURE_THRESHOLD,
    classify_effective_error,
    count_consecutive_failures,
    get_student_progress,
    required_reinforcement_count,
    update_student_progress,
)
from rag_store import build_course_knowledge_base

MASTERY_THRESHOLD = 0.7

custom_css = """
.gradio-container, .markdown-body, p, h1, h2, h3, li {
    direction: rtl !important;
    text-align: right !important;
    unicode-bidi: plaintext;
}
code {
    direction: ltr !important;
    unicode-bidi: isolate !important;
    display: inline-block;
    padding: 1px 5px;
    border-radius: 4px;
}
input, textarea {
    direction: rtl !important;
    text-align: right !important;
}
#code_box textarea {
    direction: ltr !important;
    text-align: left !important;
    font-family: monospace;
}
"""


# בונה את רשימת הקורסים שמופיעה בתפריט הבחירה.
def _get_course_choices() -> list[tuple[str, str]]:
    catalog = load_courses_catalog()
    return [(f"{c['course_title']} ({c['concepts_count']} נושאים)", c["course_id"]) for c in catalog]


# בודק אם מותר לתרגל נושא: כל הנושאים הקודמים כבר עברו את סף השליטה.
def _is_concept_unlocked(concept: dict, progress: StudentProgress) -> bool:
    for prereq_id in concept.get("prerequisites", []):
        if progress.mastery.get(prereq_id, 0.0) < MASTERY_THRESHOLD:
            return False
    return True


# בוחר את התרגיל הבא לפי הפער האחרון, סדר הנושאים, ומה שהסטודנט כבר סיים.
def _recommend_next_exercise(
    course_data: dict, progress: StudentProgress, weak_concept_id: str | None = None
) -> dict | None:
    concepts = course_data.get("concepts", [])
    exercises = course_data.get("exercises", [])
    if not exercises:
        return None
    concepts_by_id = {c["concept_id"]: c for c in concepts}

    target_concept_id = None
    if weak_concept_id and weak_concept_id in concepts_by_id:
        if _is_concept_unlocked(concepts_by_id[weak_concept_id], progress):
            target_concept_id = weak_concept_id

    if not target_concept_id:
        for concept in concepts:
            cid = concept["concept_id"]
            if _is_concept_unlocked(concept, progress) and progress.mastery.get(cid, 0.0) < MASTERY_THRESHOLD:
                target_concept_id = cid
                break

    if not target_concept_id and concepts:
        target_concept_id = concepts[-1]["concept_id"]

    candidates = [e for e in exercises if e["concept_id"] == target_concept_id] or exercises
    uncompleted = [e for e in candidates if e["id"] not in progress.completed_exercises]
    pool = uncompleted or candidates
    pool.sort(key=lambda e: e.get("difficulty", 1))
    return pool[0]


# שומר קבצי חומר בתיקיית הקורס ומעדכן את מאגר החיפוש.
def _save_and_index_materials(course_id: str, files) -> int:
    mat_dir = get_course_materials_dir(course_id)
    for f in files:
        src = Path(f)
        shutil.copy2(src, mat_dir / src.name)
    return build_course_knowledge_base(course_id)


# בונה את טקסט מפת השליטה: אחוז לכל נושא, וסימון אם הוא פתוח, נעול, או נשלט.
def format_progress_board(course_data: dict | None, progress: StudentProgress | None) -> str:
    if not course_data or not progress:
        return "### בחרי קורס קיים או פתחי קורס חדש מסילבוס כדי להתחיל."

    lines = [
        f"### מפת שליטה — {course_data['course_title']}",
        f"**סטודנט/ית:** {progress.student_name}\n",
    ]
    for concept in course_data.get("concepts", []):
        cid = concept["concept_id"]
        score = progress.mastery.get(cid, 0.0)
        pct = int(score * 100)
        unlocked = _is_concept_unlocked(concept, progress)
        if score >= MASTERY_THRESHOLD:
            badge = "✅ נשלט"
        elif unlocked:
            badge = "🔄 פתוח לתרגול"
        else:
            badge = "🔒 נדרש ידע קודם"
        lines.append(f"- **{concept['title']}**: {pct}% ({badge})")

    lines.append(f"\n**תרגילים שהושלמו בהצלחה:** {len(progress.completed_exercises)}")
    return "\n".join(lines)


# יוצר מבנה מצב ריק למעקב אחרי תרגילים אדפטיביים ושאלות חיזוק במהלך הסשן.
def _empty_adaptive_state() -> dict:
    return {
        "active_exercise": None,         # מילון התרגיל המוצג כרגע (רגיל או אדפטיבי)
        "pending_exercise": None,        # שאלת חיזוק שנוצרה וממתינה ללחיצה על "המשך"
        "remaining_reinforcements": 0,   # כמה שאלות חיזוק נקיות עוד נדרשות לפני חזרה למאגר
        "reinforcement_context": None,   # פרטי הטעות שדורשת חיזוק (מושג, פער, סוג טעות, כישלונות)
        "had_mistake_on_current": False, # האם הייתה לפחות טעות אחת בשאלה הנוכחית
        "generated_prompts": [],         # נוסחי שאלות שכבר נוצרו בסשן למניעת כפילויות
        "adaptive_counter": 0,           # מונה ליצירת מזהים ייחודיים לשאלות אדפטיביות
    }


# משכפל בבטחה את מצב הסשן האדפטיבי כדי למנוע שיתוף אובייקטים בין בקשות.
def _clone_adaptive_state(adaptive_state: dict | None) -> dict:
    if not isinstance(adaptive_state, dict):
        return _empty_adaptive_state()
    state = _empty_adaptive_state()
    state.update(copy.deepcopy(adaptive_state))
    return state


# בונה תווית שלב קריאה בעברית עבור שאלת החיזוק (למשל "שלב 1 מתוך 2").
def _build_step_label(ctx: dict, remaining: int, mode: str) -> str:
    if mode == "scaffold":
        return "שאלת פירוק מדורגת (בניית יסודות)"
    total = max(ctx.get("total_required", remaining), remaining)
    if total >= 2:
        current_step = total - remaining + 1
        stage_desc = "חיזוק בסיסי" if current_step == 1 else "יישום עצמאי"
        return f"שלב {current_step} מתוך {total} — {stage_desc}"
    return "שאלת חיזוק ממוקדת"


# מפיק שאלת חיזוק או פירוק בזמן אמת מה-RAG ומעדכן את רשימת הנוסחים שכבר הוצגו.
def _create_adaptive_for_state(
    course_id: str,
    course_data: dict,
    state: dict,
    mode: str = "reinforcement",
) -> dict:
    ctx = state["reinforcement_context"]
    target_concept_id = ctx["concept_id"]

    # אוסף את כל נוסחי השאלות הקיימים בנושא + השאלות האדפטיביות שכבר נוצרו למניעת כפילויות.
    static_prompts = [
        e["prompt"]
        for e in course_data.get("exercises", [])
        if e.get("concept_id") == target_concept_id
    ]
    existing_prompts = static_prompts + list(state["generated_prompts"])

    state["adaptive_counter"] += 1
    step_label = _build_step_label(ctx, state["remaining_reinforcements"], mode)

    adaptive_ex = generate_adaptive_exercise(
        course_id=course_id,
        concept_id=target_concept_id,
        identified_gap=ctx["identified_gap"],
        effective_error_type=ctx["effective_error"],
        consecutive_failures=ctx["consecutive_failures"],
        existing_prompts=existing_prompts,
        exercise_index=state["adaptive_counter"],
        mode=mode,
        step_label=step_label,
    )
    state["generated_prompts"].append(adaptive_ex["prompt"])
    return adaptive_ex


# בונה את כרטיס התרגיל שמוצג לסטודנט: כותרת, נושא, קושי, וסימון אם זו שאלת חיזוק אדפטיבית.
def format_exercise_card(course_data: dict | None, exercise: dict | None) -> str:
    if not course_data or not exercise:
        return "### ממתין לבחירת קורס..."
    difficulty_map = {1: "בסיסי ⭐", 2: "בינוני ⭐⭐", 3: "אתגר ⭐⭐⭐"}
    concepts_map = {c["concept_id"]: c["title"] for c in course_data.get("concepts", [])}
    concept_title = concepts_map.get(exercise["concept_id"], exercise["concept_id"])

    if exercise.get("is_adaptive"):
        header_badge = (
            "🧩 שאלת פירוק מותאמת אישית"
            if exercise.get("adaptive_mode") == "scaffold"
            else "🎯 שאלת חיזוק מותאמת אישית"
        )
        step_suffix = f" ({exercise['step_label']})" if exercise.get("step_label") else ""
        focus_line = (
            f"\n**מיקוד החיזוק:** {exercise['focus_reason']}"
            if exercise.get("focus_reason")
            else ""
        )
        return (
            f"### {header_badge}{step_suffix}: {exercise['title']}\n"
            f"**נושא בסילבוס:** {concept_title} | **רמת קושי:** {difficulty_map.get(exercise.get('difficulty', 1), '')}"
            f"{focus_line}\n\n"
            f"{exercise['prompt']}"
        )

    return (
        f"### תרגיל מומלץ עבורך: {exercise['title']}\n"
        f"**נושא בסילבוס:** {concept_title} | **רמת קושי:** {difficulty_map.get(exercise.get('difficulty', 1), '')}\n\n"
        f"{exercise['prompt']}"
    )


# טוען קורס וסטודנט (מאפס מצב אדפטיבי בטעינת קורס חדש) ובוחר את התרגיל שיוצג על המסך.
def load_student_session(
    name: str,
    course_id: str | None,
    last_weak_id: str = "",
    adaptive_state: dict | None = None,
    reset_adaptive: bool = True,
):
    state = _empty_adaptive_state() if reset_adaptive else _clone_adaptive_state(adaptive_state)

    if not course_id:
        return (
            "⚠️ אנא בחרי קורס מהרשימה או פתחי קורס חדש בלשונית השנייה.",
            "### לא נבחר קורס",
            "",
            "",
            "",
            "",
            state,
        )

    course_data = get_course_data(course_id)
    if not course_data:
        return "⚠️ הקורס לא נמצא.", "### שגיאה בטעינת הקורס", "", "", "", "", state

    progress = get_student_progress(name, course_id)

    # 1. אם כבר הוכנה שאלת חיזוק בעקבות תיקון טעות — מציגים אותה לפני חזרה למאגר הקורס.
    if state["pending_exercise"]:
        ex = state["pending_exercise"]
        state["pending_exercise"] = None
    # 2. אם הסטודנט נתקע בשאלה הנוכחית אחרי טעות ולחץ "המשך" — יוצרים שאלת פירוק פשוטה יותר.
    elif state["had_mistake_on_current"] and state["reinforcement_context"]:
        ex = _create_adaptive_for_state(course_id, course_data, state, mode="scaffold")
    # 3. אם עדיין נותרו שאלות חיזוק נדרשות — מייצרים את שאלת החיזוק הבאה.
    elif state["remaining_reinforcements"] > 0 and state["reinforcement_context"]:
        ex = _create_adaptive_for_state(course_id, course_data, state, mode="reinforcement")
    # 4. אחרת — מסלול ההתקדמות הרגיל מתוך מאגר השאלות של הקורס.
    else:
        ex = _recommend_next_exercise(
            course_data, progress, weak_concept_id=last_weak_id or None
        )

    if not ex:
        return (
            format_progress_board(course_data, progress),
            "### אין תרגילים זמינים בקורס זה",
            "",
            "",
            "",
            "",
            state,
        )

    state["active_exercise"] = ex
    state["had_mistake_on_current"] = False

    return (
        format_progress_board(course_data, progress),
        format_exercise_card(course_data, ex),
        ex["id"],
        "",
        "",
        "",
        state,
    )


# מעביר לתרגיל המומלץ הבא תוך שמירה על תור שאלות החיזוק האדפטיביות.
def load_next_exercise(
    name: str,
    course_id: str | None,
    last_weak_id: str = "",
    adaptive_state: dict | None = None,
):
    return load_student_session(
        name=name,
        course_id=course_id,
        last_weak_id=last_weak_id,
        adaptive_state=adaptive_state,
        reset_adaptive=False,
    )


# שולח את התשובה לאבחון, מעדכן שליטה והיסטוריה, ומנהל את יצירת שאלות החיזוק האדפטיביות.
def handle_diagnosis(
    name: str,
    course_id: str | None,
    current_ex_id: str,
    code: str,
    adaptive_state: dict | None = None,
):
    state = _clone_adaptive_state(adaptive_state)

    if not course_id:
        return "⚠️ אנא בחרי קורס קודם.", gr.update(), "", state
    if not code or not code.strip():
        return (
            "⚠️ אנא הזיני פתרון לפני לחיצה על 'אבחן פתרון'.",
            gr.update(),
            gr.update(),
            state,
        )

    clean_name = name.strip() or "סטודנט אורח"
    course_data = get_course_data(course_id)
    if not course_data:
        return "⚠️ הקורס לא נמצא.", gr.update(), "", state
    progress = get_student_progress(clean_name, course_id)

    # מאתר קודם את התרגיל הפעיל (כדי לתמוך גם בשאלות חיזוק אדפטיביות שלא נשמרות ב-course_data.json).
    active_ex = state.get("active_exercise")
    exercises = course_data.get("exercises", [])
    if active_ex and (not current_ex_id or active_ex.get("id") == current_ex_id):
        exercise = active_ex
    else:
        exercise = next(
            (e for e in exercises if e["id"] == current_ex_id), None
        ) or _recommend_next_exercise(course_data, progress)

    if not exercise:
        return (
            "⚠️ לא נמצאו תרגילים לקורס זה.",
            format_progress_board(course_data, progress),
            "",
            state,
        )

    state["active_exercise"] = exercise
    concept_id = exercise["concept_id"]
    concepts_by_id = {c["concept_id"]: c for c in course_data.get("concepts", [])}
    topic_title = concepts_by_id.get(concept_id, {}).get("title", concept_id)
    already_completed = exercise["id"] in progress.completed_exercises

    submission = StudentSubmission(
        student_name=clean_name,
        topic=topic_title,
        exercise_id=exercise["id"],
        exercise_prompt=exercise["prompt"],
        code_or_answer=code,
    )

    result = diagnose_submission(
        submission=submission,
        course_id=course_id,
        concept_id=concept_id,
        progress=progress,
    )

    updated_progress = update_student_progress(
        student_name=clean_name,
        course_id=course_id,
        concept_id=concept_id,
        exercise_id=exercise["id"],
        is_correct=result.is_correct,
        identified_gap=result.identified_gap,
        weak_concept_id=result.weak_concept_id,
        error_type=result.error_type,
    )

    adaptive_note = ""
    error_label_line = ""

    if not result.is_correct:
        # בדיקה דטרמיניסטית של כישלונות רצופים באותו מושג + שילוב עם סיווג ה-LLM.
        consecutive_failures = count_consecutive_failures(updated_progress, concept_id)
        effective_error = classify_effective_error(
            result.error_type, consecutive_failures, FAILURE_THRESHOLD
        )
        needed = required_reinforcement_count(effective_error)

        # אם זוהה מושג חלש פתוח לתרגול, החיזוק יתמקד בו; אחרת במושג התרגיל הנוכחי.
        target_concept_id = concept_id
        if result.weak_concept_id and result.weak_concept_id in concepts_by_id:
            if _is_concept_unlocked(
                concepts_by_id[result.weak_concept_id], updated_progress
            ):
                target_concept_id = result.weak_concept_id

        # נשארים לתקן את השאלה הנוכחית, אך רושמים שנדרש חיזוק ממוקד לאחר התיקון.
        state["had_mistake_on_current"] = True
        state["pending_exercise"] = None
        state["remaining_reinforcements"] = max(
            state["remaining_reinforcements"], needed
        )
        state["reinforcement_context"] = {
            "concept_id": target_concept_id,
            "identified_gap": result.identified_gap,
            "effective_error": effective_error,
            "consecutive_failures": consecutive_failures,
            "total_required": state["remaining_reinforcements"],
        }

        if effective_error == "conceptual_gap":
            upgrade_hint = (
                f" (שודרג אוטומטית לאחר {consecutive_failures} כישלונות רצופים בנושא)"
                if result.error_type != "conceptual_gap"
                and consecutive_failures >= FAILURE_THRESHOLD
                else ""
            )
            error_label_line = f"סוג טעות: פער עקרוני{upgrade_hint}\n"
        else:
            error_label_line = "סוג טעות: טעות רגעית / נקודתית\n"

        adaptive_note = (
            "\n\n💡 נסי לתקן את הפתרון כאן וללחוץ שוב על 'אבחן פתרון'. "
            "אחרי שתתקני, תוכן עבורך שאלת חיזוק ממוקדת על הטעות הזו "
            "(ואם את תקועה — לחיצה על 'המשך לתרגיל המומלץ הבא' תייצר שאלת פירוק פשוטה יותר)."
        )
    else:
        # מקרה א': הסטודנט תיקן את השאלה אחרי שטעה בה קודם — כעת מייצרים שאלת חיזוק לבדיקת הבנה עצמאית.
        if (
            state["had_mistake_on_current"]
            and state["reinforcement_context"]
            and state["remaining_reinforcements"] > 0
        ):
            state["had_mistake_on_current"] = False
            if not state["pending_exercise"]:
                state["pending_exercise"] = _create_adaptive_for_state(
                    course_id, course_data, state, mode="reinforcement"
                )
            remaining = state["remaining_reinforcements"]
            adaptive_note = (
                f"\n\n🎯 כל הכבוד על התיקון! בגלל הקושי שזוהה, הוכנה עבורך שאלת חיזוק חדשה "
                f"מתוך חומרי הקורס לבדיקת הבנה עצמאית (נותרו {remaining} שאלות חיזוק). "
                f"לחצי על 'המשך לתרגיל המומלץ הבא'."
            )
        # מקרה ב': הסטודנט פתר שאלת חיזוק אדפטיבית נקי כבר בניסיון הראשון.
        elif (
            exercise.get("is_adaptive")
            and not state["had_mistake_on_current"]
            and not already_completed
            and state["remaining_reinforcements"] > 0
        ):
            state["remaining_reinforcements"] -= 1
            if (
                state["remaining_reinforcements"] > 0
                and state["reinforcement_context"]
            ):
                state["pending_exercise"] = _create_adaptive_for_state(
                    course_id, course_data, state, mode="reinforcement"
                )
                remaining = state["remaining_reinforcements"]
                adaptive_note = (
                    f"\n\n🎯 מעולה! פתרת את שאלת החיזוק בצורה נקייה. "
                    f"הוכנה שאלת חיזוק נוספת (נותרה {remaining}) לוודא הטמעה מלאה — "
                    f"לחצי על 'המשך לתרגיל המומלץ הבא'."
                )
            else:
                state["reinforcement_context"] = None
                state["pending_exercise"] = None
                adaptive_note = (
                    "\n\n✅ כל הכבוד! הוכחת שליטה עצמאית בנקודה שחיזקנו. "
                    "לחצי על 'המשך לתרגיל המומלץ הבא' כדי לחזור למסלול הקורס."
                )

    feedback_text = (
        f"סטטוס: {result.status}\n"
        f"{error_label_line}"
        f"פער שזוהה: {result.identified_gap}\n\n"
        f"משוב:\n{result.feedback}\n\n"
        f"המלצה לצעד הבא:\n{result.recommended_step}"
        f"{adaptive_note}"
    )

    board_md = format_progress_board(course_data, updated_progress)
    last_weak = result.weak_concept_id or ""
    return feedback_text, board_md, last_weak, state


# פותח קורס חדש מתוך סילבוס. אם הועלו גם מצגות, שומר אותן במאגר החיפוש.
def handle_create_course(student_name: str, new_course_name: str, syllabus_file, initial_materials):
    if not new_course_name or not new_course_name.strip():
        return "⚠️ חובה להזין שם קורס.", gr.update()
    if not syllabus_file:
        return "⚠️ חובה להעלות קובץ סילבוס כדי לבנות את סדר הנושאים של הקורס.", gr.update()

    clean_student = student_name.strip() or "סטודנט אורח"
    course_data = create_course_from_syllabus(
        course_name=new_course_name.strip(),
        syllabus_file_path=Path(syllabus_file),
        created_by=clean_student,
    )
    course_id = course_data["course_id"]

    chunks_count = _save_and_index_materials(course_id, initial_materials) if initial_materials else 0

    topics_preview = "\n".join(
        f"{i}. **{c['title']}** (רמה {c['difficulty_level']})"
        for i, c in enumerate(course_data["concepts"], start=1)
    )
    status_msg = (
        f"✅ הקורס **{course_data['course_title']}** נוצר בהצלחה ונשמר בקטלוג המשותף!\n"
        f"נוצרו **{len(course_data['concepts'])}** נושאים מסודרים מהסילבוס ו-**{chunks_count}** מקטעי הרצאה.\n\n"
        f"**מבנה הקורס שנבנה:**\n{topics_preview}\n\n"
        f"עכשיו אפשר לעבור ללשונית **'תרגול בקורס'** ולהתחיל ללמוד!"
    )
    return status_msg, gr.update(choices=_get_course_choices(), value=course_id)


# מעתיק מצגות או PDF לקורס שנבחר, ומכניס אותם למאגר החיפוש.
def handle_add_materials(course_id: str | None, files):
    if not course_id:
        return "⚠️ יש לבחור קורס לפני העלאת חומרי עזר."
    if not files:
        return "⚠️ לא נבחרו קבצים."

    total_chunks = _save_and_index_materials(course_id, files)
    return f"✅ החומרים נוספו לקורס! סה״כ **{total_chunks}** מקטעים זמינים במאגר הקורס."


# בטעינת העמוד, מרענן את תפריט הקורסים ובוחר את הראשון ברשימה.
def refresh_on_page_load():
    choices = _get_course_choices()
    selected = choices[0][1] if choices else None
    return gr.update(choices=choices, value=selected)


initial_choices = _get_course_choices()
default_course_id = initial_choices[0][1] if initial_choices else None

with gr.Blocks(title="AI Tutor - Adaptive Learning") as demo:
    gr.Markdown("# מערכת הדרכה אקדמית חכמה ואדפטיבית")
    gr.Markdown("בחרי קורס קיים מתוך הקטלוג המשותף או הקימי קורס חדש מתוך סילבוס. ההתקדמות שלך נשמרת אישית לכל קורס.")

    current_exercise_id = gr.State(value="")
    last_weak_concept = gr.State(value="")
    adaptive_state = gr.State(value=None)

    with gr.Row():
        name_input = gr.Textbox(label="שם הסטודנט/ית", placeholder="למשל: שירה", value="שירה")

    with gr.Tabs():
        with gr.Tab("🎓 תרגול בקורס"):
            with gr.Row():
                course_dropdown = gr.Dropdown(
                    label="בחרי קורס מהקטלוג המשותף",
                    choices=initial_choices,
                    value=default_course_id,
                    interactive=True,
                )
                load_btn = gr.Button("טען קורס והתחל תרגול", variant="primary")

            with gr.Row():
                with gr.Column(scale=2):
                    exercise_display = gr.Markdown(value="### לחצי על 'טען קורס והתחל תרגול' כדי להתחיל")

                    code_input = gr.Textbox(
                        label="הקוד / הפתרון שלך",
                        lines=8,
                        elem_id="code_box",
                    )

                    with gr.Row():
                        submit_btn = gr.Button("אבחן פתרון", variant="primary")
                        next_ex_btn = gr.Button("המשך לתרגיל המומלץ הבא ⬅️", variant="secondary")

                    output_box = gr.Textbox(label="תוצאת האבחון של המערכת", lines=8)

                with gr.Column(scale=1):
                    progress_board = gr.Markdown(value="### מפת שליטה תוצג כאן לאחר טעינת הקורס")
                    gr.Markdown("### 📚 הוספת מצגות / סיכומים לקורס הנבחר")
                    extra_files = gr.File(
                        label="העלאת מצגת (.pptx), PDF או תמונה",
                        file_count="multiple",
                        file_types=[".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".webp"],
                    )
                    add_mat_btn = gr.Button("הוסף לקורס זה", variant="secondary")
                    add_mat_status = gr.Markdown()

        with gr.Tab("➕ פתיחת קורס חדש (מסילבוס)"):
            gr.Markdown("### הקמת קורס חדש בקטלוג המשותף")
            gr.Markdown("העלי את סילבוס הקורס (חובה) כדי שהמערכת תבנה אוטומטית את סדר הנושאים מהקל לכבד ואת תרגילי הפתיחה.")

            new_course_name = gr.Textbox(
                label="שם הקורס החדש",
                placeholder="למשל: מבני נתונים / הסתברות / מערכות הפעלה",
            )
            syllabus_upload = gr.File(
                label="1. קובץ סילבוס הקורס (חובה — PDF, PPTX או תמונה)",
                file_count="single",
                file_types=[".pdf", ".pptx", ".png", ".jpg", ".jpeg", ".webp", ".txt"],
            )
            initial_mats_upload = gr.File(
                label="2. מצגות או סיכומים ראשונים (אופציונלי — אפשר להוסיף גם בהמשך הסמסטר)",
                file_count="multiple",
                file_types=[".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".webp"],
            )
            create_course_btn = gr.Button("בנה קורס ושמור בקטלוג", variant="primary")
            create_course_status = gr.Markdown()

    load_btn.click(
        fn=load_student_session,
        inputs=[name_input, course_dropdown],
        outputs=[
            progress_board,
            exercise_display,
            current_exercise_id,
            code_input,
            output_box,
            last_weak_concept,
            adaptive_state,
        ],
    )

    submit_btn.click(
        fn=handle_diagnosis,
        inputs=[
            name_input,
            course_dropdown,
            current_exercise_id,
            code_input,
            adaptive_state,
        ],
        outputs=[output_box, progress_board, last_weak_concept, adaptive_state],
    )

    next_ex_btn.click(
        fn=load_next_exercise,
        inputs=[name_input, course_dropdown, last_weak_concept, adaptive_state],
        outputs=[
            progress_board,
            exercise_display,
            current_exercise_id,
            code_input,
            output_box,
            last_weak_concept,
            adaptive_state,
        ],
    )

    add_mat_btn.click(
        fn=handle_add_materials,
        inputs=[course_dropdown, extra_files],
        outputs=[add_mat_status],
    )

    create_course_btn.click(
        fn=handle_create_course,
        inputs=[name_input, new_course_name, syllabus_upload, initial_mats_upload],
        outputs=[create_course_status, course_dropdown],
    )

    demo.load(
        fn=refresh_on_page_load,
        outputs=[course_dropdown],
    )

if __name__ == "__main__":
    demo.launch(css=custom_css)