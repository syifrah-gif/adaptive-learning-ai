import shutil
from pathlib import Path
import gradio as gr
from models import StudentSubmission, StudentProgress
from diagnosis import diagnose_submission
from course_manager import (
    load_courses_catalog,
    get_course_data,
    get_course_materials_dir,
    create_course_from_syllabus,
)
from progress_store import get_student_progress, update_student_progress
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
# בונה את רשימת הקורסים שמופיעה בתפריט הבחירה.
def _get_course_choices() -> list[tuple[str, str]]:
    catalog = load_courses_catalog()
    return [(f"{c['course_title']} ({c['concepts_count']} נושאים)", c["course_id"]) for c in catalog]


# בודק אם מותר לתרגל נושא: כל הנושאים הקודמים כבר עברו את סף השליטה.
# בודק אם מותר לתרגל נושא: כל הנושאים הקודמים כבר עברו את סף השליטה.
def _is_concept_unlocked(concept: dict, progress: StudentProgress) -> bool:
    for prereq_id in concept.get("prerequisites", []):
        if progress.mastery.get(prereq_id, 0.0) < MASTERY_THRESHOLD:
            return False
    return True


# בוחר את התרגיל הבא לפי הפער האחרון, סדר הנושאים, ומה שהסטודנט כבר סיים.
# בוחר את התרגיל הבא לפי הפער האחרון, סדר הנושאים, ומה שהסטודנט כבר סיים.
def _recommend_next_exercise(
    course_data: dict, progress: StudentProgress, weak_concept_id: str | None = None
) -> dict:
    concepts = course_data.get("concepts", [])
    exercises = course_data.get("exercises", [])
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


# בונה את טקסט מפת השליטה: אחוז לכל נושא, וסימון אם הוא פתוח, נעול, או נשלט.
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


# בונה את כרטיס התרגיל שמוצג לסטודנט: כותרת, נושא, קושי, ונוסח השאלה.
# בונה את כרטיס התרגיל שמוצג לסטודנט: כותרת, נושא, קושי, ונוסח השאלה.
def format_exercise_card(course_data: dict | None, exercise: dict | None) -> str:
    if not course_data or not exercise:
        return "### ממתין לבחירת קורס..."
    difficulty_map = {1: "בסיסי ⭐", 2: "בינוני ⭐⭐", 3: "אתגר ⭐⭐⭐"}
    concepts_map = {c["concept_id"]: c["title"] for c in course_data.get("concepts", [])}
    concept_title = concepts_map.get(exercise["concept_id"], exercise["concept_id"])
    return (
        f"### תרגיל מומלץ עבורך: {exercise['title']}\n"
        f"**נושא בסילבוס:** {concept_title} | **רמת קושי:** {difficulty_map.get(exercise.get('difficulty', 1), '')}\n\n"
        f"{exercise['prompt']}"
    )


# טוען קורס וסטודנט, ובוחר את התרגיל שיוצג על המסך.
# טוען קורס וסטודנט, ובוחר את התרגיל שיוצג על המסך.
def load_student_session(name: str, course_id: str | None, last_weak_id: str = ""):
    if not course_id:
        return "⚠️ אנא בחרי קורס מהרשימה או פתחי קורס חדש בלשונית השנייה.", "### לא נבחר קורס", "", "", ""

    course_data = get_course_data(course_id)
    if not course_data:
        return "⚠️ הקורס לא נמצא.", "### שגיאה בטעינת הקורס", "", "", ""

    progress = get_student_progress(name, course_id)
    ex = _recommend_next_exercise(course_data, progress, weak_concept_id=last_weak_id or None)
    return (
        format_progress_board(course_data, progress),
        format_exercise_card(course_data, ex),
        ex["id"],
        ex.get("starter_code", ""),
        "",
    )


# שולח את התשובה לאבחון, מעדכן את הציון, ומחזיר משוב ומפת שליטה מעודכנת.
# שולח את התשובה לאבחון, מעדכן את הציון, ומחזיר משוב ומפת שליטה מעודכנת.
def handle_diagnosis(name: str, course_id: str | None, current_ex_id: str, code: str):
    if not course_id:
        return "אנא בחרי קורס קודם.", "", ""

    clean_name = name.strip() or "סטודנט אורח"
    course_data = get_course_data(course_id)
    progress = get_student_progress(clean_name, course_id)

    exercises = course_data.get("exercises", [])
    exercise = next((e for e in exercises if e["id"] == current_ex_id), None) or _recommend_next_exercise(course_data, progress)
    concept_id = exercise["concept_id"]
    concepts_map = {c["concept_id"]: c["title"] for c in course_data.get("concepts", [])}
    topic_title = concepts_map.get(concept_id, concept_id)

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
    )

    feedback_text = (
        f"סטטוס: {result.status}\n"
        f"פער שזוהה: {result.identified_gap}\n\n"
        f"משוב:\n{result.feedback}\n\n"
        f"המלצה לצעד הבא:\n{result.recommended_step}"
    )

    board_md = format_progress_board(course_data, updated_progress)
    last_weak = result.weak_concept_id or ""
    return feedback_text, board_md, last_weak


# פותח קורס חדש מתוך סילבוס. אם הועלו גם מצגות, שומר אותן במאגר החיפוש.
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

    chunks_count = 0
    if initial_materials:
        mat_dir = get_course_materials_dir(course_id)
        for f in initial_materials:
            src = Path(f)
            shutil.copy2(src, mat_dir / src.name)
        chunks_count = build_course_knowledge_base(course_id)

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
# מעתיק מצגות או PDF לקורס שנבחר, ומכניס אותם למאגר החיפוש.
def handle_add_materials(course_id: str | None, files):
    if not course_id:
        return "⚠️ יש לבחור קורס לפני העלאת חומרי עזר."
    if not files:
        return "⚠️ לא נבחרו קבצים."

    mat_dir = get_course_materials_dir(course_id)
    for f in files:
        src = Path(f)
        shutil.copy2(src, mat_dir / src.name)

    total_chunks = build_course_knowledge_base(course_id)
    return f"✅ החומרים נוספו לקורס! סה״כ **{total_chunks}** מקטעים זמינים במאגר הקורס."


# בטעינת העמוד, מרענן את תפריט הקורסים ובוחר את הראשון ברשימה.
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
        outputs=[progress_board, exercise_display, current_exercise_id, code_input, output_box],
    )

    submit_btn.click(
        fn=handle_diagnosis,
        inputs=[name_input, course_dropdown, current_exercise_id, code_input],
        outputs=[output_box, progress_board, last_weak_concept],
    )

    next_ex_btn.click(
        fn=load_student_session,
        inputs=[name_input, course_dropdown, last_weak_concept],
        outputs=[progress_board, exercise_display, current_exercise_id, code_input, output_box],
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