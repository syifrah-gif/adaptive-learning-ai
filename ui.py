import copy
import html
import re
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
    save_adaptive_state,
    update_student_progress,
)
from question_bank import has_material_questions, rebuild_questions_from_material
from rag_store import build_course_knowledge_base

MASTERY_THRESHOLD = 0.7
STUCK_BTN_LABEL = "🧩 תקועה? עבור לשאלת פירוק פשוטה יותר ⬅️"

# ערכת נושא מודרנית עם פונט עברי נקי (Heebo) ופונט קוד קריא.
app_theme = gr.themes.Soft(
    primary_hue="indigo",
    secondary_hue="blue",
    neutral_hue="slate",
    font=[gr.themes.GoogleFont("Heebo"), "Segoe UI", "Arial", "sans-serif"],
    font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "Consolas", "monospace"],
)

custom_css = """
/* כיווניות RTL עקבית לכל הממשק (ללא plaintext ששובר נקודות וסוגריים) */
html, body, .gradio-container {
    direction: rtl !important;
}
.gradio-container {
    max-width: 1260px !important;
    margin: 0 auto !important;
    padding-bottom: 36px !important;
}
.gradio-container .markdown-body,
.gradio-container p,
.gradio-container h1,
.gradio-container h2,
.gradio-container h3,
.gradio-container li,
.gradio-container label,
.gradio-container span.svelte-1gfkn6j {
    direction: rtl !important;
    text-align: right !important;
    unicode-bidi: normal !important;
}
/* בידוד ביטויים באנגלית וקוד כדי שלא יהפכו את כיוון המשפט העברי או הפיסוק */
bdi[dir="ltr"], code[dir="ltr"], .ltr-inline {
    direction: ltr !important;
    unicode-bidi: isolate !important;
}
code {
    direction: ltr !important;
    unicode-bidi: isolate !important;
    display: inline-block;
    background: #eef2ff;
    color: #312e81;
    padding: 1px 6px;
    border-radius: 5px;
    font-size: 0.92em;
}
.ltr-block {
    direction: ltr !important;
    text-align: left !important;
    unicode-bidi: isolate !important;
    font-family: "JetBrains Mono", Consolas, monospace;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 8px 12px;
    margin: 6px 0;
}
/* כותרת ראשית מעוצבת במסך הכניסה */
.hero-banner {
    background: linear-gradient(135deg, #312e81 0%, #4338ca 55%, #2563eb 100%);
    color: #ffffff;
    border-radius: 18px;
    padding: 26px 30px;
    margin-bottom: 20px;
    box-shadow: 0 10px 28px rgba(49, 46, 129, 0.18);
    direction: rtl;
    text-align: right;
}
.hero-title {
    margin: 0 0 8px 0 !important;
    font-size: 1.75rem !important;
    font-weight: 800 !important;
    color: #ffffff !important;
}
.hero-subtitle {
    margin: 0 0 14px 0 !important;
    font-size: 0.98rem !important;
    color: #e0e7ff !important;
    line-height: 1.6;
}
.hero-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
}
.hero-pill {
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.25);
    color: #ffffff;
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 0.82rem;
    font-weight: 600;
}
/* מסך כניסה ממורכז */
.login-card {
    max-width: 620px !important;
    margin: 0 auto !important;
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 18px !important;
    padding: 26px 28px !important;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.07) !important;
}
.login-heading {
    direction: rtl;
    text-align: right;
    margin-bottom: 8px;
}
.login-heading h2 {
    margin: 0 0 4px 0 !important;
    font-size: 1.35rem !important;
    font-weight: 800 !important;
    color: #0f172a !important;
}
.login-heading p {
    margin: 0 !important;
    color: #64748b !important;
    font-size: 0.92rem !important;
}
/* סרגל עליון בתוך סביבת התרגול */
.workspace-topbar {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 16px !important;
    padding: 12px 18px !important;
    margin-bottom: 12px !important;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05) !important;
    align-items: center !important;
}
.topbar-user {
    direction: rtl;
    text-align: right;
    display: flex;
    flex-direction: column;
    gap: 2px;
}
.topbar-brand {
    font-size: 0.78rem;
    font-weight: 700;
    color: #4f46e5;
}
.topbar-greeting {
    font-size: 1.08rem;
    font-weight: 800;
    color: #0f172a;
}
/* חלון פופ-אפ (Modal) */
.modal-backdrop {
    position: fixed !important;
    inset: 0 !important;
    z-index: 1000 !important;
    background: rgba(15, 23, 42, 0.56) !important;
    backdrop-filter: blur(4px) !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    padding: 20px !important;
    overflow-y: auto !important;
}
.modal-card {
    background: #ffffff !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 18px !important;
    max-width: 660px !important;
    width: 100% !important;
    max-height: 90vh !important;
    overflow-y: auto !important;
    padding: 24px 26px !important;
    box-shadow: 0 24px 64px rgba(15, 23, 42, 0.30) !important;
    margin: auto !important;
}
.modal-title {
    direction: rtl;
    text-align: right;
    margin: 0 !important;
    font-size: 1.25rem !important;
    font-weight: 800 !important;
    color: #0f172a !important;
}
.modal-subtitle {
    direction: rtl;
    text-align: right;
    margin: 4px 0 12px 0 !important;
    font-size: 0.9rem !important;
    color: #64748b !important;
}
/* פס מצב אדפטיבי מעל התרגיל */
.mode-banner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    padding: 10px 16px;
    border-radius: 12px;
    font-size: 0.9rem;
    font-weight: 600;
    margin-bottom: 6px;
    direction: rtl;
    text-align: right;
}
.mode-idle { background: #f8fafc; border: 1px solid #e2e8f0; color: #475569; }
.mode-regular { background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; }
.mode-reinforcement { background: #f5f3ff; border: 1px solid #c4b5fd; color: #5b21b6; }
.mode-scaffold { background: #f0fdfa; border: 1px solid #99f6e4; color: #115e59; }
.mode-ready { background: #ecfdf5; border: 1px solid #6ee7b7; color: #065f46; }
/* כרטיס תרגיל */
.exercise-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-right: 5px solid #4f46e5;
    border-radius: 14px;
    padding: 20px 22px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
    direction: rtl;
    text-align: right;
}
.exercise-card.adaptive { border-right-color: #7c3aed; background: #fcfbff; }
.exercise-card.scaffold { border-right-color: #0d9488; background: #f8fffe; }
.ex-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 10px;
}
.ex-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 600;
}
.badge-topic { background: #eef2ff; color: #3730a3; }
.badge-diff { background: #fef3c7; color: #92400e; }
.badge-adaptive { background: #ede9fe; color: #5b21b6; }
.badge-scaffold { background: #ccfbf1; color: #115e59; }
.ex-title {
    margin: 0 0 10px 0 !important;
    font-size: 1.25rem !important;
    font-weight: 700 !important;
    color: #0f172a !important;
}
.ex-focus-box {
    background: #f5f3ff;
    border: 1px solid #ddd6fe;
    color: #4c1d95;
    border-radius: 10px;
    padding: 9px 12px;
    margin-bottom: 12px;
    font-size: 0.9rem;
}
.ex-prompt {
    color: #1e293b;
    font-size: 1rem;
    line-height: 1.75;
    direction: rtl;
    text-align: right;
}
/* כרטיס משוב ואבחון */
.feedback-card {
    border-radius: 14px;
    padding: 18px 20px;
    border: 1px solid #e2e8f0;
    line-height: 1.65;
    direction: rtl;
    text-align: right;
}
.feedback-idle {
    background: #f8fafc;
    border: 1px dashed #cbd5e1;
    color: #64748b;
    text-align: center !important;
    padding: 20px;
}
.feedback-success { background: #ecfdf5; border-color: #6ee7b7; border-right: 5px solid #10b981; }
.feedback-slip { background: #fffbeb; border-color: #fcd34d; border-right: 5px solid #f59e0b; }
.feedback-gap { background: #fef2f2; border-color: #fca5a5; border-right: 5px solid #ef4444; }
.feedback-warn { background: #fefce8; border-color: #fde047; border-right: 5px solid #eab308; }
.fb-header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
}
.fb-status {
    font-size: 1.06rem;
    font-weight: 800;
    color: #0f172a;
}
.fb-pill {
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 700;
}
.fb-pill-success { background: #d1fae5; color: #065f46; }
.fb-pill-slip { background: #fef3c7; color: #92400e; }
.fb-pill-gap { background: #fee2e2; color: #991b1b; }
.fb-section {
    background: rgba(255, 255, 255, 0.76);
    border-radius: 10px;
    padding: 10px 14px;
    margin-bottom: 10px;
    color: #1e293b;
}
.fb-section-label {
    font-weight: 700;
    font-size: 0.86rem;
    color: #475569;
    margin-bottom: 3px;
}
.fb-cta {
    background: #ffffff;
    border: 1px solid #c7d2fe;
    border-radius: 10px;
    padding: 10px 14px;
    margin-top: 8px;
    color: #312e81;
    font-weight: 600;
}
/* מפת שליטה עם פסי התקדמות */
.mastery-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 18px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
    direction: rtl;
    text-align: right;
}
.mastery-header {
    border-bottom: 1px solid #f1f5f9;
    padding-bottom: 12px;
    margin-bottom: 14px;
}
.mastery-title {
    margin: 0 0 4px 0 !important;
    font-size: 1.1rem !important;
    font-weight: 800 !important;
    color: #0f172a !important;
}
.mastery-meta {
    font-size: 0.86rem;
    color: #64748b;
    margin-bottom: 8px;
}
.overall-bar-track {
    width: 100%;
    height: 10px;
    background: #e2e8f0;
    border-radius: 999px;
    overflow: hidden;
}
.overall-bar-fill {
    height: 100%;
    background: linear-gradient(90deg, #4f46e5, #06b6d4);
    border-radius: 999px;
    transition: width 0.35s ease;
}
.concept-row {
    margin-bottom: 12px;
}
.concept-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 4px;
    font-size: 0.9rem;
}
.concept-name { font-weight: 600; color: #1e293b; }
.concept-pct { font-size: 0.8rem; font-weight: 700; white-space: nowrap; }
.bar-track {
    width: 100%;
    height: 7px;
    background: #f1f5f9;
    border-radius: 999px;
    overflow: hidden;
}
.bar-fill-mastered { height: 100%; background: #10b981; border-radius: 999px; }
.bar-fill-open { height: 100%; background: #4f46e5; border-radius: 999px; }
.bar-fill-locked { height: 100%; background: #cbd5e1; border-radius: 999px; }
/* היסטוריית הגשות */
.history-item {
    display: flex;
    flex-direction: column;
    gap: 3px;
    padding: 8px 10px;
    border-radius: 9px;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    margin-bottom: 8px;
    font-size: 0.84rem;
    direction: rtl;
    text-align: right;
}
.history-top {
    display: flex;
    justify-content: space-between;
    font-weight: 700;
    color: #1e293b;
}
.history-gap { color: #475569; }
/* תיבת קוד (LTR) מול תיבת טקסט בעברית (RTL) */
.code-mode textarea {
    direction: ltr !important;
    text-align: left !important;
    unicode-bidi: isolate !important;
    font-family: "JetBrains Mono", Consolas, monospace !important;
    font-size: 0.95rem !important;
    background: #f8fafc !important;
}
.text-mode textarea, .rtl-input input, .rtl-input textarea {
    direction: rtl !important;
    text-align: right !important;
    unicode-bidi: normal !important;
    font-family: "Heebo", "Segoe UI", Arial, sans-serif !important;
    font-size: 0.98rem !important;
}
"""

