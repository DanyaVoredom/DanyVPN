import httpx

import config

API = "https://pay.crypt.bot/api"
_HEADERS = {"Crypto-Pay-API-Token": config.CRYPTOBOT_TOKEN}


def _check(resp):
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"cryptopay: {data}")
    return data["result"]


async def create_invoice(tg_id, amount):
    body = {
        "asset": config.CRYPTOBOT_ASSET,
        "amount": str(amount),
        "description": f"Поддержка DanyVPN {amount} {config.CRYPTOBOT_ASSET}",
        "payload": f"crypto:{tg_id}:{amount}",
        "expires_in": 3600,
    }
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(API + "/createInvoice", headers=_HEADERS, json=body)
        res = _check(r)
    return res["bot_invoice_url"], str(res["invoice_id"])


async def get_paid(invoice_ids):
    if not invoice_ids:
        return []
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(
            API + "/getInvoices",
            headers=_HEADERS,
            params={"invoice_ids": ",".join(str(i) for i in invoice_ids)},
        )
        res = _check(r)
    return [i for i in res.get("items", []) if i.get("status") == "paid"]
