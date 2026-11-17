import gradio as gr
from models import StudentSubmission, StudentProgress
from diagnosis import diagnose_submission
from knowledge_graph import (
    KNOWLEDGE_GRAPH,
    MASTERY_THRESHOLD,
    get_exercise_by_id,
    is_concept_unlocked,
    recommend_next_exercise,
)
from progress_store import get_student_progress, update_student_progress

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


def format_progress_board(progress: StudentProgress) -> str:
    lines = [f"### מפת שליטה בגרף הידע — {progress.student_name}\n"]
    for cid, node in KNOWLEDGE_GRAPH.items():
        score = progress.mastery.get(cid, 0.0)
        pct = int(score * 100)
        unlocked = is_concept_unlocked(cid, progress)
        if score >= MASTERY_THRESHOLD:
            badge = "✅ נשלט"
        elif unlocked:
            badge = "🔄 פתוח לתרגול"
        else:
            badge = "🔒 נדרש ידע קודם"
        lines.append(f"- **{node.title}**: {pct}% ({badge})")

    lines.append(f"\n**תרגילים שהושלמו בהצלחה:** {len(progress.completed_exercises)}")
    return "\n".join(lines)


def format_exercise_card(exercise) -> str:
    difficulty_map = {1: "בסיסי ⭐", 2: "בינוני ⭐⭐", 3: "אתגר ⭐⭐⭐"}
    concept_title = KNOWLEDGE_GRAPH[exercise.concept_id].title
    return (
        f"### תרגיל מומלץ עבורך: {exercise.title}\n"
        f"**נושא בגרף:** {concept_title} | **רמת קושי:** {difficulty_map.get(exercise.difficulty, '')}\n\n"
        f"{exercise.prompt}"
    )


def load_student_session(name: str, last_weak_id: str = ""):
    progress = get_student_progress(name)
    ex = recommend_next_exercise(progress, weak_concept_id=last_weak_id or None)
    return (
        format_progress_board(progress),
        format_exercise_card(ex),
        ex.id,
        ex.starter_code,
        "",
    )


def handle_diagnosis(name: str, current_ex_id: str, code: str):
    clean_name = name.strip() or "סטודנט אורח"
    progress = get_student_progress(clean_name)

    exercise = get_exercise_by_id(current_ex_id) or recommend_next_exercise(progress)
    concept_id = exercise.concept_id
    topic_title = KNOWLEDGE_GRAPH[concept_id].title

    submission = StudentSubmission(
        student_name=clean_name,
        topic=topic_title,
        exercise_id=exercise.id,
        exercise_prompt=exercise.prompt,
        code_or_answer=code,
    )

    result = diagnose_submission(submission, progress=progress)

    updated_progress = update_student_progress(
        student_name=clean_name,
        concept_id=concept_id,
        exercise_id=exercise.id,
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

    board_md = format_progress_board(updated_progress)
    last_weak = result.weak_concept_id or ""
    return feedback_text, board_md, last_weak


with gr.Blocks(title="AI Tutor - Adaptive Learning") as demo:
    gr.Markdown("# מערכת הדרכה חכמה ואדפטיבית: רקורסיה ועצי חיפוש")
    gr.Markdown("המערכת מאבחנת את הפתרון שלך ומתאימה את התרגיל הבא לפי גרף הידע ורמת השליטה האישית.")

    current_exercise_id = gr.State(value="ex_base_1")
    last_weak_concept = gr.State(value="")

    with gr.Row():
        with gr.Column(scale=2):
            with gr.Row():
                name_input = gr.Textbox(label="שם הסטודנט", placeholder="למשל: שירה", value="שירה")
                load_btn = gr.Button("טען פרופיל / התחל תרגול", variant="secondary")

            exercise_display = gr.Markdown(
                value=format_exercise_card(get_exercise_by_id("ex_base_1"))
            )

            code_input = gr.Textbox(
                label="הקוד / הפתרון שלך",
                lines=8,
                value=get_exercise_by_id("ex_base_1").starter_code,
                elem_id="code_box",
            )

            with gr.Row():
                submit_btn = gr.Button("אבחן פתרון", variant="primary")
                next_ex_btn = gr.Button("המשך לתרגיל המומלץ הבא ⬅️", variant="secondary")

            output_box = gr.Textbox(label="תוצאת האבחון של המערכת", lines=8)

        with gr.Column(scale=1):
            progress_board = gr.Markdown(
                value=format_progress_board(get_student_progress("שירה"))
            )

    load_btn.click(
        fn=load_student_session,
        inputs=[name_input],
        outputs=[progress_board, exercise_display, current_exercise_id, code_input, output_box],
    )

    submit_btn.click(
        fn=handle_diagnosis,
        inputs=[name_input, current_exercise_id, code_input],
        outputs=[output_box, progress_board, last_weak_concept],
    )

    next_ex_btn.click(
        fn=load_student_session,
        inputs=[name_input, last_weak_concept],
        outputs=[progress_board, exercise_display, current_exercise_id, code_input, output_box],
    )

if __name__ == "__main__":
    demo.launch(css=custom_css)