HERO_HTML = """
<div class="hero-banner" dir="rtl">
    <h1 class="hero-title">🎓 מערכת למידה אקדמית אדפטיבית — <bdi dir="ltr">AI Tutor</bdi></h1>
    <p class="hero-subtitle">
        מורה פרטי חכם המתאים את התרגול לקצב ולהבנה שלך: אבחון מדויק של פתרונות,
        זיהוי פערים בזמן אמת ויצירת שאלות חיזוק ממוקדות מתוך חומרי ההרצאה של הקורס.
    </p>
    <div class="hero-pills">
        <span class="hero-pill">⚡ אבחון מיידי מבוסס <bdi dir="ltr">AI</bdi></span>
        <span class="hero-pill">🎯 חיזוק אדפטיבי על טעויות</span>
        <span class="hero-pill">📚 מבוסס חומרי קורס (<bdi dir="ltr">RAG</bdi>)</span>
        <span class="hero-pill">📊 מפת שליטה אישית</span>
    </div>
</div>
"""

IDLE_FEEDBACK_HTML = """
<div class="feedback-card feedback-idle" dir="rtl">
    כאן יוצג המשוב המפורט, סיווג הטעות וההמלצה לצעד הבא לאחר לחיצה על <strong>"🔍 אבחן פתרון"</strong>.
</div>
"""

IDLE_BANNER_HTML = """
<div class="mode-banner mode-idle" dir="rtl">
    <span>👋 בחרי קורס כדי להתחיל לתרגל.</span>
</div>
"""

_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
# מזהה מקטעים באנגלית/טכניים (כמו PDF, ui.py, sum_matrix(m)) לבידוד כיווניות בתוך משפט עברי.
_LTR_RUN_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9_./+\-*=<>()\[\]#]*(?:\s+[A-Za-z][A-Za-z0-9_./+\-*=<>()\[\]#]*)*"
)


# עוטף קטע אנגלית/קוד ב-<bdi dir="ltr"> ומשאיר פיסוק סופי וסוגריים לא מאוזנים מחוץ לבידוד.
def _wrap_ltr_match(match: re.Match) -> str:
    token = match.group(0)
    suffix = ""
    while token:
        if token[-1] in ".,:;!?-":
            suffix = token[-1] + suffix
            token = token[:-1]
        elif token[-1] == ")" and token.count(")") > token.count("("):
            suffix = ")" + suffix
            token = token[:-1]
        elif token[-1] == "]" and token.count("]") > token.count("["):
            suffix = "]" + suffix
            token = token[:-1]
        else:
            break
    if not token:
        return suffix
    return f'<bdi dir="ltr">{html.escape(token)}</bdi>{suffix}'


# מבודד מילים וביטויים באנגלית ב-<bdi dir="ltr"> כדי שנקודות, פסיקים וסוגריים בעברית יישארו בצד הנכון.
def _isolate_ltr_inline(text: str) -> str:
    # ההמרה ל-HTML נעשית על כל קטע בנפרד: המרה מראש גורמת ל-quot שבתוך &quot; להיחשב כמילה באנגלית.
    # מפצל קוד בתוך backticks כדי שיקבל תגית <code dir="ltr"> בלי לעבור פעמיים.
    parts = re.split(r"(`[^`]+`)", text or "")
    result = []
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) >= 2:
            result.append(f'<code dir="ltr">{html.escape(part[1:-1])}</code>')
        else:
            pos = 0
            for match in _LTR_RUN_RE.finditer(part):
                result.append(html.escape(part[pos : match.start()]))
                result.append(_wrap_ltr_match(match))
                pos = match.end()
            result.append(html.escape(part[pos:]))
    return "".join(result)


