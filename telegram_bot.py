#!/usr/bin/env python3
"""Принимает команды /start и /stop, чтобы пользователь подписался на уведомления."""

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from generate_demo_data import generate_random_csv


# Читаем локальный .env без внешних библиотек; переменные процесса имеют приоритет.
ENV_FILE = Path(__file__).with_name(".env")
if ENV_FILE.exists():
    for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))

# Токен берётся из окружения или .env и не хранится в исходниках проекта.
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
SUBSCRIBERS_FILE = Path(__file__).with_name("telegram_subscribers.json")
CSV_FILE = Path(__file__).with_name("sales_ads_stock.csv")
MAIN_KEYBOARD = {
    "inline_keyboard": [
        [
            {"text": "📰 Сводка и сигналы", "callback_data": "summary"},
            {"text": "📊 Графики", "callback_data": "charts"},
        ],
        [
            {"text": "🔔 Подписаться", "callback_data": "start"},
            {"text": "🔕 Отписаться", "callback_data": "stop"},
        ],
        [{"text": "ℹ️ Помощь", "callback_data": "help"}],
    ]
}
MAX_MESSAGE_LENGTH = 3500


def api_request(method: str, payload: dict) -> dict:
    """Выполняет запрос к Telegram Bot API и возвращает JSON-ответ."""
    if not BOT_TOKEN:
        raise RuntimeError("Задайте переменную окружения TELEGRAM_BOT_TOKEN.")

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        # Отделяем ошибку конфигурации API от временного сбоя сети.
        try:
            details = json.loads(error.read().decode("utf-8")).get("description", "")
        except (UnicodeDecodeError, json.JSONDecodeError):
            details = ""
        detail_text = f" Подробности: {details}" if details else ""
        raise RuntimeError(
            f"Telegram API вернул HTTP {error.code} для метода {method}.{detail_text}"
        ) from None
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API отклонил запрос метода {method}.")
    return result


def load_subscribers() -> dict[str, dict]:
    """Загружает зарегистрированные чаты; при первом запуске создаёт пустой список."""
    if not SUBSCRIBERS_FILE.exists():
        return {}
    with SUBSCRIBERS_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_subscribers(subscribers: dict[str, dict]) -> None:
    """Сохраняет chat_id и имя пользователя локально, не сохраняя токен."""
    with SUBSCRIBERS_FILE.open("w", encoding="utf-8") as file:
        json.dump(subscribers, file, ensure_ascii=False, indent=2)
        file.write("\n")


def _split_message(text: str) -> list[str]:
    """Делит длинный текст на части с запасом до лимита Telegram."""
    chunks = []
    remaining = text.strip()
    while len(remaining) > MAX_MESSAGE_LENGTH:
        split_at = max(
            remaining.rfind("\n\n", 0, MAX_MESSAGE_LENGTH),
            remaining.rfind("\n", 0, MAX_MESSAGE_LENGTH),
            remaining.rfind(" ", 0, MAX_MESSAGE_LENGTH),
        )
        if split_at <= 0:
            split_at = MAX_MESSAGE_LENGTH
        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def send_message(chat_id: int | str, text: str, with_keyboard: bool = True) -> None:
    """Отправляет текст частями и при необходимости прикрепляет кнопки."""
    chunks = _split_message(text)
    for index, chunk in enumerate(chunks):
        payload = {"chat_id": chat_id, "text": chunk}
        if with_keyboard and index == len(chunks) - 1:
            payload["reply_markup"] = MAIN_KEYBOARD
        api_request("sendMessage", payload)


def send_photo(chat_id: int | str, filename: str, caption: str, image: bytes) -> None:
    """Загружает PNG-график в чат методом Telegram sendPhoto."""
    boundary = "----BotChart" + os.urandom(12).hex()
    boundary_bytes = boundary.encode("ascii")
    body = bytearray()

    for field_name, value in (("chat_id", str(chat_id)), ("caption", caption)):
        body.extend(b"--" + boundary_bytes + b"\r\n")
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"\r\n\r\n'.encode(
                "utf-8"
            )
        )
        body.extend(value.encode("utf-8") + b"\r\n")

    body.extend(b"--" + boundary_bytes + b"\r\n")
    body.extend(
        f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'.encode(
            "ascii"
        )
    )
    body.extend(b"Content-Type: image/png\r\n\r\n")
    body.extend(image + b"\r\n--" + boundary_bytes + b"--\r\n")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"Telegram API вернул HTTP {error.code} для метода sendPhoto."
        ) from None
    if not result.get("ok"):
        raise RuntimeError("Telegram API отклонил отправку графика.")


