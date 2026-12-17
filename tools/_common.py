import os, sys, pathlib
from dotenv import load_dotenv
ROOT = pathlib.Path(__file__).resolve().parents[1]
STATE = ROOT / ".auth" / "state.json"
load_dotenv(ROOT / ".env")

def base_url() -> str:
    u = os.getenv("ECW_BASE_URL")
    if not u:
        sys.exit("Set ECW_BASE_URL in .env")
    return u
