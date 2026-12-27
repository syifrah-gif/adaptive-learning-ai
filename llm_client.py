import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

llm_client = OpenAI(
    base_url=os.getenv("OPENAI_BASE_URL", "").strip() or None,
    api_key=os.getenv("OPENAI_API_KEY"),
)
MODEL = os.getenv("MODEL", "").strip() or "gemini-3.5-flash-lite"
