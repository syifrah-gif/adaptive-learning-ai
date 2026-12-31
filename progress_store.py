import json
from datetime import datetime
from pathlib import Path

from course_manager import get_course_data
from models import StudentProgress, SubmissionRecord

DATA_DIR = Path("data")
PROGRESS_FILE = DATA_DIR / "student_progress.json"
# סף כישלונות רצופים באותו מושג שמשדרג אוטומטית את הטיפול לרמת פער עקרוני.
FAILURE_THRESHOLD = 2


# קורא את קובץ ההתקדמות ומחזיר את כל הנתונים. אם הקובץ חסר או פגום, מחזיר מילון ריק.
def _load_all() -> dict[str, dict]:
    if not PROGRESS_FILE.exists():
        return {}
    try:
        return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


# שומר את כל נתוני ההתקדמות לקובץ.
def _save_all(data: dict[str, dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROGRESS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# מחזיר את רשימת מזהי הנושאים של קורס. אם הקורס לא נמצא, מחזיר רשימה ריקה.
def _get_course_concept_ids(course_id: str) -> list[str]:
    course_data = get_course_data(course_id)
    if not course_data:
        return []
    return [c["concept_id"] for c in course_data.get("concepts", [])]


# טוען את ההתקדמות של סטודנט בקורס. אם אין עדיין רשומה, יוצר אחת חדשה עם ציון 0 בכל נושא.
def get_student_progress(student_name: str, course_id: str) -> StudentProgress:
    """טוען או יוצר פרופיל התקדמות אישי לסטודנטית עבור קורס ספציפי."""
    clean_name = student_name.strip() or "סטודנט אורח"
    all_data = _load_all()
    course_records = all_data.get(course_id, {})
    concept_ids = _get_course_concept_ids(course_id)

    if isinstance(course_records, dict) and clean_name in course_records:
        progress = StudentProgress.model_validate(course_records[clean_name])
        for cid in concept_ids:
            progress.mastery.setdefault(cid, 0.0)
        return progress

    initial_mastery = {cid: 0.0 for cid in concept_ids}
    progress = StudentProgress(student_name=clean_name, mastery=initial_mastery)
    save_student_progress(progress, course_id)
    return progress


# שומר את ההתקדמות של סטודנט אחד בתוך נתוני הקורס.
def save_student_progress(progress: StudentProgress, course_id: str) -> None:
    all_data = _load_all()
    if course_id not in all_data or not isinstance(all_data[course_id], dict):
        all_data[course_id] = {}
    all_data[course_id][progress.student_name] = progress.model_dump()
    _save_all(all_data)


# מעדכן את הציון אחרי הגשה: מעלה בהצלחה, מוריד בטעות, ורושם את ההגשה (כולל סוג הטעות) בהיסטוריה.
def update_student_progress(
    student_name: str,
    course_id: str,
    concept_id: str,
    exercise_id: str,
    is_correct: bool,
    identified_gap: str,
    weak_concept_id: str | None = None,
    error_type: str = "none",
) -> StudentProgress:
    progress = get_student_progress(student_name, course_id)
    current_score = progress.mastery.get(concept_id, 0.0)

    if is_correct:
        progress.mastery[concept_id] = round(min(1.0, current_score + 0.4), 2)
        if exercise_id not in progress.completed_exercises:
            progress.completed_exercises.append(exercise_id)
    else:
        progress.mastery[concept_id] = round(max(0.0, current_score - 0.15), 2)
        if (
            weak_concept_id
            and weak_concept_id in progress.mastery
            and weak_concept_id != concept_id
        ):
            weak_score = progress.mastery[weak_concept_id]
            progress.mastery[weak_concept_id] = round(max(0.0, weak_score - 0.1), 2)

    record = SubmissionRecord(
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        exercise_id=exercise_id,
        concept_id=concept_id,
        is_correct=is_correct,
        identified_gap=identified_gap,
        error_type="none" if is_correct else error_type,
    )
    progress.history.append(record)
    save_student_progress(progress, course_id)
    return progress


# שומר את מצב החיזוק הפתוח של הסטודנט, או מנקה אותו (None) כשאין חיזוק להשלים.
def save_adaptive_state(
    student_name: str, course_id: str, adaptive_state: dict | None
) -> None:
    progress = get_student_progress(student_name, course_id)
    if progress.adaptive_state == adaptive_state:
        return
    progress.adaptive_state = adaptive_state
    save_student_progress(progress, course_id)


# סופר באופן דטרמיניסטי כמה כישלונות רצופים היו לסטודנט באותו מושג מאז ההצלחה האחרונה בו.
def count_consecutive_failures(progress: StudentProgress, concept_id: str) -> int:
    failures = 0
    for record in reversed(progress.history):
        if record.concept_id != concept_id:
            continue
        if record.is_correct:
            break
        failures += 1
    return failures


# משלב את סיווג ה-LLM עם ספירת הכישלונות הדטרמיניסטית כדי לקבוע את חומרת הטעות בפועל.
def classify_effective_error(
    error_type: str,
    consecutive_failures: int,
    failure_threshold: int = FAILURE_THRESHOLD,
) -> str:
    if error_type == "none" and consecutive_failures == 0:
        return "none"
    if error_type == "conceptual_gap" or consecutive_failures >= failure_threshold:
        return "conceptual_gap"
    return "slip"


# קובע כמה שאלות חיזוק נקיות נדרשות לפני חזרה למסלול הרגיל: 1 לטעות רגעית, 2 לפער עקרוני.
def required_reinforcement_count(effective_error_type: str) -> int:
    if effective_error_type == "conceptual_gap":
        return 2
    if effective_error_type == "slip":
        return 1
    return 0
