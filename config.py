import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Telegram Bot token (@BotFather)
    BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

    # Telegram user ID who receives reports (@userinfobot)
    RECIPIENT_ID: int = int(os.getenv("RECIPIENT_ID", "0"))

    # Ollama local model
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "gemma3:4b")

    # Report schedule: "daily", "every3days", "weekly", "manual"
    REPORT_SCHEDULE: str = os.getenv("REPORT_SCHEDULE", "every3days")

    # Gemini API key (aistudio.google.com)
    # GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    # GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

config = Config()
