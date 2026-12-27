# תיעוד מערכת — מערכת למידה אדפטיבית (`adaptive-learning-ai`)

## 1. מבוא וייעוד המערכת
המערכת היא מורה פרטי אקדמי אדפטיבי המבוסס על AI. היא מאפשרת לפתוח קורס חדש מתוך קובץ סילבוס, לבנות ממנו אוטומטית רשימת נושאים מסודרת עם דרישות קדם (Prerequisites) ותרגילי פתיחה, לנהל מאגר חומרי הרצאה לחיפוש סמנטי (RAG), לבדוק את פתרונות הסטודנטים, לעדכן את רמת השליטה בכל נושא ולהמליץ על התרגיל הבא.

## 2. איך מריצים
מתוך תיקיית הפרויקט (באמצעות `uv`):
```bash
uv run python ui.py
```
המערכת מריצה ממשק ווב מבוסס **Gradio** (`demo.launch(css=custom_css)`), שנפתח בדפדפן.

## 3. ארכיטקטורה וזרימת המשתמש
בממשק (`ui.py`) יש שתי לשוניות מרכזיות:
1. **תרגול בקורס:**
   - בחירת שם סטודנט/ית וקורס מהקטלוג המשותף.
   - טעינת ההתקדמות מ-`progress_store.py` ובחירת התרגיל המומלץ הבא.
   - הגשת קוד או פתרון טקסטואלי ולחיצה על **"אבחן פתרון"**.
   - המערכת שולפת קטעי הרצאה רלוונטיים מ-ChromaDB (`rag_store.py`), שולחת אותם יחד עם התרגיל, הפתרון ו-3 ההגשות האחרונות ל-LLM (`diagnosis.py`), ומחזירה משוב מובנה בעברית.
   - עדכון ציוני השליטה וההיסטוריה בקובץ ההתקדמות, והצגת מפת שליטה מעודכנת.
   - אפשרות להוסיף מצגות, קובצי PDF או תמונות לקורס הנבחר ולאנדקס אותם מיד למאגר החיפוש.
2. **פתיחת קורס חדש (מסילבוס):**
   - הזנת שם קורס והעלאת קובץ סילבוס (חובה — PDF, PPTX, תמונה או TXT).
   - חילוץ טקסט (או שליחת תמונה ב-Base64) ל-LLM שמחזיר מבנה קורס קשיח: נושאים, דרישות קדם ו-2 תרגילים לכל נושא.
   - שמירת הקורס בקטלוג המשותף (`data/courses_catalog.json`) ויצירת תיקייה ייעודית תחת `data/courses/<course_id>/`.
   - אפשרות לצרף מצגות/סיכומים ראשונים שמאונדקסים מיד ל-ChromaDB.

## 4. הקבצים והמודולים במערכת
* **`ui.py`** — ממשק המשתמש (Gradio), ניהול מצב (State), תצוגת מפת השליטה וכרטיס התרגיל, פתיחת קורס והעלאת חומרים, ואלגוריתם נעילת הנושאים והמלצת התרגיל הבא.
* **`course_manager.py`** — ניהול קטלוג הקורסים, יצירת `course_id` מתוך שם הקורס (`_slugify_course_id`), חילוץ טקסט מקבצי PDF/PPTX/TXT/MD, ובניית קורס חדש מתוך סילבוס באמצעות LLM ופלט מובנה.
* **`diagnosis.py`** — מנוע האבחון. בונה הנחיות מערכת עם רשימת צמתי הידע, שולף הקשר רלוונטי מה-RAG ו-3 הגשות אחרונות מהיסטוריית הסטודנט, ושולח ל-LLM כדי להחזיר אבחון מובנה (`DiagnosisResult`).
* **`rag_store.py`** — ניהול מאגר ה-RAG ב-ChromaDB. חילוץ טקסט משקפי PPTX ומעמודי PDF (או עיבוד תמונות), פיצול סמנטי למקטעים (Chunks) באמצעות LLM ושיוך כל מקטע ל-`concept_id`, שמירה באוסף `multi_course_lectures` ושליפה ממוקדת לפי `course_id` ו-`concept_id`.
* **`progress_store.py`** — קריאה וכתיבה של התקדמות הסטודנטים בקובץ `data/student_progress.json`, כולל יצירת פרופיל התחלתי עם ציון `0.0` בכל נושא ועדכון ציונים והיסטוריה אחרי כל הגשה.
* **`models.py`** — הגדרת סכמות Pydantic לאבחון ולהתקדמות: `StudentSubmission`, `DiagnosisResult`, `SubmissionRecord`, `StudentProgress`.