# ממיר טקסט רב-שורתי ל-HTML בטוח עם כיווניות נכונה לשורות בעברית (RTL) ולשורות קוד/אנגלית (LTR).
def _format_safe_text(text: str) -> str:
    if not text:
        return ""
    blocks = []
    lines = text.splitlines()
    for line in lines:
        stripped = line.strip()
        if not stripped:
            blocks.append('<div style="height:8px;"></div>')
        elif not _HEBREW_RE.search(stripped) and _LATIN_RE.search(stripped):
            blocks.append(f'<div class="ltr-block" dir="ltr">{html.escape(line)}</div>')
        else:
            blocks.append(f'<div dir="rtl">{_isolate_ltr_inline(line)}</div>')
    return "".join(blocks)


# בונה את רשימת הקורסים שמופיעה בתפריט הבחירה.
def _get_course_choices() -> list[tuple[str, str]]:
    catalog = load_courses_catalog()
    return [
        (f"{c['course_title']} ({c['concepts_count']} נושאים)", c["course_id"])
        for c in catalog
    ]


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
            if (
                _is_concept_unlocked(concept, progress)
                and progress.mastery.get(cid, 0.0) < MASTERY_THRESHOLD
            ):
                target_concept_id = cid
                break

    if not target_concept_id and concepts:
        target_concept_id = concepts[-1]["concept_id"]

    candidates = [e for e in exercises if e["concept_id"] == target_concept_id] or exercises
    uncompleted = [e for e in candidates if e["id"] not in progress.completed_exercises]
    pool = uncompleted or candidates
    pool.sort(key=lambda e: e.get("difficulty", 1))
    return pool[0]


# שומר קבצי חומר, מעדכן את מאגר החיפוש, ובונה מהם שאלות לנושאים שהחומר עוסק בהם.
def _save_and_index_materials(
    course_id: str, files, reindex_all: bool = False
) -> tuple[int, list[str], list[str]]:
    mat_dir = get_course_materials_dir(course_id)
    for f in files:
        src = Path(f)
        shutil.copy2(src, mat_dir / src.name)
    total_chunks, updated_concepts = build_course_knowledge_base(
        course_id, {Path(f).name for f in files}, reindex_all
    )
    built, failed = rebuild_questions_from_material(course_id, updated_concepts)
    return total_chunks, built, failed


# בונה הודעה לנושא שלא הועלה לו חומר לימוד. מחזיר טקסט ריק אם השאלות נבנו מחומר.
def _missing_material_message(course_data: dict, concept_id: str) -> str:
    if has_material_questions(course_data, concept_id):
        return ""
    title = next(
        (c["title"] for c in course_data["concepts"] if c["concept_id"] == concept_id),
        concept_id,
    )
    return (
        f"לא הועלו חומרי לימוד לנושא: {title}. השאלות מבוססות על הסילבוס ועל ידע כללי. "
        "אפשר להמשיך כרגיל, או להעלות מצגת דרך 'הוסף חומרים' ולקבל שאלות מתוך החומר."
    )


# יוצר מבנה מצב ריק למעקב אחרי תרגילים אדפטיביים ושאלות חיזוק במהלך הסשן.
def _empty_adaptive_state() -> dict:
    return {
        "active_exercise": None,         # מילון התרגיל המוצג כרגע (רגיל או אדפטיבי)
        "pending_exercise": None,        # שאלת חיזוק שנוצרה וממתינה ללחיצה על "המשך"
        "remaining_reinforcements": 0,   # כמה שאלות חיזוק נקיות עוד נדרשות לפני חזרה למאגר
        "reinforcement_context": None,   # פרטי הטעות שדורשת חיזוק (מושג, פער, סוג טעות, כישלונות)
        "had_mistake_on_current": False, # האם הייתה לפחות טעות אחת בשאלה הנוכחית
        "generated_prompts": [],         # נוסחי שאלות שכבר נוצרו בסשן למניעת כפילויות
    }


# משכפל בבטחה את מצב הסשן האדפטיבי כדי למנוע שיתוף אובייקטים בין בקשות.
def _clone_adaptive_state(adaptive_state: dict | None) -> dict:
    if not isinstance(adaptive_state, dict):
        return _empty_adaptive_state()
    state = _empty_adaptive_state()
    state.update(copy.deepcopy(adaptive_state))
    return state


# שומר את מצב החיזוק בקובץ ההתקדמות כל עוד נותרו שאלות חיזוק, ומנקה אותו כשהחיזוק הסתיים.
def _persist_adaptive_state(name: str, course_id: str, state: dict) -> None:
    has_open_reinforcement = (
        state["remaining_reinforcements"] > 0 and state["reinforcement_context"]
    )
    save_adaptive_state(name, course_id, state if has_open_reinforcement else None)


# משחזר מצב חיזוק שנשמר בכניסה קודמת. אם הנושא כבר לא קיים בקורס, מתחיל ממצב ריק.
def _restore_adaptive_state(course_data: dict, progress: StudentProgress) -> dict:
    state = _clone_adaptive_state(progress.adaptive_state)
    ctx = state["reinforcement_context"]
    concept_ids = {c["concept_id"] for c in course_data.get("concepts", [])}
    if not ctx or ctx.get("concept_id") not in concept_ids:
        return _empty_adaptive_state()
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

    step_label = _build_step_label(ctx, state["remaining_reinforcements"], mode)

    adaptive_ex = generate_adaptive_exercise(
        course_id=course_id,
        concept_id=target_concept_id,
        identified_gap=ctx["identified_gap"],
        effective_error_type=ctx["effective_error"],
        consecutive_failures=ctx["consecutive_failures"],
        existing_prompts=existing_prompts,
        mode=mode,
        step_label=step_label,
    )
    state["generated_prompts"].append(adaptive_ex["prompt"])
    return adaptive_ex


# מחזיר עדכון לתיבת הפתרון (ריקה תמיד) המותאם לסוג הקורס: קוד LTR או טקסט עברי RTL.
def _build_answer_box_update(course_data: dict | None):
    is_prog = bool(course_data and course_data.get("is_programming_course"))
    if is_prog:
        return gr.update(
            value="",
            label="הקוד / הפתרון שלך",
            placeholder="כתבי כאן את הקוד או הפתרון שלך...",
            rtl=False,
            text_align="left",
            elem_classes=["code-mode"],
        )
    return gr.update(
        value="",
        label="התשובה שלך",
        placeholder="כתבי כאן את ההסבר או הפתרון שלך בעברית...",
        rtl=True,
        text_align="right",
        elem_classes=["text-mode"],
    )


# בונה את כותרת המשתמש המחובר בסרגל העליון של סביבת הלמידה.
def format_user_greeting(student_name: str) -> str:
    clean = _isolate_ltr_inline(student_name.strip() or "אורח/ת")
    return (
        '<div class="topbar-user" dir="rtl">'
        '<span class="topbar-brand">🎓 מערכת למידה אדפטיבית — <bdi dir="ltr">AI Tutor</bdi></span>'
        f'<span class="topbar-greeting">שלום, {clean} 👋</span>'
        "</div>"
    )


