import asyncio
import contextlib
import csv
import io
import logging
import subprocess
import time

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ContentType, ParseMode
from aiogram.exceptions import TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardRemove,
)

import access
import config
import cryptopay
import db
import keyboards as kb
import monitor
import mtproxy
import subs
import xui_clients
import xui_validate

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger("danyvpn")

bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

BOT_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="vpn", description="Получить VPN"),
    BotCommand(command="sub", description="Моя подписка"),
    BotCommand(command="support", description="Поддержка"),
    BotCommand(command="help", description="Помощь"),
    BotCommand(command="donate", description="Поддержать проект"),
    BotCommand(command="admin", description="Админка"),
    BotCommand(command="monitor", description="Мониторинг серверов"),
]

MENU_TEXT = "Привет. Это DanyVPN - бесплатный, безлимитный, быстрый VPN."

TEXT_MENU = (
    "DanyVPN - быстрый, безлимитный и открытый VPN.\n\n"
    "Получить VPN - ссылка на подписку.\n"
    "Поддержать проект - пожертвование любой суммы.\n"
    "Поддержка - написать вопрос, ответим здесь же.\n\n"
    f"Инструкции и приложения: {config.SITE_URL}"
)

SUPPORT_COOLDOWN = 5
SUPPORT_CONTENT = {
    ContentType.PHOTO,
    ContentType.VOICE,
    ContentType.VIDEO,
    ContentType.DOCUMENT,
    ContentType.AUDIO,
    ContentType.VIDEO_NOTE,
    ContentType.STICKER,
}
_support_last = {}


def is_admin(tg_id):
    return tg_id in config.ADMIN_IDS


def _allowed(tg_id):
    return is_admin(tg_id)


PRIVATE_TEXT = "VPN доступен по личному списку.\nДля получения личной подписки напишите @DanyaVoredom\n\nПоддержка доступна: /support или кнопка ниже."


def _parse_number(text, minimum, maximum=0):
    text = text.strip().replace(" ", "").replace(",", ".")
    if not text or not text.replace(".", "", 1).isdigit():
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value < minimum:
        return None
    if maximum > 0 and value > maximum:
        return None
    return value


def _support_allowed(tg_id):
    global _support_last
    now = time.time()
    if len(_support_last) > 10000:
        cutoff = now - 3600
        _support_last = {k: v for k, v in _support_last.items() if v >= cutoff}
    if now - _support_last.get(tg_id, 0) < SUPPORT_COOLDOWN:
        return False
    _support_last[tg_id] = now
    return True


def _mtg_targets():
    targets = []
    if config.MTG_SERVER and config.MTG_PORT and config.MTG_DOMAIN:
        targets.append(
            (
                "Основной",
                config.MTG_SERVER,
                config.MTG_PORT,
                config.MTG_DOMAIN,
            )
        )
    if config.MTG_RU_SERVER and config.MTG_RU_PORT and config.MTG_RU_DOMAIN:
        target = (
            "Запасной",
            config.MTG_RU_SERVER,
            config.MTG_RU_PORT,
            config.MTG_RU_DOMAIN,
        )
        if not any(existing[1:] == target[1:] for existing in targets):
            targets.append(target)
    return targets


async def sub_text(tg_id, sub_id=None):
    if not _allowed(tg_id):
        return PRIVATE_TEXT
    if sub_id is None:
        sub_id, _ = await asyncio.to_thread(subs.ensure_sub_id, tg_id)
    url = "%s/s/%s" % (config.SUB_BASE_URL, sub_id)
    text = f"VPN подписка:\n{url}\nСкопируй и вставь ее в клиенте/приложении."
    targets = _mtg_targets()
    if targets:
        text += "\n\nПрокси только для Telegram:"
        for label, host, port, domain in targets:
            link = await asyncio.to_thread(mtproxy.link, host, port, tg_id, domain)
            text += f"\n\n{label}:\n{link}"
        text += "\n\nЕсли первый адрес не подключится, попробуй запасной."
    return text


