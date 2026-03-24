from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Repo root first, then backend-local overrides when both exist.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    cborg_api_key: str = ""
    cborg_base_url: str = "https://api.cborg.lbl.gov"
    cborg_model: str = "lbl/cborg-chat:latest"
    cborg_requests_per_minute: int = 30

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8000/auth/callback"
    google_token_path: str = "./data/google_token.json"

    database_url: str = "sqlite:///./data/app.db"

    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # After OAuth, browser redirects here (Vite dev server or static hosting).
    frontend_origin: str = "http://127.0.0.1:5173"  # env: FRONTEND_ORIGIN

    extraction_prompt_version: str = "v1"
    schema_path: str = ""  # default: repo schemas/extraction_v1.json relative to cwd

    def resolved_schema_path(self) -> Path:
        if self.schema_path:
            return Path(self.schema_path).resolve()
        # backend/../schemas/extraction_v1.json
        here = Path(__file__).resolve().parent
        return (here.parent.parent / "schemas" / "extraction_v1.json").resolve()


settings = Settings()
