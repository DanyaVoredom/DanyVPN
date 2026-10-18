import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


def _int_list(raw):
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            out.append(int(part))
    return out


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = _int_list(os.getenv("ADMIN_IDS", ""))
DB_PATH = os.getenv("DB_PATH", "/opt/DanyVPN/data/danyvpn.db")

FREE_SUB_URL = os.getenv("FREE_SUB_URL", "").strip()
SITE_URL = os.getenv("SITE_URL", "https://danyvpn.cloudpub.ru/").strip()
SUB_BASE_URL = os.getenv("SUB_BASE_URL", SITE_URL.rstrip("/")).strip()
MTG_SERVER = os.getenv("MTG_SERVER", "37.114.46.113").strip()
MTG_PORT = os.getenv("MTG_PORT", "8443").strip()
MTG_DOMAIN = os.getenv("MTG_DOMAIN", "ya.ru").strip()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

STARS_PRESETS = _int_list(os.getenv("STARS_PRESETS", "50,100,250,500"))
STARS_MIN = int(os.getenv("STARS_MIN", "1"))
STARS_MAX = int(os.getenv("STARS_MAX", "100000"))

CRYPTOBOT_TOKEN = os.getenv("CRYPTOBOT_TOKEN", "").strip()
CRYPTOBOT_ASSET = os.getenv("CRYPTOBOT_ASSET", "USDT").strip()
CRYPTO_PRESETS = [x.strip() for x in os.getenv("CRYPTO_PRESETS", "1,5,10,25").split(",") if x.strip()]
CRYPTO_MIN = float(os.getenv("CRYPTO_MIN", "0.1"))
CRYPTO_MAX = float(os.getenv("CRYPTO_MAX", "0"))
