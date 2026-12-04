from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

import config


def _grid(items, prefix):
    rows = []
    row = []
    for item in items:
        row.append(InlineKeyboardButton(text=str(item), callback_data=f"{prefix}:{item}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


def donate_methods_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Telegram Stars", callback_data="don:stars")],
            [InlineKeyboardButton(text="Крипта (CryptoBot)", callback_data="don:crypto")],
            [InlineKeyboardButton(text="Назад", callback_data="menu:start")],
        ]
    )


def stars_amounts_kb():
    rows = _grid(config.STARS_PRESETS, "don:stars")
    rows.append([InlineKeyboardButton(text="Другая сумма", callback_data="don:stars:custom")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:donate")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def crypto_amounts_kb():
    rows = _grid(config.CRYPTO_PRESETS, "don:crypto")
    rows.append([InlineKeyboardButton(text="Другая сумма", callback_data="don:crypto:custom")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:donate")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sub_kb(has_mtg=False):
    rows = [
        [InlineKeyboardButton(text="Инструкции и приложения", url=config.SITE_URL)],
    ]
    if has_mtg:
        rows.append([InlineKeyboardButton(text="Прокси Telegram", callback_data="menu:mtgcheck")])
    rows.append([InlineKeyboardButton(text="Мои устройства", callback_data="menu:devices")])
    rows.append([InlineKeyboardButton(text="Поддержать проект", callback_data="menu:donate")])
    rows.append([InlineKeyboardButton(text="Назад", callback_data="menu:start")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def devices_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Обновить", callback_data="menu:devices")],
            [InlineKeyboardButton(text="Назад", callback_data="menu:vpn")],
        ]
    )


def support_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Назад", callback_data="menu:start")],
        ]
    )


def private_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Написать @DanyaVoredom", url="https://t.me/DanyaVoredom")],
            [InlineKeyboardButton(text="Поддержка", callback_data="menu:support")],
        ]
    )


def start_kb(is_admin_user=False):
    rows = [
        [InlineKeyboardButton(text="Получить VPN", callback_data="menu:vpn")],
        [InlineKeyboardButton(text="Поддержать проект", callback_data="menu:donate")],
        [InlineKeyboardButton(text="Поддержка", callback_data="menu:support")],
        [InlineKeyboardButton(text="Открыть сайт", url=config.SITE_URL)],
    ]
    if is_admin_user:
        rows.append([InlineKeyboardButton(text="Админка", callback_data="menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Мониторинг", callback_data="adm:monitor")],
            [InlineKeyboardButton(text="Подключения", callback_data="adm:conn")],
            [InlineKeyboardButton(text="Статистика", callback_data="adm:stats")],
            [InlineKeyboardButton(text="Добавить подписку", callback_data="adm:addsub")],
            [InlineKeyboardButton(text="Юзеры", callback_data="adm:users")],
            [InlineKeyboardButton(text="Экспорт юзеров", callback_data="adm:export")],
            [InlineKeyboardButton(text="Рассылка", callback_data="adm:broadcast")],
            [InlineKeyboardButton(text="Обращения", callback_data="adm:tickets")],
            [InlineKeyboardButton(text="Бэкап", callback_data="adm:backup")],
            [InlineKeyboardButton(text="Проверка x-ui", callback_data="adm:xuicheck")],
            [InlineKeyboardButton(text="Перезапуск сервисов", callback_data="adm:restart")],
            [InlineKeyboardButton(text="Назад", callback_data="menu:start")],
        ]
    )


def restart_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="x-ui", callback_data="adm:rs:xui"),
                InlineKeyboardButton(text="Caddy", callback_data="adm:rs:caddy"),
            ],
            [
                InlineKeyboardButton(text="Hysteria2", callback_data="adm:rs:sing-box"),
                InlineKeyboardButton(text="CloudPub", callback_data="adm:rs:cloudpub"),
            ],
            [InlineKeyboardButton(text="AmneziaWG", callback_data="adm:rs:awg")],
            [InlineKeyboardButton(text="Назад", callback_data="adm:menu")],
        ]
    )
