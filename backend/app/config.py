from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    cors_origins: list[str] = ["http://localhost:3000"]
    # Base URL of the frontend application, used for redirect links in auth emails
    frontend_url: str = "http://localhost:3000"

    # Set in backend/.env (SUPABASE_URL, SUPABASE_SECRET_KEY), never commit real values
    supabase_url: str = ""
    # Supabase secret key, bypasses RLS so it must stay on the backend
    supabase_secret_key: str = ""
    # Supabase Storage buckets (create both in the dashboard)
    storage_bucket: str = "uploads"  # private: manuscripts, signed 1-hour links
    public_bucket: str = "avatars"  # public: avatars, permanent links
    # address of the frontend, used to build the link in the reset password email
    frontend_url: str = "http://localhost:3000"

    # address of the ML service (ml/), which runs the models
    ml_service_url: str = "http://127.0.0.1:8001"

    max_upload_mb: int = 20

    # Encrypts the users' own API keys (Models page) before they are saved in the
    # database. A Fernet key, made with:
    #   python -c "from cryptography.fernet import Fernet;
    #              print(Fernet.generate_key().decode())"
    # Changing it makes the saved keys unreadable, so users must enter them again.
    model_keys_secret: str = ""

    # Load the values above from backend/.env (from any folder the server starts in)
    model_config = SettingsConfigDict(
        env_file=Path(__file__).parent.parent / ".env", extra="ignore"
    )


settings = Settings()