def sub_qr(tg_id, sub_id=None):
    import qrcode

    if not _allowed(tg_id):
        return None
    if sub_id is None:
        sub_id, _ = subs.ensure_sub_id(tg_id)
    url = "%s/s/%s" % (config.SUB_BASE_URL, sub_id)
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


async def _ensure_sub(tg_id):
    if not _allowed(tg_id):
        return None, False, ""
    sub_id, _ = await asyncio.to_thread(subs.ensure_sub_id, tg_id)
    url = "%s/s/%s" % (config.SUB_BASE_URL, sub_id)
    user = await db.get_user(tg_id)
    if not user or user.get("sub_url") != url:
        await db.save_user(tg_id, url)
        return {"sub_url": url, "sub_given_at": int(time.time())}, True, sub_id
    return user, False, sub_id


@dp.message(CommandStart())
async def cmd_start(m: Message):
    if not _allowed(m.from_user.id):
        await m.answer(PRIVATE_TEXT, reply_markup=kb.private_kb())
        return
    _, fresh, sub_id = await _ensure_sub(m.from_user.id)
    await _send_menu(m, MENU_TEXT)
    if fresh:
        await m.answer(
            await sub_text(m.from_user.id, sub_id),
            reply_markup=kb.sub_kb(bool(_mtg_targets())),
        )


async def _send_menu(m, text):
    try:
        rm = await m.answer("\u2063", reply_markup=ReplyKeyboardRemove())
        await bot.delete_message(chat_id=m.chat.id, message_id=rm.message_id)
    except Exception as e:
        logger.warning("menu kb remove: %s", e)
    await m.answer(text, reply_markup=kb.start_kb(is_admin(m.from_user.id)))


@dp.callback_query(F.data == "menu:start")
async def cb_menu_start(c: CallbackQuery):
    await c.message.edit_text(
        MENU_TEXT, reply_markup=kb.start_kb(is_admin(c.from_user.id))
    )
    await c.answer()


@dp.callback_query(F.data == "menu:vpn")
async def cb_menu_vpn(c: CallbackQuery):
    if not _allowed(c.from_user.id):
        await c.answer(PRIVATE_TEXT, show_alert=True)
        return
    await c.message.edit_text(
        await sub_text(c.from_user.id), reply_markup=kb.sub_kb(bool(_mtg_targets()))
    )
    await c.answer()


@dp.callback_query(F.data == "menu:mtgcheck")
async def cb_mtgcheck(c: CallbackQuery):
    if not _allowed(c.from_user.id):
        await c.answer(PRIVATE_TEXT, show_alert=True)
        return
    await c.answer()
    targets = _mtg_targets()
    if not targets:
        text = "Прокси для Telegram не настроен."
    else:
        lines = [
            "Прокси-ссылки только для Telegram. Открой первую; если не подключится, попробуй запасную."
        ]
        for label, host, port, domain in targets:
            link = await asyncio.to_thread(
                mtproxy.link, host, port, c.from_user.id, domain
            )
            lines.append(f"{label}:")
            lines.append(link)
        text = "\n\n".join(lines)
    await c.message.edit_text(text, reply_markup=kb.sub_kb(bool(targets)))


@dp.callback_query(F.data == "menu:devices")
async def cb_devices(c: CallbackQuery):
    if not _allowed(c.from_user.id):
        await c.answer(PRIVATE_TEXT, show_alert=True)
        return
    sub_id, _ = await asyncio.to_thread(subs.ensure_sub_id, c.from_user.id)
    rows = await db.recent_devices(sub_id)
    if not rows:
        text = "Пока не видно ни одного подключения. Открой ссылку подписки в приложении, и она появится здесь."
    else:
        lines = ["Последние подключения:"]
        for r in rows:
            ua = r["user_agent"] or "неизвестно"
            ts = time.strftime("%d.%m %H:%M", time.localtime(r["last_at"]))
            lines.append("%s\n%s, раз: %d" % (ts, ua[:60], r["hits"]))
        text = "\n\n".join(lines)
    await c.message.edit_text(text, reply_markup=kb.devices_kb())
    await c.answer()