def send_charts(chat_id: int | str, rows: list[dict[str, str]]) -> None:
    """Отправляет графики, пояснение и клавиатуру последним сообщением."""
    from generate_charts import create_signal_charts

    for filename, caption, image in create_signal_charts(rows):
        send_photo(chat_id, filename, caption, image)
    explanation = (
        "Как читать графики:\n"
        "• Реклама: значение — рекламные расходы / выручка за весь период. "
        "Пунктир — порог 15%; красный столбец выше порога.\n"
        "• Остаток: примерное число дней продаж, на которое хватит товара. "
        "Пунктир — 7 дней; красный столбец ниже порога.\n"
        "• Заказы: синий столбец — предыдущий день, оранжевый — последний. "
        "Красный последний столбец означает падение заказов не менее чем на 20%.\n"
        "Кнопки команд находятся под этим сообщением."
    )
    send_message(chat_id, explanation, with_keyboard=True)


def send_to_subscribers(text: str) -> int:
    """Отправляет сводку всем чатам, подписанным командой /start."""
    subscribers = load_subscribers()
    if not subscribers:
        raise RuntimeError(
            "Нет подписчиков. Запустите бота и отправьте ему /start в Telegram."
        )

    for chat_id in subscribers:
        send_message(chat_id, text)
    return len(subscribers)


def handle_update(update: dict, subscribers: dict[str, dict]) -> None:
    """Обрабатывает текстовые команды и нажатия кнопок в личном чате."""
    callback = update.get("callback_query")
    if callback:
        try:
            api_request(
                "answerCallbackQuery",
                {"callback_query_id": callback["id"]},
            )
        except RuntimeError as error:
            # Просроченный callback не должен мешать выполнить выбранную команду.
            if "query is too old" not in str(error) and "query ID is invalid" not in str(error):
                raise
        message = callback.get("message", {})
        user = callback.get("from", {})
        command = {
            "summary": "/summary",
            "charts": "/charts",
            "start": "/start",
            "stop": "/stop",
            "help": "/help",
        }.get(callback.get("data"), "")
    else:
        message = update.get("message", {})
        user = message.get("from", {})
        text = (message.get("text") or "").strip()
        if not text.startswith("/"):
            return
        command = text.split(maxsplit=1)[0].split("@", 1)[0].casefold()

    chat = message.get("chat", {})
    if chat.get("type") != "private":
        return

    chat_id = str(chat["id"])
    username = (user.get("username") or "").lstrip("@").casefold()

    if command == "/summary":
        # Отправляем только текстовые сигналы; графики запрашиваются отдельно.
        try:
            from generate_signals import build_telegram_summary, load_rows

            rows = load_rows(CSV_FILE)
            summary = build_telegram_summary(rows)
        except (OSError, ValueError):
            send_message(chat_id, "Не удалось прочитать данные для сводки. Проверьте CSV-файл.")
            return
        send_message(chat_id, summary)
    elif command == "/charts":
        # По отдельной команде отправляем только графики и пояснение к ним.
        try:
            from generate_signals import load_rows

            rows = load_rows(CSV_FILE)
            send_charts(chat_id, rows)
        except (ImportError, OSError, ValueError):
            send_message(chat_id, "Не удалось построить графики. Проверьте CSV и установку зависимостей.")
    elif command == "/start":
        # Любой пользователь может подписаться на последующие рассылки.
        subscribers[chat_id] = {"username": username}
        save_subscribers(subscribers)
        send_message(chat_id, "Готово! Этот чат подписан на сводки по товарам.")
    elif command == "/stop":
        subscribers.pop(chat_id, None)
        save_subscribers(subscribers)
        send_message(chat_id, "Уведомления отключены.")
    elif command == "/help":
        send_message(
            chat_id,
            "Команды: /summary — текстовые сигналы; /charts — графики; "
            "/start — подписаться на рассылки; /stop — отписаться.",
        )


def main() -> None:
    """Запускает long polling и ждёт команды от пользователя Telegram."""
    if not BOT_TOKEN:
        raise SystemExit("Сначала задайте переменную окружения TELEGRAM_BOT_TOKEN.")

    # При каждом запуске обновляем CSV случайными данными за последние три дня.
    try:
        row_count = generate_random_csv(CSV_FILE)
    except OSError as error:
        raise SystemExit(f"Не удалось создать CSV с демо-данными: {error}") from error
    print(f"Создан новый CSV: {row_count} строк.")

    subscribers = load_subscribers()
    offset = None
    print("Бот запущен. Ожидаю команды Telegram; остановка — Ctrl+C.")
    while True:
        payload = {
            "timeout": 30,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        try:
            updates = api_request("getUpdates", payload).get("result", [])
            for update in updates:
                offset = update["update_id"] + 1
                handle_update(update, subscribers)
        except (urllib.error.URLError, TimeoutError, OSError):
            # Не выводим текст сетевой ошибки: он может содержать URL с токеном бота.
            print("Не удалось связаться с Telegram; повтор через 5 секунд.")
            time.sleep(5)


if __name__ == "__main__":
    main()
