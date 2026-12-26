#!/usr/bin/env python3
"""Находит основные бизнес-сигналы и печатает сводку для Telegram."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from telegram_bot import send_to_subscribers


# Пороговые значения можно менять под правила конкретного магазина.
AD_SHARE_LIMIT = 0.15  # Реклама выше 15% выручки требует проверки.
STOCK_DAYS_LIMIT = 7  # Остаток меньше семи дней средних продаж — риск дефицита.
ORDERS_DROP_LIMIT = 0.20  # Падение заказов на 20% и более — повод проверить товар.
MIN_PREVIOUS_ORDERS = 5  # Игнорируем процентное падение с очень маленькой базы.

# Имена столбцов соответствуют русскому CSV, который создан для этого задания.
DATE_COLUMN = "ДАТА"
SKU_COLUMN = "SKU"
NAME_COLUMN = "НАЗВАНИЕ"
ORDERS_COLUMN = "ЗАКАЗЫ"
REVENUE_COLUMN = "ВЫРУЧКА"
ADS_COLUMN = "РЕКЛАМА"
STOCK_COLUMN = "ОСТАТОК"


def load_rows(csv_path: Path) -> list[dict[str, str]]:
    """Читает CSV с русскими заголовками и проверяет нужные поля."""
    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        required_columns = {
            DATE_COLUMN,
            SKU_COLUMN,
            NAME_COLUMN,
            ORDERS_COLUMN,
            REVENUE_COLUMN,
            ADS_COLUMN,
            STOCK_COLUMN,
        }
        missing_columns = required_columns - set(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"В CSV не найдены столбцы: {missing}")

        rows = list(reader)

    if not rows:
        raise ValueError("В CSV нет строк с данными.")
    return rows


def as_number(row: dict[str, str], column: str, line_number: int) -> int:
    """Преобразует значение столбца в целое число и даёт понятную ошибку."""
    try:
        return int(row[column].strip())
    except (ValueError, AttributeError):
        raise ValueError(
            f"В строке {line_number} в столбце «{column}» ожидалось целое число."
        ) from None


def build_telegram_summary(rows: list[dict[str, str]]) -> str:
    """Группирует строки по товарам, проверяет правила и собирает текст сообщения."""
    products = defaultdict(list)
    for row in rows:
        products[row[SKU_COLUMN]].append(row)

    messages = []
    all_dates = sorted({row[DATE_COLUMN] for row in rows})

    # Проверяем каждый товар по окну данных: реклама, запас и изменение заказов.
    for sku, product_rows in sorted(products.items()):
        product_rows.sort(key=lambda row: row[DATE_COLUMN])
        name = product_rows[-1][NAME_COLUMN]
        orders = [as_number(row, ORDERS_COLUMN, index) for index, row in enumerate(product_rows, 2)]
        revenue = sum(
            as_number(row, REVENUE_COLUMN, index)
            for index, row in enumerate(product_rows, 2)
        )
        ad_spend = sum(
            as_number(row, ADS_COLUMN, index)
            for index, row in enumerate(product_rows, 2)
        )
        latest_stock = as_number(product_rows[-1], STOCK_COLUMN, len(product_rows) + 1)
        avg_daily_orders = sum(orders) / len(orders)
        signals = []

        # Доля рекламы считается как сумма рекламных затрат / сумма выручки за период.
        if revenue > 0:
            ad_share = ad_spend / revenue
            if ad_share > AD_SHARE_LIMIT:
                ad_spend_text = f"{ad_spend:,}".replace(",", " ")
                revenue_text = f"{revenue:,}".replace(",", " ")
                signals.append(
                    f"🔸 Доля рекламы — {ad_share:.0%} за период: "
                    f"расходы {ad_spend_text} ₽ / выручка {revenue_text} ₽. "
                    f"На каждые 100 ₽ выручки приходится около {ad_share * 100:.0f} ₽ рекламы; "
                    f"сигнал срабатывает выше {AD_SHARE_LIMIT:.0%}. "
                    "Это не показатель прибыли сам по себе. Проверьте кампании и поисковые "
                    "запросы по товару; сравните рекламные заказы и расходы с маржой, "
                    "затем скорректируйте ставки или отключите неэффективные запросы."
                )

        # Оценка дней запаса: последний остаток делим на среднее число заказов в день.
        if avg_daily_orders > 0:
            stock_days = latest_stock / avg_daily_orders
            if stock_days < STOCK_DAYS_LIMIT:
                signals.append(
                    f"📦 Остаток примерно на {stock_days:.1f} дн. "
                    f"(порог {STOCK_DAYS_LIMIT} дн.). Проверьте срок и объём пополнения."
                )

        # Сравниваем последний день с предыдущим, только если есть хотя бы два дня.
        if len(orders) >= 2 and orders[-2] >= MIN_PREVIOUS_ORDERS:
            drop = (orders[-2] - orders[-1]) / orders[-2]
            if drop >= ORDERS_DROP_LIMIT:
                signals.append(
                    f"📉 Заказы снизились на {drop:.0%} за последний день "
                    f"({orders[-2]} → {orders[-1]}). Проверьте цену, карточку и наличие."
                )

        # Добавляем товар в сводку, только если сработало хотя бы одно правило.
        if signals:
            messages.append(f"• {name} ({sku})\n  " + "\n  ".join(signals))

    # Заголовок показывает период, а пустая сводка тоже остаётся понятной менеджеру.
    date_range = f"{all_dates[0]} — {all_dates[-1]}" if all_dates else "период не указан"
    header = f"Утренняя сводка по товарам\nПериод: {date_range}"
    if not messages:
        return f"{header}\n\nСигналов по заданным порогам нет."
    return f"{header}\n\nТребуют внимания:\n" + "\n\n".join(messages)


def main() -> None:
    # Принимаем путь к CSV; текст сводки выводится в консоль и его можно отправить боту.
    parser = argparse.ArgumentParser(
        description="Сформировать Telegram-сводку по продажам, рекламе и остаткам."
    )
    parser.add_argument("csv_file", type=Path, help="Путь к CSV-файлу")
    parser.add_argument(
        "--send",
        action="store_true",
        help="Отправить сводку подписчикам Telegram",
    )
    args = parser.parse_args()

    try:
        summary = build_telegram_summary(load_rows(args.csv_file))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Ошибка: {error}\n")

    print(summary)

    # По флагу --send передаём готовую сводку в Telegram через настроенного бота.
    if args.send:
        try:
            count = send_to_subscribers(summary)
        except (OSError, RuntimeError) as error:
            parser.exit(1, f"Ошибка отправки: {error}\n")
        print(f"Отправлено подписчикам: {count}")


# Эта проверка позволяет импортировать функции из файла без запуска CLI-команды.
if __name__ == "__main__":
    main()
