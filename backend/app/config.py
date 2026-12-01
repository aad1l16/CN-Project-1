import os
import socket
from pathlib import Path

from dotenv import load_dotenv

# Load .env from repo root (CN-Project-1/.env) or backend/.env if present
REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]

load_dotenv(REPO_ROOT / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=False)


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


DB_HOST: str = os.getenv("DB_HOST", "127.0.0.1").strip()
DB_PORT: int = _int_env("DB_PORT", 5432)
DB_NAME: str = os.getenv("DB_NAME", "safespeak").strip()
DB_USER: str = os.getenv("DB_USER", "safespeak_user").strip()
DB_PASSWORD: str = _require_env("DB_PASSWORD")

JWT_SECRET: str = _require_env("JWT_SECRET")
JWT_ALGORITHM: str = "HS256"
JWT_EXPIRE_MINUTES: int = _int_env("JWT_EXPIRE_MINUTES", 60)

ENCRYPTION_KEY: str = _require_env("ENCRYPTION_KEY")

AUTH_COOKIE_NAME: str = os.getenv("AUTH_COOKIE_NAME", "safespeak_token").strip()
COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "true").strip().lower() in ("1", "true", "yes")

HOST_IP: str = os.getenv("HOST_IP", "192.168.58.20").strip()
API_HOST: str = HOST_IP
API_PORT: int = _int_env("API_PORT", 8000)
APP_HOSTNAME: str = os.getenv("APP_HOSTNAME", socket.gethostname()).strip()


def database_url() -> str:
    return f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"