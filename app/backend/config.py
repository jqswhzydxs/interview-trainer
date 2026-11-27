import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def database_url():
    url = os.getenv("DATABASE_URL", "sqlite:///data/study.db")
    if url.startswith("sqlite:///") and not Path(url[10:]).is_absolute():
        path = ROOT / url[10:]
        path.parent.mkdir(parents=True, exist_ok=True)
        return "sqlite:///" + path.as_posix()
    return url