# בונה הודעת התראה או הצלחה מעוצבת (למסך הכניסה ולחלונות הפופ-אפ).
def format_notice_box(message: str, variant: str = "warn") -> str:
    if not message:
        return ""
    cls = "feedback-success" if variant == "success" else "feedback-warn"
    icon = "✅" if variant == "success" else "⚠️"
    return (
        f'<div class="feedback-card {cls}" dir="rtl" style="padding:12px 16px;margin-top:6px;">'
        f"<strong>{icon}</strong> {_isolate_ltr_inline(message)}"
        "</div>"
    )


# בונה פס סטטוס עליון המציג האם הסטודנט במסלול הרגיל, במצב חיזוק אדפטיבי או בפירוק.
def format_status_banner(
    course_data: dict | None, exercise: dict | None, state: dict
) -> str:
    if not course_data or not exercise:
        return IDLE_BANNER_HTML

    course_title = _isolate_ltr_inline(course_data["course_title"])
    course_type = (
        "💻 קורס תכנותי"
        if course_data.get("is_programming_course")
        else "📖 קורס תיאורטי"
    )

    if state.get("pending_exercise"):
        remaining = state.get("remaining_reinforcements", 1)
        return (
            '<div class="mode-banner mode-ready" dir="rtl">'
            f"<span>✨ הוכנה עבורך שאלת חיזוק מותאמת אישית (נותרו {remaining}) — לחצי על הכפתור כדי לעבור אליה.</span>"
            f"<span>{course_title}</span>"
            "</div>"
        )

    if exercise.get("is_adaptive"):
        if exercise.get("adaptive_mode") == "scaffold":
            return (
                '<div class="mode-banner mode-scaffold" dir="rtl">'
                "<span>🧩 מצב פירוק מדורג — בונים את היסודות צעד אחר צעד</span>"
                f"<span>{course_title}</span>"
                "</div>"
            )
        step_text = _isolate_ltr_inline(
            exercise.get("step_label") or "שאלת חיזוק ממוקדת"
        )
        return (
            '<div class="mode-banner mode-reinforcement" dir="rtl">'
            f"<span>🎯 מצב חיזוק אדפטיבי — {step_text}</span>"
            f"<span>{course_title}</span>"
            "</div>"
        )

    return (
        '<div class="mode-banner mode-regular" dir="rtl">'
        f"<span>📘 מסלול הקורס הרגיל — {course_title}</span>"
        f"<span>{course_type}</span>"
        "</div>"
    )


# בונה את כרטיס מפת השליטה עם פסי התקדמות צבעוניים וסיכום שליטה כולל בקורס.
def format_progress_board(
    course_data: dict | None, progress: StudentProgress | None
) -> str:
    if not course_data or not progress:
        return (
            '<div class="mastery-card" dir="rtl">'
            '<div class="mastery-title">📊 מפת שליטה</div>'
            '<div class="mastery-meta">בחרי קורס כדי לצפות במפת השליטה האישית שלך.</div>'
            "</div>"
        )

    concepts = course_data.get("concepts", [])
    scores = [progress.mastery.get(c["concept_id"], 0.0) for c in concepts]
    overall_pct = int((sum(scores) / len(scores)) * 100) if scores else 0
    mastered_count = sum(1 for s in scores if s >= MASTERY_THRESHOLD)

    rows_html = []
    for concept in concepts:
        cid = concept["concept_id"]
        score = progress.mastery.get(cid, 0.0)
        pct = int(score * 100)
        unlocked = _is_concept_unlocked(concept, progress)
        if score >= MASTERY_THRESHOLD:
            badge = "✅ נשלט"
            fill_cls = "bar-fill-mastered"
            pct_color = "#059669"
        elif unlocked:
            badge = "🔄 פתוח"
            fill_cls = "bar-fill-open"
            pct_color = "#4338ca"
        else:
            badge = "🔒 נעול"
            fill_cls = "bar-fill-locked"
            pct_color = "#94a3b8"

        rows_html.append(
            '<div class="concept-row" dir="rtl">'
            '<div class="concept-top">'
            f'<span class="concept-name">{_isolate_ltr_inline(concept["title"])}</span>'
            f'<span class="concept-pct" style="color:{pct_color};"><bdi dir="ltr">{pct}%</bdi> · {badge}</span>'
            "</div>"
            '<div class="bar-track">'
            f'<div class="{fill_cls}" style="width:{pct}%;"></div>'
            "</div>"
            "</div>"
        )

    return (
        '<div class="mastery-card" dir="rtl">'
        '<div class="mastery-header">'
        f'<div class="mastery-title">📊 מפת שליטה — {_isolate_ltr_inline(course_data["course_title"])}</div>'
        f'<div class="mastery-meta">סטודנט/ית: <strong>{_isolate_ltr_inline(progress.student_name)}</strong> · '
        f'שליטה כוללת: <strong><bdi dir="ltr">{overall_pct}%</bdi></strong> (<bdi dir="ltr">{mastered_count}/{len(concepts)}</bdi> נושאים)</div>'
        '<div class="overall-bar-track">'
        f'<div class="overall-bar-fill" style="width:{overall_pct}%;"></div>'
        "</div>"
        "</div>"
        + "".join(rows_html)
        + '<div class="mastery-meta" style="margin-top:12px;margin-bottom:0;">'
        f"✅ תרגילים שהושלמו בהצלחה: <strong>{len(progress.completed_exercises)}</strong></div>"
        "</div>"
    )


# בונה תצוגת HTML נקייה של 5 ההגשות האחרונות של הסטודנט בקורס.
def format_history_panel(
    course_data: dict | None, progress: StudentProgress | None
) -> str:
    if not course_data or not progress or not progress.history:
        return '<div class="mastery-meta" dir="rtl">אין עדיין היסטוריית הגשות בקורס זה.</div>'

    concepts_map = {
        c["concept_id"]: c["title"] for c in course_data.get("concepts", [])
    }
    error_labels = {
        "none": "תקין",
        "slip": "טעות רגעית",
        "conceptual_gap": "פער עקרוני",
    }

    items = []
    for rec in reversed(progress.history[-5:]):
        icon = "✅" if rec.is_correct else "❌"
        topic = _isolate_ltr_inline(concepts_map.get(rec.concept_id, rec.concept_id))
        err_lbl = error_labels.get(rec.error_type, rec.error_type)
        gap_txt = _isolate_ltr_inline(rec.identified_gap)
        ts = html.escape(rec.timestamp)
        items.append(
            '<div class="history-item" dir="rtl">'
            '<div class="history-top">'
            f"<span>{icon} {topic} ({err_lbl})</span>"
            f'<span style="color:#94a3b8;font-weight:500;"><bdi dir="ltr">{ts}</bdi></span>'
            "</div>"
            f'<div class="history-gap">{gap_txt}</div>'
            "</div>"
        )
    return "".join(items)


