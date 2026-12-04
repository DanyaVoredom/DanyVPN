# DanyVPN

Телеграм-бот и инфраструктура бесплатного VPN.

## Бот

Расположение: /opt/DanyVPN
Сервис: systemd danyvpn.service, запуск /opt/DanyVPN/.venv/bin/python /opt/DanyVPN/bot.py

Функции:

- выдача бесплатной подписки при первом запуске (ссылка одинакова для всех)
- донаты в валюте: Telegram Stars количеством звёзд, CryptoBot суммой в USDT, пресеты и своя сумма
- поддержка: сообщения юзера пересылаются админам, ответ реплаем уходит юзеру
- фоновые задачи: проверка крипто-платежей, мониторинг сервисов с алертами

Админка: мониторинг, статистика с динамикой за сутки и неделю, список юзеров, экспорт юзеров в CSV, рассылка, обращения, бэкап баз, перезапуск сервисов.

## Конфиг

Все настройки в /opt/DanyVPN/.env, шаблон в .env.example.
Ключевые переменные: BOT_TOKEN, ADMIN_IDS, FREE_SUB_URL, SITE_URL, STARS_PRESETS, STARS_MIN, STARS_MAX, CRYPTO_PRESETS, CRYPTO_MIN, CRYPTO_MAX, CRYPTOBOT_ASSET, CRYPTOBOT_TOKEN.
Приватный режим включен по умолчанию: бот и /s/ отвечают только ID из PRIVATE_IDS (по умолчанию это ADMIN_IDS) и почтам из PRIVATE_EMAILS. PRIVATE_MODE=0 возвращает публичный доступ.

## Тесты

cd /opt/DanyVPN && .venv/bin/python -m unittest tests
CI: .woodpecker.yml, python 3.12, установка requirements.txt и полный прогон tests.

## Доступ к панели x-ui

Панели слушают только 127.0.0.1. Доступ через SSH-туннель:
ssh -L 33354:127.0.0.1:33354 root@37.114.46.113
ssh -L 2053:127.0.0.1:2053 root@185.105.117.230

## Бэкапы

backup.py копирует базы danyvpn.db и x-ui.db в /opt/DanyVPN/backups, хранит 14 последних.
Таймер: danyvpn-backup.timer, ежедневно.
Если задан BACKUP_REMOTE вида root@host:/path, архив дополнительно копируется по scp.
BACKUP_SSH_KEY задаёт ключ, BACKUP_GPG_RECIPIENT включает шифрование архива через gpg.

## Связанные сервисы

- x-ui: панель и xray. TCP 2088 vless ws (за Caddy 443), 2094 vless reality, 2095 vless flow surface (за RU relay)
- sing-box: hysteria2 udp 2097, tuic udp 2096, конфиг /etc/sing-box
- RU 185.105.117.230: TCP 2101 vless ws /ru (localhost), 2102 vless reality, relay 4443 vless, 4445 vless flow, 4447 reality, 4448 telegram, hysteria2 udp 2111 и tuic udp 2112, сервис danyvpn-ru-reality
- mtprotoproxy: MTProto прокси для Telegram, tcp 8443, /opt/mtprotoproxy
- unbound: обычный DNS 37.114.46.113:53, DoT dns.37.114.46.113.sslip.io:853, DoH https://dns.37.114.46.113.sslip.io/dns-query, апстримы Cloudflare с фоллбеком на Google и Яндекс, конфиг /etc/unbound/unbound.conf.d/DanyVPN.conf, сертификат копируется из Caddy через unbound-cert.path
- caddy: :443 TLS терминация для 2088 и подписки /s/, конфиг /etc/caddy/Caddyfile
- danyvpn-web: Flask/gunicorn на 127.0.0.1:2087, отдаёт подписки и сайт
- TLS для VPN-профилей: напрямую game.37.114.46.113.sslip.io:443, Caddy с сертификатом Let's Encrypt, без quick tunnel
- cloudpub: https://danyvpn.cloudpub.ru, туннель на 127.0.0.1:2087
- мониторинг в боте: /monitor или кнопка Мониторинг в админке

## Ветки

dev - рабочая, prod - стабильная.

## Персональные подписки

Flask-фронт на 127.0.0.1:2087 (systemd danyvpn-web.service, gunicorn).
Caddy на 443 обслуживает 2089/2090/2092/2093 и чужие домены. Публичный адрес: https://danyvpn.cloudpub.ru

Эндпоинты:

- /s/<sub_id> — персональная подписка: Happ JSON или base64-список
- ?format=json — принудительно Happ JSON
- /sub, /game, /s/<sub_id>/clash, /s/<sub_id>/mihomo — 410, Clash не поддерживается
- /healthz

Подписка собирается только из своих серверов: DE 37.114.46.113 и RU 185.105.117.230.
Внешние пулы конфигов не используются.
Профили: 9 записей (5 DE через RU, 4 RU); Happ получает 3 leastPing-группы.
Генерация ссылок: links.py, тянет inbounds и клиентов из /etc/x-ui/x-ui.db, sing-box для hysteria2.
Старые VMess, Trojan и XHTTP удалены из выдачи и с серверов.
Перегенерация /sub: gen_sub.py по таймеру danyvpn-subgen.timer (раз в час).

Бот создаёт клиента в x-ui по tg_id через subs.py, выдаёт ссылку /s/<sub_id>.
