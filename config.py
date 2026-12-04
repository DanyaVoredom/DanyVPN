import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


def _int_list(raw):
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            try:
                out.append(int(part))
            except ValueError:
                raise ValueError("expected comma-separated integers: %r" % raw) from None
    return out


def _int_env(name, default):
    raw = os.getenv(name, default)
    try:
        return int(raw)
    except ValueError:
        raise ValueError("%s must be an integer" % name) from None


def _float_env(name, default):
    raw = os.getenv(name, default)
    try:
        return float(raw)
    except ValueError:
        raise ValueError("%s must be a number" % name) from None


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = _int_list(os.getenv("ADMIN_IDS", ""))
PRIVATE_MODE = os.getenv("PRIVATE_MODE", "0").strip().lower() in ("1", "true", "yes", "on")
PRIVATE_IDS = _int_list(os.getenv("PRIVATE_IDS", "")) or ADMIN_IDS
PRIVATE_EMAILS = {
    part.strip().lower()
    for part in os.getenv("PRIVATE_EMAILS", "").split(",")
    if part.strip()
}
DB_PATH = os.getenv("DB_PATH", "/opt/DanyVPN/data/danyvpn.db")

FREE_SUB_URL = os.getenv("FREE_SUB_URL", "").strip()
SITE_URL = os.getenv("SITE_URL", "https://danyvpn.cloudpub.ru/").strip()
SUB_BASE_URL = os.getenv("SUB_BASE_URL", SITE_URL.rstrip("/")).strip()
MTG_SERVER = os.getenv("MTG_SERVER", "185.105.117.230").strip()
MTG_PORT = os.getenv("MTG_PORT", "4448").strip()
MTG_DOMAIN = os.getenv("MTG_DOMAIN", "vpn.yukino.my").strip()
MTG_RU_SERVER = os.getenv("MTG_RU_SERVER", "37.114.46.113").strip()
MTG_RU_PORT = os.getenv("MTG_RU_PORT", "8443").strip()
MTG_RU_DOMAIN = os.getenv("MTG_RU_DOMAIN", "game.37.114.46.113.sslip.io").strip()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

STARS_PRESETS = _int_list(os.getenv("STARS_PRESETS", "50,100,250,500"))
STARS_MIN = _int_env("STARS_MIN", "1")
STARS_MAX = _int_env("STARS_MAX", "100000")

CRYPTOBOT_TOKEN = os.getenv("CRYPTOBOT_TOKEN", "").strip()
CRYPTOBOT_ASSET = os.getenv("CRYPTOBOT_ASSET", "USDT").strip()
CRYPTO_PRESETS = [x.strip() for x in os.getenv("CRYPTO_PRESETS", "1,5,10,25").split(",") if x.strip()]
CRYPTO_MIN = _float_env("CRYPTO_MIN", "0.1")
CRYPTO_MAX = _float_env("CRYPTO_MAX", "0")


def validate():
    problems = []
    if not BOT_TOKEN:
        problems.append("BOT_TOKEN")
    if not ADMIN_IDS:
        problems.append("ADMIN_IDS")
    if STARS_MIN <= 0:
        problems.append("STARS_MIN")
    if STARS_MAX and STARS_MAX <= STARS_MIN:
        problems.append("STARS_MAX")
    if CRYPTO_MIN <= 0:
        problems.append("CRYPTO_MIN")
    if CRYPTO_MAX and CRYPTO_MAX <= CRYPTO_MIN:
        problems.append("CRYPTO_MAX")
    if problems:
        raise RuntimeError("config: " + ", ".join(problems))
