import base64
import mimetypes
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field
from pptx import Presentation
from pypdf import PdfReader
import chromadb

from course_manager import get_course_data, get_course_materials_dir

load_dotenv()

CHROMA_PATH = Path("data/chroma_db")
COLLECTION_NAME = "multi_course_lectures"

llm_client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL"),
    api_key=os.getenv("OPENAI_API_KEY"),
)
MODEL = os.getenv("MODEL", "gemini-3.5-flash-lite")


class SemanticChunk(BaseModel):
    title: str = Field(description="כותרת קצרה וברורה של יחידת הלימוד")
    concept_id: str = Field(
        description="מזהה המושג המתאים ביותר מתוך רשימת המושגים של סילבוס הקורס"
    )
    content: str = Field(
        description="התוכן המלא והנקי של המקטע, כולל הסברים ודוגמאות, לאחר איחוד שקפי אנימציה כפולים"
    )


class LectureChunks(BaseModel):
    chunks: list[SemanticChunk]


# פותח את מאגר החיפוש המקומי, ומחזיר את המקום שבו נשמרים קטעי השיעורים.
# פותח את מאגר החיפוש המקומי, ומחזיר את המקום שבו נשמרים קטעי השיעורים.
def _get_collection():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_or_create_collection(name=COLLECTION_NAME)


# בונה את ההוראות למודל: איך לחלק מצגת לקטעים, ומהם הנושאים המותרים בקורס.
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
4. שייך כל מקטע לאחד ממזהי המושגים הבאים מתוך סילבוס הקורס בלבד:
{concepts_desc}
"""


# מוציא את הטקסט מכל שקפי המצגת.
# מוציא את הטקסט מכל שקפי המצגת.
def _extract_pptx_text(pptx_path: Path) -> str:
    prs = Presentation(str(pptx_path))
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        texts = [
            shape.text_frame.text.strip()
            for shape in slide.shapes
            if shape.has_text_frame and shape.text_frame.text.strip()
        ]
        if texts:
            slides.append(f"--- שקף {i} ---\n" + "\n".join(texts))
    return "\n\n".join(slides)


# מוציא את הטקסט מכל עמודי ה-PDF.
# מוציא את הטקסט מכל עמודי ה-PDF.
def _extract_pdf_text(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"--- עמוד {i} ---\n{text}")
    return "\n\n".join(pages)


# שולח טקסט של מצגת או PDF למודל, ומקבל בחזרה קטעים מסודרים לפי נושא.
# שולח טקסט של מצגת או PDF למודל, ומקבל בחזרה קטעים מסודרים לפי נושא.
def _process_text_document(course_id: str, file_path: Path, raw_text: str) -> list[dict]:
    if not raw_text.strip():
        return []

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "developer", "content": _get_concepts_prompt(course_id)},
            {"role": "user", "content": raw_text},
        ],
        response_format=LectureChunks,
    )

    parsed: LectureChunks = response.choices[0].message.parsed
    return [
        {
            "id": f"{course_id}_{file_path.stem}_chunk_{idx}",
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


# שולח תמונה למודל, ומקבל בחזרה קטעי לימוד שחולצו ממנה.
# שולח תמונה למודל, ומקבל בחזרה קטעי לימוד שחולצו ממנה.
def _process_image_file(course_id: str, image_path: Path) -> list[dict]:
    mime_type, _ = mimetypes.guess_type(str(image_path))
    b64_data = base64.b64encode(image_path.read_bytes()).decode("utf-8")
    data_url = f"data:{mime_type or 'image/png'};base64,{b64_data}"

    response = llm_client.chat.completions.parse(
        model=MODEL,
        messages=[
            {"role": "developer", "content": _get_concepts_prompt(course_id)},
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

    parsed: LectureChunks = response.choices[0].message.parsed
    return [
        {
            "id": f"{course_id}_{image_path.stem}_chunk_{idx}",
            "text": f"## {chunk.title}\n\n{chunk.content}",
            "metadata": {
                "course_id": course_id,
                "concept_id": chunk.concept_id,
                "source": image_path.name,
                "title": chunk.title,
            },
        }
        for idx, chunk in enumerate(parsed.chunks)
    ]


# עובר על כל קבצי החומר של הקורס, מחלק אותם לקטעים, ושומר במאגר החיפוש.
# עובר על כל קבצי החומר של הקורס, מחלק אותם לקטעים, ושומר במאגר החיפוש.
def build_course_knowledge_base(course_id: str) -> int:
    """מעבד את כל חומרי הלימוד שהועלו לקורס ספציפי ושומר ב-ChromaDB."""
    materials_dir = get_course_materials_dir(course_id)
    collection = _get_collection()
    all_chunks = []
    image_extensions = {".png", ".jpg", ".jpeg", ".webp"}

    for file_path in sorted(materials_dir.iterdir()):
        if not file_path.is_file():
            continue
        suffix = file_path.suffix.lower()
        if suffix == ".pptx":
            raw_text = _extract_pptx_text(file_path)
            all_chunks.extend(_process_text_document(course_id, file_path, raw_text))
        elif suffix == ".pdf":
            raw_text = _extract_pdf_text(file_path)
            all_chunks.extend(_process_text_document(course_id, file_path, raw_text))
        elif suffix in image_extensions:
            all_chunks.extend(_process_image_file(course_id, file_path))

    if not all_chunks:
        return 0

    collection.upsert(
        ids=[c["id"] for c in all_chunks],
        documents=[c["text"] for c in all_chunks],
        metadatas=[c["metadata"] for c in all_chunks],
    )
    return len(all_chunks)


# מחפש במאגר קטעי שיעור שקשורים לנושא ולתשובת הסטודנט.
# מחפש במאגר קטעי שיעור שקשורים לנושא ולתשובת הסטודנט.
def retrieve_concept_context(
    course_id: str, concept_id: str, query: str, n_results: int = 2
) -> str:
    """מאחזר מקטעים רלוונטיים מתוך חומרי הקורס הספציפי בלבד."""
    collection = _get_collection()
    if collection.count() == 0:
        return ""

    results = collection.query(
        query_texts=[query],
        n_results=n_results,
        where={"$and": [{"course_id": course_id}, {"concept_id": concept_id}]},
    )
    docs = results.get("documents", [[]])[0]
    return "\n\n---\n\n".join(docs) if docs else ""