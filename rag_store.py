import base64
import mimetypes
from pathlib import Path

import chromadb
from pydantic import BaseModel, Field

from course_manager import (
    IMAGE_EXTENSIONS,
    extract_text_from_file,
    get_course_data,
    get_course_materials_dir,
)
from llm_client import MODEL, llm_client

CHROMA_PATH = Path("data/chroma_db")
COLLECTION_NAME = "multi_course_lectures"


# מייצג מקטע לימוד סמנטי אחד שחולץ מחומרי הרצאה ושויך למושג מהסילבוס.
class SemanticChunk(BaseModel):
    title: str = Field(description="כותרת קצרה וברורה של יחידת הלימוד")
    concept_id: str = Field(
        description="מזהה המושג המתאים ביותר מתוך רשימת המושגים של סילבוס הקורס"
    )
    content: str = Field(
        description="התוכן המלא והנקי של המקטע, כולל הסברים ודוגמאות, לאחר איחוד שקפי אנימציה כפולים"
    )


# מייצג את רשימת כל המקטעים הסמנטיים שהמודל החזיר עבור קובץ הרצאה אחד.
class LectureChunks(BaseModel):
    chunks: list[SemanticChunk]


# פותח את מאגר החיפוש המקומי, ומחזיר את המקום שבו נשמרים קטעי השיעורים.
def _get_collection():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_or_create_collection(name=COLLECTION_NAME)


# בונה את ההוראות למודל: איך לחלק מצגת לקטעים, ומהם הנושאים המותרים בקורס.
def _get_concepts_prompt(course_id: str) -> str:
    course_data = get_course_data(course_id)
    if not course_data:
        raise ValueError(f"לא נמצא קורס עם המזהה: {course_id}")

    concepts_desc = "\n".join(
        f"- {c['concept_id']}: {c['title']} ({c['description']})"
        for c in course_data["concepts"]
    )
    return f"""
אתה מומחה לעיבוד חומרי לימוד עבור מערכת RAG חינוכית בקורס "{course_data['course_title']}".
עליך לבצע פיצול סמנטי חכם לפי הכללים הבאים:
1. סנן חלקים ריקים או חסרי תוכן לימודי.
2. אם יש סדרת שקפים או עמודים שמציגה אנימציה שלב-אחר-שלב של אותה דוגמה, אחד את כולם למקטע אחד שלם וברור.
3. שמור על כל קטעי הקוד, הנוסחאות וההגדרות במלואם ובמדויק בתוך המקטע הרלוונטי.
4. שמור שאלות ותרגילים שמופיעים בחומר כלשונם ובמלואם, במקטע של הנושא שלהם.
5. שייך כל מקטע לאחד ממזהי המושגים הבאים מתוך סילבוס הקורס בלבד:
{concepts_desc}
"""


# ממיר את המקטעים שהמודל החזיר לרשומות לשמירה ב-ChromaDB.
def _build_chunk_records(
    course_id: str, file_path: Path, parsed: LectureChunks
) -> list[dict]:
    return [
        {
            "id": f"{course_id}_{file_path.name}_chunk_{idx}",
            "text": f"## {chunk.title}\n\n{chunk.content}",
            "metadata": {
                "course_id": course_id,
                "concept_id": chunk.concept_id,
                "source": file_path.name,
                "title": chunk.title,
            },
        }
        for idx, chunk in enumerate(parsed.chunks)
    ]


# שולח טקסט של מצגת או PDF למודל, ומקבל בחזרה קטעים מסודרים לפי נושא.
def _process_text_document(course_id: str, file_path: Path, raw_text: str) -> list[dict]:
    if not raw_text.strip():
        return []

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "system", "content": _get_concepts_prompt(course_id)},
            {"role": "user", "content": raw_text},
        ],
        response_format=LectureChunks,
    )

    parsed: LectureChunks | None = response.choices[0].message.parsed
    if parsed is None:
        raise ValueError(f"המודל לא החזיר מקטעים תקינים עבור הקובץ: {file_path.name}")
    return _build_chunk_records(course_id, file_path, parsed)