@dp.callback_query(F.data == "adm:xuicheck")
async def cb_xuicheck(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    text = await asyncio.to_thread(xui_validate.report)
    await c.message.edit_text(text, reply_markup=kb.admin_kb())
    await c.answer()


@dp.callback_query(F.data == "menu:support")
async def cb_menu_support(c: CallbackQuery):
    await c.message.edit_text(
        "Напиши вопрос сюда. Можно текстом или файлом. Ответ придёт в этот же чат.",
        reply_markup=kb.support_kb(),
    )
    await c.answer()


@dp.callback_query(F.data == "menu:admin")
async def cb_menu_admin(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.message.edit_text("Админка:", reply_markup=kb.admin_kb())
    await c.answer()


@dp.message(Command("help"))
@dp.message(F.text == "Помощь")
async def cmd_help(m: Message):
    await _send_menu(m, TEXT_MENU)


@dp.message(F.text == "Получить VPN")
@dp.message(Command("vpn"))
async def cmd_vpn(m: Message):
    if not _allowed(m.from_user.id):
        await m.answer(PRIVATE_TEXT)
        return
    _, _, sub_id = await _ensure_sub(m.from_user.id)
    await m.answer(
        await sub_text(m.from_user.id, sub_id),
        reply_markup=kb.sub_kb(bool(_mtg_targets())),
    )
    try:
        buf = await asyncio.to_thread(sub_qr, m.from_user.id, sub_id)
        await m.answer_photo(
            BufferedInputFile(buf.read(), filename="sub.png"), caption="QR подписки"
        )
    except Exception as e:
        logger.warning("qr vpn: %s", e)


@dp.message(F.text == "Моя подписка")
@dp.message(Command("sub"))
async def cmd_sub(m: Message):
    if not _allowed(m.from_user.id):
        await m.answer(PRIVATE_TEXT)
        return
    _, _, sub_id = await _ensure_sub(m.from_user.id)
    await m.answer(
        await sub_text(m.from_user.id, sub_id),
        reply_markup=kb.sub_kb(bool(_mtg_targets())),
    )
    try:
        buf = await asyncio.to_thread(sub_qr, m.from_user.id, sub_id)
        await m.answer_photo(
            BufferedInputFile(buf.read(), filename="sub.png"), caption="QR подписки"
        )
    except Exception as e:
        logger.warning("qr sub: %s", e)


@dp.message(Command("support"))
@dp.message(F.text == "Поддержка")
async def cmd_support(m: Message):
    await m.answer(
        "Напиши вопрос сюда. Можно текстом или файлом. Ответ придёт в этот же чат.",
        reply_markup=kb.support_kb(),
    )


@dp.message(F.text == "Поддержать проект")
@dp.message(Command("donate"))
async def cmd_donate(m: Message):
    await m.answer("Выбери способ пожертвования:", reply_markup=kb.donate_methods_kb())


@dp.callback_query(F.data == "menu:donate")
async def cb_menu_donate(c: CallbackQuery):
    await c.message.edit_text(
        "Выбери способ пожертвования:", reply_markup=kb.donate_methods_kb()
    )
    await c.answer()


@dp.callback_query(F.data == "don:stars")
async def cb_don_stars_menu(c: CallbackQuery):
    await c.message.edit_text(
        "Сколько звёзд отправить:", reply_markup=kb.stars_amounts_kb()
    )
    await c.answer()


@dp.callback_query(F.data == "don:crypto")
async def cb_don_crypto_menu(c: CallbackQuery):
    await c.message.edit_text(
        f"Сколько {config.CRYPTOBOT_ASSET} отправить:",
        reply_markup=kb.crypto_amounts_kb(),
    )
    await c.answer()


@dp.callback_query(F.data == "don:stars:custom")
async def cb_don_stars_custom(c: CallbackQuery):
    await db.set_pending_donate(c.from_user.id, "stars")
    await c.message.edit_text(
        f"Пришли число звёзд одним сообщением. Минимум {config.STARS_MIN}."
    )
    await c.answer()


@dp.callback_query(F.data == "don:crypto:custom")
async def cb_don_crypto_custom(c: CallbackQuery):
    await db.set_pending_donate(c.from_user.id, "crypto")
    await c.message.edit_text(
        f"Пришли сумму в {config.CRYPTOBOT_ASSET} одним сообщением. Минимум {config.CRYPTO_MIN:g}."
    )
    await c.answer()


async def _donate_stars(tg_id, stars):
    await bot.send_invoice(
        chat_id=tg_id,
        title="Поддержка DanyVPN",
        description=f"Пожертвование {stars} звёзд на развитие проекта",
        payload=f"stars:{tg_id}:{stars}",
        currency="XTR",
        prices=[LabeledPrice(label=f"{stars} звёзд", amount=stars)],
    )


async def _donate_crypto(tg_id, amount):
    try:
        pay_url, inv_id = await cryptopay.create_invoice(tg_id, amount)
    except Exception as e:
        return None, str(e)
    await db.add_payment(tg_id, amount, "crypto", "pending", inv_id)
    return pay_url, None


@dp.callback_query(F.data.startswith("don:stars:"))
async def cb_don_stars(c: CallbackQuery):
    value = c.data.split(":", 2)[2]
    if value == "custom":
        await cb_don_stars_custom(c)
        return
    stars = _parse_number(value, config.STARS_MIN, config.STARS_MAX)
    await c.answer()
    if stars is None or int(stars) != stars:
        await c.message.edit_text("Некорректное число звёзд.")
        return
    try:
        await _donate_stars(c.from_user.id, int(stars))
    except Exception as e:
        await c.message.edit_text(f"Не удалось выставить счёт: {e}")


@dp.callback_query(F.data.startswith("don:crypto:"))
async def cb_don_crypto(c: CallbackQuery):
    value = c.data.split(":", 2)[2]
    if value == "custom":
        await cb_don_crypto_custom(c)
        return
    amount = _parse_number(value, config.CRYPTO_MIN, config.CRYPTO_MAX)
    await c.answer()
    if amount is None:
        await c.message.edit_text("Некорректная сумма.")
        return
    pay_url, err = await _donate_crypto(c.from_user.id, amount)
    if err:
        await c.message.edit_text(f"Ошибка крипты: {err}")
        return
    await c.message.edit_text(
        f"Счёт на {amount:g} {config.CRYPTOBOT_ASSET} создан.\n\nОплати по кнопке ниже, пожертвование зачислится автоматически.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Оплатить криптой", url=pay_url)]
            ]
        ),
    )


