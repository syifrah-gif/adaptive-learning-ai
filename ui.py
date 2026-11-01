import gradio as gr
from models import StudentSubmission
from diagnosis import diagnose_submission

def handle_diagnosis(name, topic, code):
    submission = StudentSubmission(
        student_name=name,
        topic=topic,
        code_or_answer=code
    )
    result = diagnose_submission(submission)
    return (
        f"סטטוס: {result.status}\n"
        f"פער שזוהה: {result.identified_gap}\n\n"
        f"משוב:\n{result.feedback}\n\n"
        f"המלצה לצעד הבא:\n{result.recommended_step}"
    )

with gr.Blocks(title="AI Tutor - Recursion & Search Trees") as demo:
    gr.Markdown("# מערכת הדרכה חכמה: רקורסיה ועצי חיפוש")
    gr.Markdown("הזינו את הפתרון שלכם לקבלת אבחון והכוונה מותאמת אישית.")
    
    with gr.Row():
        name_input = gr.Textbox(label="שם הסטודנט", placeholder="למשל: שירה")
        topic_input = gr.Dropdown(
            label="נושא התרגול",
            choices=["תנאי עצירה ברקורסיה", "עץ קריאות רקורסיבי", "חיפוש בעץ בינארי"],
            value="תנאי עצירה ברקורסיה"
        )
    
    code_input = gr.Textbox(
        label="הקוד / הפתרון שלך",
        lines=6,
        placeholder="def factorial(n):\n    return n * factorial(n - 1)"
    )
    
    submit_btn = gr.Button("אבחן פתרון", variant="primary")
    output_box = gr.Textbox(label="תוצאת האבחון של המערכת", lines=6)
    
    submit_btn.click(
        fn=handle_diagnosis,
        inputs=[name_input, topic_input, code_input],
        outputs=output_box
    )

if __name__ == "__main__":
    demo.launch()