# שולח תמונה למודל, ומקבל בחזרה קטעי לימוד שחולצו ממנה.
def _process_image_file(course_id: str, image_path: Path) -> list[dict]:
    mime_type, _ = mimetypes.guess_type(str(image_path))
    b64_data = base64.b64encode(image_path.read_bytes()).decode("utf-8")
    data_url = f"data:{mime_type or 'image/png'};base64,{b64_data}"

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "system", "content": _get_concepts_prompt(course_id)},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "חלץ את כל ההסברים, התרשימים, הנוסחאות וקטעי הקוד מהתמונה וחלק למקטעים סמנטיים.",
                    },
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        response_format=LectureChunks,
    )

    parsed: LectureChunks | None = response.choices[0].message.parsed
    if parsed is None:
        raise ValueError(f"המודל לא החזיר מקטעים תקינים עבור התמונה: {image_path.name}")
    return _build_chunk_records(course_id, image_path, parsed)


# מעבד קבצים חדשים, וגם קבצים שנמצאים בתיקייה אבל חסרים במאגר (למשל אחרי הורדת הפרויקט מ-Git).
def build_course_knowledge_base(
    course_id: str, new_files: set[str] | None = None, reindex_all: bool = False
) -> tuple[int, set[str]]:
    """שומר ב-ChromaDB ומחזיר את מספר המקטעים בקורס ואת מזהי הנושאים שקיבלו חומר."""
    materials_dir = get_course_materials_dir(course_id)
    collection = _get_collection()
    stored = collection.get(where={"course_id": course_id}, include=["metadatas"])
    indexed_files = {m["source"] for m in stored["metadatas"] or []}
    updated_concepts: set[str] = set()

    for file_path in sorted(materials_dir.iterdir()):
        if not file_path.is_file():
            continue
        is_new = reindex_all or file_path.name in (new_files or set())
        if not is_new and file_path.name in indexed_files:
            continue
        chunks: list[dict] = []
        suffix = file_path.suffix.lower()
        if suffix in IMAGE_EXTENSIONS:
            chunks = _process_image_file(course_id, file_path)
        elif suffix in {".pptx", ".pdf", ".txt", ".md"}:
            raw_text = extract_text_from_file(file_path, include_markers=True)
            chunks = _process_text_document(course_id, file_path, raw_text)
        if not chunks:
            continue

        # מוחק מקטעים של גרסה קודמת של אותו קובץ, ואז שומר את החדשים.
        if file_path.name in indexed_files:
            collection.delete(
                where={"$and": [{"course_id": course_id}, {"source": file_path.name}]}
            )
        collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
        )
        updated_concepts.update(c["metadata"]["concept_id"] for c in chunks)

    total = len(collection.get(where={"course_id": course_id}, include=[])["ids"])
    return total, updated_concepts


# מחזיר את כל חומר הלימוד שנשמר לנושא אחד, או טקסט ריק אם לא הועלה לו חומר.
def get_concept_material(course_id: str, concept_id: str) -> str:
    where_filter = {"$and": [{"course_id": course_id}, {"concept_id": concept_id}]}
    stored = _get_collection().get(where=where_filter, include=["documents"])
    return "\n\n---\n\n".join(stored["documents"] or [])


# מחפש במאגר קטעי שיעור שקשורים לנושא ולתשובת הסטודנט.
def retrieve_concept_context(
    course_id: str, concept_id: str, query: str, n_results: int = 2
) -> str:
    """מאחזר מקטעים רלוונטיים מתוך חומרי הקורס הספציפי בלבד."""
    collection = _get_collection()
    if collection.count() == 0:
        return ""

    where_filter = {"$and": [{"course_id": course_id}, {"concept_id": concept_id}]}
    matching = collection.get(where=where_filter, include=[])
    available = len(matching.get("ids", []))
    if available == 0:
        return ""

    results = collection.query(
        query_texts=[query],
        n_results=min(n_results, available),
        where=where_filter,
    )
    docs = results.get("documents", [[]])[0]
    return "\n\n---\n\n".join(docs) if docs else ""