# בונה את כרטיס התרגיל המעוצב שמוצג לסטודנט (רגיל, חיזוק אדפטיבי או פירוק).
def format_exercise_card(
    course_data: dict | None, exercise: dict | None
) -> str:
    if not course_data or not exercise:
        return (
            '<div class="exercise-card" dir="rtl">'
            '<div class="ex-title">ממתין לבחירת קורס...</div>'
            '<div class="ex-prompt">בחרי קורס כדי להתחיל לתרגל.</div>'
            "</div>"
        )

    difficulty_map = {1: "בסיסי ⭐", 2: "בינוני ⭐⭐", 3: "אתגר ⭐⭐⭐"}
    concepts_map = {
        c["concept_id"]: c["title"] for c in course_data.get("concepts", [])
    }
    concept_title = _isolate_ltr_inline(
        concepts_map.get(exercise["concept_id"], exercise["concept_id"])
    )
    diff_label = difficulty_map.get(exercise.get("difficulty", 1), "בסיסי ⭐")
    title = _isolate_ltr_inline(exercise["title"])
    prompt_html = _format_safe_text(exercise["prompt"])

    card_cls = "exercise-card"
    adaptive_badge = ""
    focus_html = ""

    if exercise.get("is_adaptive"):
        if exercise.get("adaptive_mode") == "scaffold":
            card_cls += " scaffold"
            badge_text = "🧩 שאלת פירוק מותאמת אישית"
            badge_cls = "badge-scaffold"
        else:
            card_cls += " adaptive"
            step_suffix = (
                f" · {exercise['step_label']}" if exercise.get("step_label") else ""
            )
            badge_text = f"🎯 שאלת חיזוק מותאמת אישית{step_suffix}"
            badge_cls = "badge-adaptive"
        adaptive_badge = (
            f'<span class="ex-badge {badge_cls}">{_isolate_ltr_inline(badge_text)}</span>'
        )
        if exercise.get("focus_reason"):
            focus_html = (
                '<div class="ex-focus-box" dir="rtl">'
                f"<strong>🎯 מיקוד החיזוק:</strong> {_isolate_ltr_inline(exercise['focus_reason'])}"
                "</div>"
            )

    notice = _missing_material_message(course_data, exercise["concept_id"])
    return (
        f'<div style="margin-bottom:12px;">{format_notice_box(notice)}</div>'
        f'<div class="{card_cls}" dir="rtl">'
        '<div class="ex-badges">'
        f"{adaptive_badge}"
        f'<span class="ex-badge badge-topic">📚 {concept_title}</span>'
        f'<span class="ex-badge badge-diff">{diff_label}</span>'
        "</div>"
        f'<h3 class="ex-title">{title}</h3>'
        f"{focus_html}"
        f'<div class="ex-prompt">{prompt_html}</div>'
        "</div>"
    )


# בונה כרטיס משוב צבעוני ומעוצב לפי תוצאת האבחון וסוג הטעות.
def format_feedback_card(
    status: str,
    identified_gap: str,
    feedback: str,
    recommended_step: str,
    variant: str = "success",
    error_badge: str = "",
    cta_note: str = "",
) -> str:
    card_map = {
        "success": ("feedback-success", "fb-pill-success", "✅"),
        "slip": ("feedback-slip", "fb-pill-slip", "⚠️"),
        "gap": ("feedback-gap", "fb-pill-gap", "🎯"),
        "warn": ("feedback-warn", "fb-pill-slip", "⚠️"),
    }
    card_cls, pill_cls, icon = card_map.get(variant, card_map["success"])
    pill_html = (
        f'<span class="fb-pill {pill_cls}">{_isolate_ltr_inline(error_badge)}</span>'
        if error_badge
        else ""
    )
    cta_html = (
        f'<div class="fb-cta" dir="rtl">{_isolate_ltr_inline(cta_note)}</div>'
        if cta_note
        else ""
    )

    if variant == "warn":
        return (
            f'<div class="feedback-card {card_cls}" dir="rtl">'
            f'<div class="fb-status">{icon} {_isolate_ltr_inline(status)}</div>'
            "</div>"
        )

    return (
        f'<div class="feedback-card {card_cls}" dir="rtl">'
        '<div class="fb-header">'
        f'<span class="fb-status">{icon} {_isolate_ltr_inline(status)}</span>'
        f"{pill_html}"
        "</div>"
        '<div class="fb-section">'
        '<div class="fb-section-label">פער שזוהה</div>'
        f"<div>{_format_safe_text(identified_gap)}</div>"
        "</div>"
        '<div class="fb-section">'
        '<div class="fb-section-label">משוב המורה</div>'
        f"<div>{_format_safe_text(feedback)}</div>"
        "</div>"
        '<div class="fb-section">'
        '<div class="fb-section-label">המלצה לצעד הבא</div>'
        f"<div>{_format_safe_text(recommended_step)}</div>"
        "</div>"
        f"{cta_html}"
        "</div>"
    )


# טוען קורס וסטודנט (בכניסה לקורס משחזר חיזוק שלא הושלם) ובוחר את התרגיל שיוצג על המסך.
def load_student_session(
    name: str,
    course_id: str | None,
    last_weak_id: str = "",
    adaptive_state: dict | None = None,
    resume_saved: bool = True,
):
    state = (
        _empty_adaptive_state()
        if resume_saved
        else _clone_adaptive_state(adaptive_state)
    )
    default_next_btn = gr.update(
        value="המשך לתרגיל המומלץ הבא ⬅️", variant="secondary"
    )

    if not course_id:
        return (
            format_progress_board(None, None),
            format_exercise_card(None, None),
            "",
            _build_answer_box_update(None),
            IDLE_FEEDBACK_HTML,
            "",
            state,
            IDLE_BANNER_HTML,
            format_history_panel(None, None),
            default_next_btn,
        )

    course_data = get_course_data(course_id)
    if not course_data:
        return (
            format_progress_board(None, None),
            format_exercise_card(None, None),
            "",
            _build_answer_box_update(None),
            format_feedback_card("הקורס לא נמצא.", "", "", "", variant="warn"),
            "",
            state,
            IDLE_BANNER_HTML,
            format_history_panel(None, None),
            default_next_btn,
        )

    progress = get_student_progress(name, course_id)
    if resume_saved:
        state = _restore_adaptive_state(course_data, progress)

    # בכניסה מחדש חוזרים לאותה שאלה אם היא טרם נפתרה, או אם נרשמה בה טעות שטרם תוקנה.
    active_ex = state["active_exercise"]
    resume_active = bool(
        resume_saved
        and active_ex
        and not state["pending_exercise"]
        and (
            state["had_mistake_on_current"]
            or active_ex["id"] not in progress.completed_exercises
        )
    )

    # 1. אם כבר הוכנה שאלת חיזוק בעקבות תיקון טעות — מציגים אותה לפני חזרה למאגר הקורס.
    if resume_active:
        ex = active_ex
    elif state["pending_exercise"]:
        ex = state["pending_exercise"]
        state["pending_exercise"] = None
    # 2. אם הסטודנט נתקע בשאלה הנוכחית אחרי טעות ולחץ "המשך" — יוצרים שאלת פירוק פשוטה יותר.
    elif state["had_mistake_on_current"] and state["reinforcement_context"]:
        ex = _create_adaptive_for_state(course_id, course_data, state, mode="scaffold")
    # 3. אם עדיין נותרו שאלות חיזוק נדרשות — מייצרים את שאלת החיזוק הבאה.
    elif state["remaining_reinforcements"] > 0 and state["reinforcement_context"]:
        ex = _create_adaptive_for_state(
            course_id, course_data, state, mode="reinforcement"
        )
    # 4. אחרת — מסלול ההתקדמות הרגיל מתוך מאגר השאלות של הקורס.
    else:
        ex = _recommend_next_exercise(
            course_data, progress, weak_concept_id=last_weak_id or None
        )

    if not ex:
        return (
            format_progress_board(course_data, progress),
            format_exercise_card(None, None),
            "",
            _build_answer_box_update(course_data),
            IDLE_FEEDBACK_HTML,
            "",
            state,
            IDLE_BANNER_HTML,
            format_history_panel(course_data, progress),
            default_next_btn,
        )

    # ההודעה קופצת רק בהגעה לנושא (או בכניסה לקורס), ולא בכל מעבר בין שאלות באותו נושא.
    if resume_saved or not active_ex or active_ex["concept_id"] != ex["concept_id"]:
        notice = _missing_material_message(course_data, ex["concept_id"])
        if notice:
            gr.Warning(notice, title="אין חומרי לימוד לנושא הזה", duration=10)

    state["active_exercise"] = ex
    if not resume_active:
        state["had_mistake_on_current"] = False
    elif state["had_mistake_on_current"]:
        default_next_btn = gr.update(value=STUCK_BTN_LABEL, variant="secondary")
    _persist_adaptive_state(name, course_id, state)

    return (
        format_progress_board(course_data, progress),
        format_exercise_card(course_data, ex),
        ex["id"],
        _build_answer_box_update(course_data),
        IDLE_FEEDBACK_HTML,
        "",
        state,
        format_status_banner(course_data, ex, state),
        format_history_panel(course_data, progress),
        default_next_btn,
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
        resume_saved=False,
    )