*(הערה: הקובץ הישן `knowledge_graph.py` אינו קיים יותר במבנה הנוכחי; ניהול דרישות הקדם מתבצע ישירות דרך שדה `prerequisites` ב-`course_data.json` והפונקציה `_is_concept_unlocked` ב-`ui.py`.)*

## 5. איפה יש שימוש ב-LLM?
הקריאות מתבצעות דרך ספריית `openai` (באמצעות `OPENAI_BASE_URL` ו-`OPENAI_API_KEY`, עם מודל ברירת מחדל `gemini-3.5-flash-lite`) ועם פלט מובנה (Structured Outputs / Pydantic):
1. **`course_manager.py` (`create_course_from_syllabus`)** — ניתוח סילבוס (טקסט או תמונה) והפקת `GeneratedCourseStructure` (רשימת נושאים, דרישות קדם ו-2 תרגילים לכל נושא).
2. **`rag_store.py` (`_process_text_document`, `_process_image_file`)** — פיצול סמנטי חכם של מצגות, PDF ותמונות למקטעים (`LectureChunks`), כולל איחוד שקפי אנימציה ושיוך כל מקטע ל-`concept_id` מתוך הסילבוס.
3. **`diagnosis.py` (`diagnose_submission`)** — בדיקת פתרון הסטודנט והחזרת `DiagnosisResult` (תקין/לא תקין, פער ידע, `weak_concept_id`, משוב והמלצה לצעד הבא).

**רכיבים דטרמיניסטיים ללא LLM:** חישוב ציוני השליטה ועדכון JSON (`progress_store.py`), נעילת נושאים והמלצת התרגיל הבא (`ui.py`), חילוץ טקסט גולמי מ-PDF/PPTX (`pypdf` / `python-pptx`), וניהול ממשק המשתמש (`gradio`).

## 6. מודלי הנתונים (Pydantic)
* **ב-`models.py`:**
  * `StudentSubmission`: `student_name`, `topic`, `exercise_id`, `exercise_prompt`, `code_or_answer`.
  * `DiagnosisResult`: `is_correct`, `status`, `identified_gap`, `weak_concept_id`, `feedback`, `recommended_step`.
  * `SubmissionRecord`: `timestamp`, `exercise_id`, `concept_id`, `is_correct`, `identified_gap`.
  * `StudentProgress`: `student_name`, `mastery` (מילון `0.0` עד `1.0`), `completed_exercises`, `history`.
* **ב-`course_manager.py`:**
  * `GeneratedCourseStructure`: `course_title`, `is_programming_course`, `concepts` (`GeneratedConcept`), `exercises` (`GeneratedExercise`).
* **ב-`rag_store.py`:**
  * `LectureChunks`: רשימה של `SemanticChunk` (`title`, `concept_id`, `content`).

## 7. לוגיקת השליטה והמלצת התרגיל הבא
* **סף שליטה (`MASTERY_THRESHOLD`):** `0.7` (70%).
* **עדכון ציונים (`progress_store.py`):**
  * פתרון תקין (`is_correct=True`): `+0.4` לציון הנושא (עד מקסימום `1.0`) והוספת התרגיל ל-`completed_exercises`.
  * פתרון שגוי (`is_correct=False`): `-0.15` לציון הנושא (מינימום `0.0`). אם זוהה `weak_concept_id` שונה מהנושא הנוכחי ומופיע ב-`mastery`, מורידים לו `0.1` (מינימום `0.0`).
