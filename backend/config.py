from pathlib import Path
from pydantic_settings import BaseSettings


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "medisync.db"


class Settings(BaseSettings):
    app_name: str = "MediSync AI"
    app_version: str = "0.1.0"
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    model_config = {
        "env_file": str(BASE_DIR / ".env"),
        "extra": "ignore",
    }


settings = Settings()