# מבצע כניסה למערכת ממסך הפתיחה: מאמת שם וקורס, מסתיר את מסך הכניסה וטוען את סביבת התרגול.
def handle_login(student_name: str, course_id: str | None):
    clean_name = (student_name or "").strip()
    if not clean_name:
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            "",
            format_notice_box("אנא הזיני שם סטודנט/ית כדי להיכנס למערכת.", "warn"),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )
    if not course_id:
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            "",
            format_notice_box(
                "אנא בחרי קורס מהרשימה או פתחי קורס חדש כדי להתחיל.", "warn"
            ),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    session = load_student_session(clean_name, course_id)
    choices = _get_course_choices()
    return (
        gr.update(visible=False),
        gr.update(visible=True),
        clean_name,
        "",
        format_user_greeting(clean_name),
        gr.update(choices=choices, value=course_id),
        *session,
    )


# מבצע התנתקות מסודרת: מאפס את המצב האישי, סוגר פופ-אפים ומחזיר למסך הכניסה למשתמש הבא.
def handle_logout():
    choices = _get_course_choices()
    default_id = choices[0][1] if choices else None
    return (
        gr.update(visible=True),
        gr.update(visible=False),
        gr.update(visible=False),
        gr.update(visible=False),
        "",
        "",
        "",
        gr.update(choices=choices, value=default_id),
        format_progress_board(None, None),
        format_exercise_card(None, None),
        "",
        _build_answer_box_update(None),
        IDLE_FEEDBACK_HTML,
        "",
        _empty_adaptive_state(),
        IDLE_BANNER_HTML,
        format_history_panel(None, None),
        gr.update(value="המשך לתרגיל המומלץ הבא ⬅️", variant="secondary"),
    )


# פותח את פופ-אפ יצירת הקורס החדש עם טופס נקי.
def open_create_course_modal():
    return gr.update(visible=True), "", None, None, ""


# סוגר את פופ-אפ יצירת הקורס החדש.
def close_create_course_modal():
    return gr.update(visible=False)


# פותח את פופ-אפ הוספת החומרים ומציג את שם הקורס הפעיל.
def open_materials_modal(course_id: str | None):
    course_data = get_course_data(course_id) if course_id else None
    if course_data:
        info = (
            f'<p class="modal-subtitle" dir="rtl">הוספת מצגות, קובצי <bdi dir="ltr">PDF</bdi>, '
            f"טקסט או תמונות לקורס <strong>{_isolate_ltr_inline(course_data['course_title'])}</strong>.</p>"
        )
    else:
        info = '<p class="modal-subtitle" dir="rtl">יש לבחור קורס פעיל לפני העלאת חומרי עזר.</p>'
    return gr.update(visible=True), info, None, ""