* **בחירת התרגיל הבא (`_recommend_next_exercise` ב-`ui.py`):**
  1. אם קיים `weak_concept_id` פתוח (שכל דרישות הקדם שלו עברו `0.7`) — מתרגלים אותו.
  2. אחרת, בוחרים את הנושא הראשון הפתוח שטרם הגיע ל-`0.7`.
  3. אחרת (אם הכול נשלט), בוחרים את הנושא האחרון בקורס.
  4. מתוך תרגילי הנושא הנבחר, מסננים תרגילים שטרם הושלמו (או חוזרים לכולם אם כולם הושלמו) וממיינים לפי רמת קושי עולה (`difficulty`).

## 8. תיקיות נתונים ומאגר RAG (ChromaDB)
* `data/courses_catalog.json` — קטלוג הקורסים המשותף לכל הסטודנטים.
* `data/courses/<course_id>/` — תיקייה לכל קורס, הכוללת את קובץ הסילבוס המקורי (`syllabus_*`), את מבנה הקורס והתרגילים (`course_data.json`), ואת תיקיית `materials/` עם המצגות וה-PDF שהועלו.
* `data/student_progress.json` — שמירת התקדמות אישית לפי `course_id` ושם הסטודנט.
* `data/chroma_db/` — מסד הנתונים הווקטורי של ChromaDB (PersistentClient), באוסף `multi_course_lectures`.
  * **שליפה (`retrieve_concept_context`):** מחזירה עד `n_results=2` מקטעים המסוננים לפי `course_id` ו-`concept_id` (`$and`).

## 9. תלויות ומשתני סביבה
* **גרסת Python נדרשת:** `>=3.12` (מתוך `pyproject.toml`).
* **ספריות מרכזיות:** `gradio>=6.31.0`, `chromadb>=1.5.9`, `openai>=3.52.0`, `pydantic>=2.14.2`, `pypdf>=7.3.1`, `python-pptx>=1.0.2`, `python-dotenv>=1.2.4`.
* **משתני סביבה (נטענים מקובץ `.env`):**
  * `OPENAI_API_KEY` — מפתח API.
  * `OPENAI_BASE_URL` — כתובת בסיס ל-API (תואם OpenAI).
  * `MODEL` — שם המודל (ברירת מחדל בקוד: `gemini-3.5-flash-lite`).

## 10. מגבלות ידועות של המערכת
* **אין הרצת קוד בפועל (No Sandbox Execution):** הבדיקה והאבחון ב-`diagnosis.py` נעשים אך ורק באמצעות LLM המנתח את הקוד/תשובה כטקסט; הקוד של הסטודנט לא מורץ ולא נבדק מול טסטים אוטומטיים.
* **תלות בהעלאה מחדש בעת אינדוקס (`build_course_knowledge_base`):** הפונקציה עוברת בכל הפעלה על *כל* הקבצים בתיקיית `materials/` ושולחת אותם מחדש ל-LLM (אם נוספה מצגת אחת, גם הקבצים הקיימים יעובדו שוב באמצעות `upsert`).
* **אין אימות משתמשים/סיסמאות:** זיהוי הסטודנט מתבצע לפי מחרוזת שם בלבד בשדה הטקסט (`name_input`), וכל הנתונים נשמרים מקומית בקובץ JSON יחיד (`data/student_progress.json`).
* **מודל Embeddings ברירת מחדל של Chroma:** הקוד אינו מגדיר במפורש פונקציית Embeddings מותאמת ב-`chromadb`, ולכן נעשה שימוש בברירת המחדל של `chromadb`.
* **תמיכה חלקית בסוגי קבצים ב-RAG:** `course_manager.py` תומך ב-`.txt` ו-`.md` עבור סילבוס, אך `build_course_knowledge_base` ב-`rag_store.py` מעבדת רק `.pptx`, `.pdf` ותמונות (`.png`, `.jpg`, `.jpeg`, `.webp`).
````[cite: 8]
