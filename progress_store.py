import json
import os
import urllib.request
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from models import StudentProgress, SubmissionRecord
from knowledge_graph import KNOWLEDGE_GRAPH

load_dotenv()

DATA_DIR = Path("data")
PROGRESS_FILE = DATA_DIR / "student_progress.json"


def reset_from_seed() -> bool:
    """מושך את נתוני ההתחלה הנקיים מ-Dropbox ודורס את הקובץ המקומי."""
    seed_url = os.getenv("SEED_DATA_URL", "").strip().strip('"').strip("'")
    if not seed_url:
        return False

    try:
        with urllib.request.urlopen(seed_url, timeout=10) as response:
            raw_text = response.read().decode("utf-8")
            # מוודא שהקובץ שירד הוא JSON תקין ולא ריק לפני שדורסים את המקומי
            parsed = json.loads(raw_text)
            if not isinstance(parsed, dict) or not parsed:
                return False

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PROGRESS_FILE.write_text(
            json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return True
    except Exception:
        # במקרה שאין חיבור לאינטרנט, נשארים עם הקובץ המקומי הקיים
        return False


def _load_all() -> dict[str, dict]:
    if not PROGRESS_FILE.exists():
        return {}
    try:
        return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save_all(data: dict[str, dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROGRESS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def get_student_progress(student_name: str) -> StudentProgress:
    clean_name = student_name.strip() or "סטודנט אורח"
    all_data = _load_all()

    if clean_name in all_data:
        progress = StudentProgress.model_validate(all_data[clean_name])
        for cid in KNOWLEDGE_GRAPH:
            progress.mastery.setdefault(cid, 0.0)
        return progress

    initial_mastery = {cid: 0.0 for cid in KNOWLEDGE_GRAPH}
    progress = StudentProgress(student_name=clean_name, mastery=initial_mastery)
    save_student_progress(progress)
    return progress


def save_student_progress(progress: StudentProgress) -> None:
    all_data = _load_all()
    all_data[progress.student_name] = progress.model_dump()
    _save_all(all_data)


def update_student_progress(
    student_name: str,
    concept_id: str,
    exercise_id: str,
    is_correct: bool,
    identified_gap: str,
    weak_concept_id: str | None = None,
) -> StudentProgress:
    progress = get_student_progress(student_name)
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
    )
    progress.history.append(record)
    save_student_progress(progress)
    return progress


# איפוס אוטומטי מנתוני הענן בכל הרצה מחדש של האפליקציה
reset_from_seed()