@dp.message(F.text == "Админка")
@dp.message(Command("admin"))
async def cmd_admin(m: Message):
    if not is_admin(m.from_user.id):
        await m.answer("Нет доступа.")
        return
    await m.answer("Админка:", reply_markup=kb.admin_kb())


@dp.message(Command("monitor"))
async def cmd_monitor(m: Message):
    if not is_admin(m.from_user.id):
        await m.answer("Нет доступа.")
        return
    _, text = await asyncio.to_thread(monitor.gather)
    await m.answer(text)


@dp.callback_query(F.data == "adm:monitor")
async def cb_monitor(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    _, text = await asyncio.to_thread(monitor.gather)
    await c.message.edit_text(text, reply_markup=kb.admin_kb())
    await c.answer()


@dp.callback_query(F.data == "adm:conn")
async def cb_conn(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    entries = await asyncio.to_thread(xui_clients.overview)
    rows = []
    for e in entries[:25]:
        rows.append(
            [
                InlineKeyboardButton(
                    text=e["label"][:60], callback_data="adm:cl:" + e["email"][:48]
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="Назад", callback_data="adm:menu")])
    text = "Подключения клиентов x-ui. Выбери клиента." if entries else "Клиентов нет."
    await c.message.edit_text(
        text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )
    await c.answer()


@dp.callback_query(F.data.startswith("adm:cl:"))
async def cb_client(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    email = c.data.split(":", 2)[2]
    entry = await asyncio.to_thread(xui_clients.find, email)
    if not entry:
        await c.answer("Клиент не найден", show_alert=True)
        return
    text = xui_clients.format_detail(entry)
    if len(text) > 4000:
        text = text[:4000] + "\n..."
    await c.message.edit_text(
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Назад", callback_data="adm:conn")]
            ]
        ),
    )
    await c.answer()


@dp.callback_query(F.data == "adm:stats")
async def cb_stats(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    users, stars, crypto, tickets = await db.stats()
    now = int(time.time())
    day = await db.count_users_since(now - 86400)
    week = await db.count_users_since(now - 7 * 86400)
    await c.message.edit_text(
        f"Юзеров: {users} (за сутки +{day}, за неделю +{week})\n"
        f"Звёзд получено: {stars:.0f}\n"
        f"Крипты получено: {crypto:g} {config.CRYPTOBOT_ASSET}\n"
        f"Открытых обращений: {tickets}",
        reply_markup=kb.admin_kb(),
    )
    await c.answer()


@dp.callback_query(F.data == "adm:menu")
async def cb_admin_menu(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    await c.message.edit_text("Админка:", reply_markup=kb.admin_kb())
    await c.answer()


@dp.callback_query(F.data == "adm:users")
async def cb_users(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    rows = await db.users_recent(20)
    if not rows:
        await c.message.edit_text("Юзеров нет.", reply_markup=kb.admin_kb())
        await c.answer()
        return
    lines = ["Последние %d:" % len(rows)]
    for r in rows:
        lines.append(
            "%d - %s"
            % (r["tg_id"], time.strftime("%d.%m.%Y", time.localtime(r["created_at"])))
        )
    await c.message.edit_text("\n".join(lines), reply_markup=kb.admin_kb())
    await c.answer()


@dp.callback_query(F.data == "adm:export")
async def cb_export(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    rows = await db.users_recent(100000)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["tg_id", "sub_url", "sub_given_at", "created_at"])
    for r in rows:
        writer.writerow([r["tg_id"], r["sub_url"], r["sub_given_at"], r["created_at"]])
    data = buf.getvalue().encode("utf-8")
    name = "users-%s.csv" % time.strftime("%Y%m%d-%H%M%S")
    await c.message.answer_document(
        BufferedInputFile(data, filename=name), caption="Юзеров: %d" % len(rows)
    )
    await c.answer()


_broadcast_waiting = set()
_broadcast_running = set()
_broadcast_tasks = set()
_addsub_waiting = set()


@dp.callback_query(F.data == "adm:broadcast")
async def cb_broadcast(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    _broadcast_waiting.add(c.from_user.id)
    await c.message.edit_text(
        "Пришли текст рассылки одним сообщением. Отмена: /cancel",
        reply_markup=kb.admin_kb(),
    )
    await c.answer()


@dp.callback_query(F.data == "adm:addsub")
async def cb_addsub(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    _addsub_waiting.add(c.from_user.id)
    await c.message.edit_text(
        "Пришли Telegram ID пользователя одним сообщением. Отмена: /cancel",
        reply_markup=kb.admin_kb(),
    )
    await c.answer()


async def _do_broadcast(text):
    users = await db.all_users()
    sent = 0
    failed = 0
    for tg_id in users:
        try:
            await bot.send_message(tg_id, text)
            sent += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
            try:
                await bot.send_message(tg_id, text)
                sent += 1
            except Exception:
                failed += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    return sent, failed


async def _broadcast_task(chat_id, text, admin_id):
    try:
        sent, failed = await _do_broadcast(text)
        await bot.send_message(
            chat_id, "Рассылка отправлена: %d, ошибок %d." % (sent, failed)
        )
    except Exception as e:
        logger.warning("broadcast: %s", e)
        with contextlib.suppress(Exception):
            await bot.send_message(chat_id, "Рассылка упала: %s" % e)
    finally:
        _broadcast_running.discard(admin_id)


@dp.callback_query(F.data == "adm:backup")
async def cb_backup(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return

    def _run_backup():
        import glob

        rc = subprocess.run(
            [config.BASE_DIR + "/.venv/bin/python", config.BASE_DIR + "/backup.py"],
            capture_output=True,
        )
        return rc, len(glob.glob(config.BASE_DIR + "/backups/*.db"))

    rc, count = await asyncio.to_thread(_run_backup)
    if rc.returncode == 0:
        await c.message.edit_text(
            "Бэкап сделан. Копий: %d" % count, reply_markup=kb.admin_kb()
        )
    else:
        await c.message.edit_text(
            "Бэкап упал: %s" % rc.stderr.decode()[:200], reply_markup=kb.admin_kb()
        )
    await c.answer()


RESTART_UNITS = {
    "xui": "x-ui",
    "caddy": "caddy",
    "sing-box": "sing-box",
    "cloudpub": "cloudpub",
    "awg": "awg-quick@awg0",
}


@dp.callback_query(F.data == "adm:restart")
async def cb_restart_menu(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    await c.message.edit_text("Перезапуск сервисов:", reply_markup=kb.restart_kb())
    await c.answer()


@dp.callback_query(F.data.startswith("adm:rs:"))
async def cb_restart(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    key = c.data.split(":")[2]
    unit = RESTART_UNITS.get(key)
    if not unit:
        await c.answer("Неизвестный сервис", show_alert=True)
        return
    rc = await asyncio.to_thread(
        subprocess.run, ["systemctl", "restart", unit], capture_output=True
    )
    if rc.returncode == 0:
        await c.answer("Перезапущен")
        await c.message.edit_text(
            "Сервис %s перезапущен." % unit, reply_markup=kb.restart_kb()
        )
    else:
        await c.answer("Ошибка", show_alert=True)
        await c.message.edit_text(
            "Ошибка: %s" % rc.stderr.decode()[:200], reply_markup=kb.restart_kb()
        )


@dp.callback_query(F.data == "adm:tickets")
async def cb_tickets(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer()
        return
    rows = await db.open_tickets()
    if not rows:
        await c.message.edit_text("Открытых обращений нет.", reply_markup=kb.admin_kb())
        await c.answer()
        return
    lines = [
        f"Открытых: {len(rows)}",
        "",
        "Ответь на пересланное сообщение юзера, ответ уйдёт ему.",
    ]
    for r in rows:
        lines.append(
            f"tg_{r['tg_id']} - {time.strftime('%d.%m.%Y %H:%M', time.localtime(r['last_at']))}"
        )
    await c.message.edit_text("\n".join(lines), reply_markup=kb.admin_kb())
    await c.answer()


@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    payload = q.invoice_payload or ""
    parts = payload.split(":")
    ok = False
    if len(parts) == 3 and parts[0] == "stars":
        try:
            stars = int(parts[2])
            ok = stars > 0 and stars == q.total_amount
        except ValueError:
            ok = False
    await q.answer(ok=ok, error_message=None if ok else "Некорректный счёт.")


async def _notify_admins(text):
    sent = False
    for admin in config.ADMIN_IDS:
        try:
            await bot.send_message(admin, text)
            sent = True
        except Exception as e:
            logger.warning("admin notification: %s", e)
    return sent


async def _fail_payment(payer, sp, reason):
    logger.warning("on_paid: %s", reason)
    await db.add_payment(
        payer, sp.total_amount, "stars", "failed", sp.provider_payment_charge_id
    )
    await _notify_admins(f"Сбой оплаты Stars: {reason}")


@dp.message(F.successful_payment)
async def on_paid(m: Message):
    sp = m.successful_payment
    payload = sp.invoice_payload or ""
    parts = payload.split(":")
    payer = m.from_user.id if m.from_user else 0
    if len(parts) != 3 or parts[0] != "stars":
        await _fail_payment(payer, sp, f"unexpected payload {payload!r}")
        return
    try:
        tg_id = int(parts[1])
        stars = int(parts[2])
    except ValueError:
        await _fail_payment(payer, sp, f"bad payload {payload!r}")
        return
    if stars != sp.total_amount:
        await _fail_payment(
            payer, sp, f"amount mismatch payload={payload} paid={sp.total_amount}"
        )
        return
    await db.add_payment(tg_id, stars, "stars", "paid", sp.provider_payment_charge_id)
    await bot.send_message(tg_id, f"Спасибо, пожертвование {stars} звёзд получено.")


async def _relay_to_admins(m: Message):
    header = f"Обращение от {m.from_user.full_name} (tg_{m.from_user.id})"
    for admin in config.ADMIN_IDS:
        try:
            head_msg = await bot.send_message(admin, header)
            await db.add_support(admin, head_msg.message_id, m.from_user.id)
            copied = await bot.copy_message(admin, m.from_user.id, m.message_id)
            await db.add_support(admin, copied.message_id, m.from_user.id)
        except Exception as e:
            logger.warning("relay to %s: %s", admin, e)


async def _handle_admin_reply(m: Message):
    reply = m.reply_to_message
    if not reply:
        return False
    row = await db.support_by_msg(m.chat.id, reply.message_id)
    if not row:
        return False
    try:
        await bot.copy_message(row["tg_id"], m.from_user.id, m.message_id)
    except Exception as e:
        logger.warning("support answer %s: %s", row["tg_id"], e)
        await m.answer("Не удалось отправить ответ: %s" % e)
        return True
    await db.mark_support_answered(row["admin_id"], row["msg_id"])
    await m.answer("Ответ отправлен.")
    return True


async def _handle_support_message(m: Message):
    if not _support_allowed(m.from_user.id):
        await m.answer("Слишком часто. Подожди немного.")
        return
    await _relay_to_admins(m)
    await m.answer("Сообщение отправлено в поддержку. Ответ придёт сюда.")


@dp.message(F.text)
async def on_text(m: Message):
    if m.from_user is None:
        return

    pending = await db.pop_pending_donate(m.from_user.id)
    if pending:
        kind = pending.get("kind", "stars")
        if kind == "stars":
            stars = _parse_number(m.text, config.STARS_MIN, config.STARS_MAX)
            if stars is None or int(stars) != stars:
                await db.set_pending_donate(m.from_user.id, kind)
                await m.answer(f"Нужно целое число звёзд, минимум {config.STARS_MIN}.")
                return
            try:
                await _donate_stars(m.from_user.id, int(stars))
            except Exception as e:
                await m.answer(f"Не удалось выставить счёт: {e}")
            return
        amount = _parse_number(m.text, config.CRYPTO_MIN, config.CRYPTO_MAX)
        if amount is None:
            await db.set_pending_donate(m.from_user.id, kind)
            await m.answer(
                f"Нужна сумма в {config.CRYPTOBOT_ASSET}, минимум {config.CRYPTO_MIN:g}."
            )
            return
        pay_url, err = await _donate_crypto(m.from_user.id, amount)
        if err:
            await m.answer(f"Ошибка крипты: {err}")
            return
        await m.answer(
            f"Счёт на {amount:g} {config.CRYPTOBOT_ASSET} создан.\n\nОплати по кнопке ниже, пожертвование зачислится автоматически.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Оплатить криптой", url=pay_url)]
                ]
            ),
        )
        return

    if is_admin(m.from_user.id):
        if m.from_user.id in _addsub_waiting:
            _addsub_waiting.discard(m.from_user.id)
            if m.text.strip().lower() in ("/cancel", "отмена", "cancel"):
                await m.answer("Отменено.", reply_markup=kb.admin_kb())
                return
            raw = m.text.strip().replace(" ", "")
            try:
                tg_id = int(raw)
            except ValueError:
                tg_id = 0
            if tg_id <= 0:
                await m.answer(
                    "Нужен числовой Telegram ID.", reply_markup=kb.admin_kb()
                )
                return
            sub_id, created = await asyncio.to_thread(subs.ensure_sub_id, tg_id, True)
            if not sub_id:
                await m.answer(
                    "Не удалось создать подписку.", reply_markup=kb.admin_kb()
                )
                return
            url = "%s/s/%s" % (config.SUB_BASE_URL, sub_id)
            status = "создана" if created else "уже есть"
            await m.answer(
                "Подписка %s для tg_%d\n%s" % (status, tg_id, url),
                reply_markup=kb.admin_kb(),
            )
            return
        if m.from_user.id in _broadcast_waiting:
            _broadcast_waiting.discard(m.from_user.id)
            if m.text.strip().lower() in ("/cancel", "отмена", "cancel"):
                await m.answer("Рассылка отменена.", reply_markup=kb.admin_kb())
                return
            if m.from_user.id in _broadcast_running:
                await m.answer("Рассылка уже идёт.", reply_markup=kb.admin_kb())
                return
            _broadcast_running.add(m.from_user.id)
            task = asyncio.create_task(
                _broadcast_task(m.chat.id, m.text, m.from_user.id)
            )
            _broadcast_tasks.add(task)
            task.add_done_callback(_broadcast_tasks.discard)
            await m.answer("Рассылка запущена.", reply_markup=kb.admin_kb())
            return
        if await _handle_admin_reply(m):
            return

    await _handle_support_message(m)


@dp.message(F.content_type.in_(SUPPORT_CONTENT))
async def on_media(m: Message):
    if m.from_user is None:
        return
    if is_admin(m.from_user.id) and await _handle_admin_reply(m):
        return
    await _handle_support_message(m)


async def crypto_loop():
    while True:
        try:
            rows = await db.pending_crypto_payments(max_age=7200)
            if rows:
                ids = [r["external_id"] for r in rows if r["external_id"]]
                paid = await cryptopay.get_paid(ids)
                paid_ids = {str(i["invoice_id"]) for i in paid}
                for r in rows:
                    if str(r["external_id"]) in paid_ids:
                        try:
                            await db.mark_paid(r["id"])
                            await bot.send_message(
                                r["tg_id"],
                                f"Спасибо, пожертвование {r['amount']} {config.CRYPTOBOT_ASSET} получено.",
                            )
                        except Exception as e:
                            logger.warning("crypto notify %s: %s", r["id"], e)
        except Exception as e:
            logger.warning("crypto loop: %s", e)
        await asyncio.sleep(30)


async def monitor_loop():
    alerts = monitor.load_alerts()
    if not monitor.load_state():
        state, _ = await asyncio.to_thread(monitor.gather)
        monitor.save_state(state)
        alerts, _, _ = monitor.alerts_update(alerts, state)
        monitor.save_alerts(alerts)
        await asyncio.sleep(300)
    last_cleanup = 0.0
    while True:
        try:
            now = time.time()
            if now - last_cleanup >= 86400:
                deleted = await db.cleanup_sub_hits(30)
                last_cleanup = now
                if deleted:
                    logger.info("sub_hits cleaned: %d", deleted)
            state, _ = await asyncio.to_thread(monitor.gather)
            alerts, failed, recovered = monitor.alerts_update(alerts, state)
            if failed or recovered:
                lines = []
                if failed:
                    lines.append(
                        "Проблемы:\n" + "\n".join(monitor.label_of(k) for k in failed)
                    )
                if recovered:
                    lines.append(
                        "Восстановлено:\n"
                        + "\n".join(monitor.label_of(k) for k in recovered)
                    )
                text = "DanyVPN\n\n" + "\n\n".join(lines)
                sent = await _notify_admins(text)
                if not sent:
                    active = set(alerts["active"])
                    active.difference_update(failed)
                    active.update(recovered)
                    alerts["active"] = sorted(active)
                logger.warning("monitor: %s", text.replace("\n", " | ")[:400])
            monitor.save_alerts(alerts)
            monitor.save_state(state)
        except Exception as e:
            logger.warning("monitor loop: %s", e)
        await asyncio.sleep(300)


async def main():
    config.validate()
    await db.init()
    problems = await asyncio.to_thread(xui_validate.validate)
    if problems:
        await _notify_admins(
            "x-ui конфиг: проблемы\n" + "\n".join("- " + p for p in problems)
        )
    tasks = [asyncio.create_task(crypto_loop()), asyncio.create_task(monitor_loop())]
    await bot.set_my_commands(BOT_COMMANDS)
    await bot.delete_webhook(drop_pending_updates=False)
    try:
        await dp.start_polling(bot)
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await t


if __name__ == "__main__":
    asyncio.run(main())