# סוגר את פופ-אפ הוספת החומרים.
def close_materials_modal():
    return gr.update(visible=False)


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
        return (
            format_feedback_card("אנא בחרי קורס קודם.", "", "", "", variant="warn"),
            gr.update(),
            "",
            state,
            gr.update(),
            gr.update(),
            gr.update(),
        )
    if not code or not code.strip():
        return (
            format_feedback_card(
                "אנא הזיני פתרון לפני לחיצה על 'אבחן פתרון'.",
                "",
                "",
                "",
                variant="warn",
            ),
            gr.update(),
            gr.update(),
            state,
            gr.update(),
            gr.update(),
            gr.update(),
        )

    clean_name = name.strip() or "סטודנט אורח"
    course_data = get_course_data(course_id)
    if not course_data:
        return (
            format_feedback_card("הקורס לא נמצא.", "", "", "", variant="warn"),
            gr.update(),
            "",
            state,
            gr.update(),
            gr.update(),
            gr.update(),
        )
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
            format_feedback_card(
                "לא נמצאו תרגילים לקורס זה.", "", "", "", variant="warn"
            ),
            format_progress_board(course_data, progress),
            "",
            state,
            IDLE_BANNER_HTML,
            format_history_panel(course_data, progress),
            gr.update(),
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

    cta_note = ""
    error_badge = ""
    card_variant = "success"
    next_btn_update = gr.update(value="המשך לתרגיל המומלץ הבא ⬅️", variant="primary")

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
            card_variant = "gap"
            upgrade_hint = (
                f" · שודרג אוטומטית ({consecutive_failures} כישלונות רצופים)"
                if result.error_type != "conceptual_gap"
                and consecutive_failures >= FAILURE_THRESHOLD
                else ""
            )
            error_badge = f"פער עקרוני{upgrade_hint}"
        else:
            card_variant = "slip"
            error_badge = "טעות רגעית / נקודתית"

        cta_note = (
            "💡 נסי לתקן את הפתרון כאן וללחוץ שוב על 'אבחן פתרון'. "
            "אחרי שתתקני, תוכן עבורך שאלת חיזוק ממוקדת על הטעות הזו."
        )
        next_btn_update = gr.update(
            value=STUCK_BTN_LABEL, variant="secondary"
        )
    else:
        error_badge = "פתרון תקין"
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
            cta_note = (
                f"🎯 כל הכבוד על התיקון! בגלל הקושי שזוהה, הוכנה עבורך שאלת חיזוק חדשה "
                f"מתוך חומרי הקורס לבדיקת הבנה עצמאית (נותרו {remaining} שאלות חיזוק)."
            )
            next_btn_update = gr.update(
                value="🎯 עבור לשאלת החיזוק המותאמת ⬅️", variant="primary"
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
                cta_note = (
                    f"🎯 מעולה! פתרת את שאלת החיזוק בצורה נקייה. "
                    f"הוכנה שאלת חיזוק נוספת (נותרה {remaining}) לוודא הטמעה מלאה."
                )
                next_btn_update = gr.update(
                    value="🎯 עבור לשאלת החיזוק הבאה ⬅️", variant="primary"
                )
            else:
                state["reinforcement_context"] = None
                state["pending_exercise"] = None
                cta_note = (
                    "✅ כל הכבוד! הוכחת שליטה עצמאית בנקודה שחיזקנו. "
                    "לחצי על הכפתור כדי לחזור למסלול הקורס."
                )

    _persist_adaptive_state(clean_name, course_id, state)

    feedback_html = format_feedback_card(
        status=result.status,
        identified_gap=result.identified_gap,
        feedback=result.feedback,
        recommended_step=result.recommended_step,
        variant=card_variant,
        error_badge=error_badge,
        cta_note=cta_note,
    )

    board_html = format_progress_board(course_data, updated_progress)
    banner_html = format_status_banner(course_data, exercise, state)
    history_html = format_history_panel(course_data, updated_progress)
    last_weak = result.weak_concept_id or ""
    return (
        feedback_html,
        board_html,
        last_weak,
        state,
        banner_html,
        history_html,
        next_btn_update,
    )


# פותח קורס חדש מתוך פופ-אפ הסילבוס, מעדכן את תפריטי הקורסים וטוען אותו מיד אם המשתמש מחובר.
def handle_create_course(
    logged_in_name: str,
    login_name_draft: str,
    new_course_name: str,
    syllabus_file,
    initial_materials,
):
    noop_session = (gr.update(),) * 10
    if not new_course_name or not new_course_name.strip():
        return (
            gr.update(visible=True),
            format_notice_box("חובה להזין שם קורס.", "warn"),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            *noop_session,
        )
    if not syllabus_file:
        return (
            gr.update(visible=True),
            format_notice_box(
                "חובה להעלות קובץ סילבוס כדי לבנות את סדר הנושאים של הקורס.", "warn"
            ),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            *noop_session,
        )

    creator = (logged_in_name or login_name_draft or "").strip() or "סטודנט אורח"
    course_data = create_course_from_syllabus(
        course_name=new_course_name.strip(),
        syllabus_file_path=Path(syllabus_file),
        created_by=creator,
    )
    course_id = course_data["course_id"]

    # הנושאים נבנו מחדש, ולכן גם חומרים קיימים של קורס באותו שם משויכים מחדש.
    chunks_count, _, _ = _save_and_index_materials(
        course_id, initial_materials or [], reindex_all=True
    )

    choices = _get_course_choices()
    course_title = course_data["course_title"]
    concepts_count = len(course_data["concepts"])

    # אם המשתמש כבר מחובר לסביבת התרגול — סוגרים את הפופ-אפ ועוברים ישירות לקורס החדש.
    if (logged_in_name or "").strip():
        session = load_student_session(logged_in_name, course_id)
        return (
            gr.update(visible=False),
            "",
            "",
            None,
            None,
            gr.update(choices=choices, value=course_id),
            gr.update(choices=choices, value=course_id),
            "",
            *session,
        )

    # אם המשתמש במסך הכניסה — סוגרים את הפופ-אפ, בוחרים את הקורס החדש ומציגים הודעת הצלחה.
    login_msg = format_notice_box(
        f"הקורס '{course_title}' נוצר בהצלחה ({concepts_count} נושאים, {chunks_count} מקטעי הרצאה). "
        "הזיני את שמך ולחצי על 'כניסה לתרגול'.",
        "success",
    )
    return (
        gr.update(visible=False),
        "",
        "",
        None,
        None,
        gr.update(choices=choices, value=course_id),
        gr.update(choices=choices, value=course_id),
        login_msg,
        *noop_session,
    )


# מעתיק מצגות, PDF, טקסט או תמונות לקורס הפעיל ומאנדקס אותם במאגר החיפוש מתוך הפופ-אפ.
def handle_add_materials(course_id: str | None, files):
    if not course_id:
        return format_notice_box("יש לבחור קורס לפני העלאת חומרי עזר.", "warn"), gr.update()
    if not files:
        return format_notice_box("לא נבחרו קבצים להעלאה.", "warn"), gr.update()

    total_chunks, built, failed = _save_and_index_materials(course_id, files)
    if built:
        message = format_notice_box(
            f"החומרים נוספו! נבנו שאלות חדשות מתוך החומר לנושאים: {', '.join(built)}. "
            f"השאלות החדשות יופיעו מהתרגיל הבא. סה״כ {total_chunks} מקטעים במאגר הקורס.",
            "success",
        )
    elif failed:
        message = ""
    else:
        message = format_notice_box(
            "הקבצים נשמרו, אבל לא נמצא בהם טקסט ששייך לנושאי הקורס, ולכן לא נבנו שאלות חדשות.",
            "warn",
        )
    if failed:
        message += format_notice_box(
            f"החומר נשמר, אבל בניית השאלות נכשלה לנושאים: {', '.join(failed)}. "
            "השאלות הקודמות נשארו. אפשר להעלות את הקובץ שוב כדי לנסות מחדש.",
            "warn",
        )
    return message, None


# בטעינת העמוד, מרענן את רשימת הקורסים במסך הכניסה ובוחר את הקורס הראשון.
def refresh_on_page_load():
    choices = _get_course_choices()
    selected = choices[0][1] if choices else None
    return gr.update(choices=choices, value=selected), gr.update(
        choices=choices, value=selected
    )


initial_choices = _get_course_choices()
default_course_id = initial_choices[0][1] if initial_choices else None

with gr.Blocks(title="מערכת למידה אדפטיבית — AI Tutor") as demo:
    # מצבי סשן פנימיים (למשתמש הנוכחי בלבד).
    logged_in_student = gr.State(value="")
    current_exercise_id = gr.State(value="")
    last_weak_concept = gr.State(value="")
    adaptive_state = gr.State(value=None)

    # --- מסך 1: מסך כניסה ובחירת קורס ---
    with gr.Column(visible=True) as login_view:
        gr.HTML(HERO_HTML)
        with gr.Column(elem_classes=["login-card"]):
            gr.HTML(
                '<div class="login-heading" dir="rtl">'
                "<h2>כניסה למערכת התרגול</h2>"
                "<p>הזיני את שמך ובחרי קורס כדי להתחיל, או פתחי קורס חדש מסילבוס.</p>"
                "</div>"
            )
            login_name_input = gr.Textbox(
                label="👤 שם הסטודנט/ית",
                placeholder="למשל: שירה",
                value="",
                rtl=True,
                text_align="right",
                elem_classes=["rtl-input"],
            )
            login_course_dropdown = gr.Dropdown(
                label="📚 בחירת קורס מהקטלוג המשותף",
                choices=initial_choices,
                value=default_course_id,
                interactive=True,
            )
            login_notice_html = gr.HTML(value="")
            with gr.Row():
                enter_btn = gr.Button("🚀 כניסה לתרגול", variant="primary", scale=2)
                open_create_from_login_btn = gr.Button(
                    "➕ קורס חדש", variant="secondary", scale=1
                )

    # --- מסך 2: סביבת הלמידה והתרגול ---
    with gr.Column(visible=False) as workspace_view:
        with gr.Row(elem_classes=["workspace-topbar"]):
            user_greeting_html = gr.HTML(value=format_user_greeting(""), scale=3)
            workspace_course_dropdown = gr.Dropdown(
                label="📚 קורס פעיל (ניתן להחליף בכל רגע)",
                choices=initial_choices,
                value=default_course_id,
                interactive=True,
                scale=4,
            )
            open_materials_btn = gr.Button(
                "📚 הוסף חומרים", variant="secondary", size="sm", scale=1
            )
            open_create_from_ws_btn = gr.Button(
                "➕ קורס חדש", variant="secondary", size="sm", scale=1
            )
            logout_btn = gr.Button(
                "🚪 התנתק", variant="stop", size="sm", scale=1
            )

        with gr.Row():
            with gr.Column(scale=7):
                status_banner = gr.HTML(value=IDLE_BANNER_HTML)
                exercise_display = gr.HTML(value=format_exercise_card(None, None))

                code_input = gr.Textbox(
                    label="הפתרון שלך",
                    placeholder="כתבי כאן את הפתרון שלך...",
                    lines=8,
                    elem_id="code_box",
                    rtl=True,
                    text_align="right",
                    elem_classes=["text-mode"],
                )

                with gr.Row():
                    submit_btn = gr.Button(
                        "🔍 אבחן פתרון", variant="primary", scale=2
                    )
                    next_ex_btn = gr.Button(
                        "המשך לתרגיל המומלץ הבא ⬅️",
                        variant="secondary",
                        scale=2,
                    )

                output_box = gr.HTML(value=IDLE_FEEDBACK_HTML)

            with gr.Column(scale=4):
                progress_board = gr.HTML(value=format_progress_board(None, None))

                with gr.Accordion("🕒 היסטוריית הגשות אחרונה", open=False):
                    history_panel = gr.HTML(value=format_history_panel(None, None))

    # --- פופ-אפ 1: פתיחת קורס חדש מסילבוס ---
    with gr.Column(visible=False, elem_classes=["modal-backdrop"]) as create_course_modal:
        with gr.Column(elem_classes=["modal-card"]):
            with gr.Row():
                gr.HTML(
                    '<div dir="rtl">'
                    '<h3 class="modal-title">✨ פתיחת קורס חדש מסילבוס</h3>'
                    '<p class="modal-subtitle">העלי סילבוס (חובה) וחומרי הרצאה ראשונים (אופציונלי) לבניית גרף הידע של הקורס.</p>'
                    "</div>",
                    scale=5,
                )
                close_create_top_btn = gr.Button(
                    "✖ סגור", variant="secondary", size="sm", scale=1
                )

            new_course_name = gr.Textbox(
                label="1. שם הקורס החדש",
                placeholder="למשל: מבני נתונים / הסתברות / מערכות הפעלה",
                rtl=True,
                text_align="right",
                elem_classes=["rtl-input"],
            )
            syllabus_upload = gr.File(
                label="2. קובץ סילבוס הקורס (חובה — PDF, PPTX, TXT או תמונה)",
                file_count="single",
                file_types=[".pdf", ".pptx", ".png", ".jpg", ".jpeg", ".webp", ".txt"],
            )
            initial_mats_upload = gr.File(
                label="3. מצגות, סיכומים או תמונות ראשונות (אופציונלי)",
                file_count="multiple",
                file_types=[
                    ".pptx",
                    ".pdf",
                    ".txt",
                    ".md",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                ],
            )
            create_course_status = gr.HTML(value="")
            with gr.Row():
                create_course_btn = gr.Button(
                    "✨ בנה קורס ושמור בקטלוג", variant="primary", scale=2
                )
                close_create_bottom_btn = gr.Button(
                    "ביטול", variant="secondary", scale=1
                )

    # --- פופ-אפ 2: הוספת חומרים לקורס הפעיל ---
    with gr.Column(visible=False, elem_classes=["modal-backdrop"]) as add_materials_modal:
        with gr.Column(elem_classes=["modal-card"]):
            with gr.Row():
                gr.HTML(
                    '<h3 class="modal-title" dir="rtl">📚 הוספת חומרי לימוד לקורס</h3>',
                    scale=5,
                )
                close_mat_top_btn = gr.Button(
                    "✖ סגור", variant="secondary", size="sm", scale=1
                )
            materials_course_info_html = gr.HTML(value="")
            extra_files = gr.File(
                label="העלאת מצגת (.pptx), PDF, קובץ טקסט או תמונה",
                file_count="multiple",
                file_types=[
                    ".pptx",
                    ".pdf",
                    ".txt",
                    ".md",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                ],
            )
            add_mat_status = gr.HTML(value="")
            with gr.Row():
                add_mat_btn = gr.Button(
                    "➕ הוסף ואינדקס לקורס", variant="primary", scale=2
                )
                close_mat_bottom_btn = gr.Button(
                    "סגור", variant="secondary", scale=1
                )

    # --- חיבורי אירועים ---
    session_outputs = [
        progress_board,
        exercise_display,
        current_exercise_id,
        code_input,
        output_box,
        last_weak_concept,
        adaptive_state,
        status_banner,
        history_panel,
        next_ex_btn,
    ]

    login_outputs = [
        login_view,
        workspace_view,
        logged_in_student,
        login_notice_html,
        user_greeting_html,
        workspace_course_dropdown,
        *session_outputs,
    ]

    enter_btn.click(
        fn=handle_login,
        inputs=[login_name_input, login_course_dropdown],
        outputs=login_outputs,
    )
    login_name_input.submit(
        fn=handle_login,
        inputs=[login_name_input, login_course_dropdown],
        outputs=login_outputs,
    )

    # החלפת קורס בתוך סביבת העבודה (מופעל רק בבחירה יזומה של המשתמש).
    workspace_course_dropdown.select(
        fn=load_student_session,
        inputs=[logged_in_student, workspace_course_dropdown],
        outputs=session_outputs,
    )

    logout_btn.click(
        fn=handle_logout,
        outputs=[
            login_view,
            workspace_view,
            create_course_modal,
            add_materials_modal,
            logged_in_student,
            login_name_input,
            login_notice_html,
            login_course_dropdown,
            *session_outputs,
        ],
    )

    submit_btn.click(
        fn=handle_diagnosis,
        inputs=[
            logged_in_student,
            workspace_course_dropdown,
            current_exercise_id,
            code_input,
            adaptive_state,
        ],
        outputs=[
            output_box,
            progress_board,
            last_weak_concept,
            adaptive_state,
            status_banner,
            history_panel,
            next_ex_btn,
        ],
    )

    next_ex_btn.click(
        fn=load_next_exercise,
        inputs=[
            logged_in_student,
            workspace_course_dropdown,
            last_weak_concept,
            adaptive_state,
        ],
        outputs=session_outputs,
    )

    # פתיחה וסגירה של פופ-אפ יצירת קורס חדש.
    open_create_outputs = [
        create_course_modal,
        new_course_name,
        syllabus_upload,
        initial_mats_upload,
        create_course_status,
    ]
    open_create_from_login_btn.click(
        fn=open_create_course_modal, outputs=open_create_outputs
    )
    open_create_from_ws_btn.click(
        fn=open_create_course_modal, outputs=open_create_outputs
    )
    close_create_top_btn.click(
        fn=close_create_course_modal, outputs=[create_course_modal]
    )
    close_create_bottom_btn.click(
        fn=close_create_course_modal, outputs=[create_course_modal]
    )

    create_course_btn.click(
        fn=handle_create_course,
        inputs=[
            logged_in_student,
            login_name_input,
            new_course_name,
            syllabus_upload,
            initial_mats_upload,
        ],
        outputs=[
            create_course_modal,
            create_course_status,
            new_course_name,
            syllabus_upload,
            initial_mats_upload,
            login_course_dropdown,
            workspace_course_dropdown,
            login_notice_html,
            *session_outputs,
        ],
    )

    # פתיחה וסגירה של פופ-אפ הוספת חומרים.
    open_materials_btn.click(
        fn=open_materials_modal,
        inputs=[workspace_course_dropdown],
        outputs=[
            add_materials_modal,
            materials_course_info_html,
            extra_files,
            add_mat_status,
        ],
    )
    close_mat_top_btn.click(
        fn=close_materials_modal, outputs=[add_materials_modal]
    )
    close_mat_bottom_btn.click(
        fn=close_materials_modal, outputs=[add_materials_modal]
    )

    add_mat_btn.click(
        fn=handle_add_materials,
        inputs=[workspace_course_dropdown, extra_files],
        outputs=[add_mat_status, extra_files],
    )

    demo.load(
        fn=refresh_on_page_load,
        outputs=[login_course_dropdown, workspace_course_dropdown],
    )

if __name__ == "__main__":
    demo.launch(theme=app_theme, css=custom_css)
