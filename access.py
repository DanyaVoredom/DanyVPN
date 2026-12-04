import config


def tg_allowed(tg_id):
    if not config.PRIVATE_MODE:
        return True
    try:
        return int(tg_id) in config.PRIVATE_IDS
    except (TypeError, ValueError):
        return False


def email_allowed(email):
    if not config.PRIVATE_MODE:
        return True
    return (email or "").lower() in config.PRIVATE_EMAILS


def client_allowed(row):
    if not config.PRIVATE_MODE:
        return True
    if not row["enable"]:
        return False
    return tg_allowed(row["tg_id"]) or email_allowed(row["email"])
