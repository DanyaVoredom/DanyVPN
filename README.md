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

## Тесты

cd /opt/DanyVPN && .venv/bin/python -m unittest tests

## Бэкапы

backup.py копирует базы danyvpn.db и x-ui.db в /opt/DanyVPN/backups, хранит 14 последних.
Таймер: danyvpn-backup.timer, ежедневно.

## Связанные сервисы

- x-ui: панель и xray. TCP 2053 vmess ws, 2088 vless ws, 2091 vless xhttp, 2094 vless reality, 2089 vless ws, 2090 vless xhttp, 2092 trojan ws, 2101 игровой ws (за Caddy 443)
- sing-box: hysteria2 udp 2097 (игровой), 2098, tuic v5 udp 2095, конфиг /etc/sing-box
- RU 185.105.117.230: VLESS WS TLS 2101 напрямую и 443 через Caddy (vpn.yukino.my, path /ru), игровой 2102 через Caddy (path /g2), hysteria2 udp 2097-2099 и игровой 2111, сервис danyvpn-ru-reality
- mtprotoproxy: MTProto прокси для Telegram, tcp 8443, /opt/mtprotoproxy
- unbound: обычный DNS 37.114.46.113:53, DoT dns.37.114.46.113.sslip.io:853, DoH https://dns.37.114.46.113.sslip.io/dns-query, апстримы Cloudflare с фоллбеком на Google и Яндекс, конфиг /etc/unbound/unbound.conf.d/DanyVPN.conf, сертификат копируется из Caddy через unbound-cert.path
- caddy: :443 TLS терминация для 2053/2088/2089/2090/2091/2092/2101, конфиг /etc/caddy/Caddyfile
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
- /sub, /sub.txt — общая подписка
- /game, /game.txt — только игровые серверы
- /s/<sub_id> — персональная подписка (только inbound, куда привязан клиент)
- /s/<sub_id>/clash, /s/<sub_id>/mihomo — Clash-подписка с группами Авто, Авто белые списки, Авто черные списки, Авто игровые (url-test)
- Clash-клиенты получают Clash-подписку по основному адресу автоматически
- /s/<sub_id>/json, /s/<sub_id>/happ — JSON-подписка Happ с теми же группами Авто (leastPing)
- Happ получает JSON-подписку по основному адресу автоматически
- /s/<sub_id>/game — персональная игровая
- /healthz

Подписка собирается только из своих серверов: DE 37.114.46.113 и RU 185.105.117.230.
Внешние пулы конфигов не используются.
Генерация ссылок: links.py, тянет inbounds и клиентов из /etc/x-ui/x-ui.db, sing-box для hysteria2.
Ключи VLESS Encryption (2088, 2091) в vlessenc.json, обновляются автоматически через xray vlessenc.
Перегенерация /sub: gen_sub.py по таймеру danyvpn-subgen.timer (раз в час).

Бот создаёт клиента в x-ui по tg_id через subs.py, выдаёт ссылку /s/<sub_id>.
