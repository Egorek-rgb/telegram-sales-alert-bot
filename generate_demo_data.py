#!/usr/bin/env python3
"""Создаёт новый случайный CSV с данными магазина за последние три дня."""

import csv
import random
from datetime import date, timedelta
from pathlib import Path


# Для каждого товара заданы примерная дневная частота заказов и диапазон цены.
PRODUCTS = [
    ("LAMP-01", "Настольная лампа", 8, 20, 650, 1400),
    ("MUG-12", "Керамическая кружка", 10, 28, 250, 650),
    ("TOWEL-03", "Банное полотенце", 25, 70, 150, 450),
    ("PLATE-07", "Обеденная тарелка", 8, 26, 300, 700),
    ("VASE-04", "Стеклянная ваза", 3, 12, 550, 1600),
    ("PILLOW-02", "Декоративная подушка", 10, 34, 400, 1100),
    ("TRAY-09", "Деревянный поднос", 5, 18, 250, 750),
    ("CANDLE-05", "Ароматическая свеча", 12, 32, 150, 500),
    ("BASKET-08", "Плетёная корзина", 4, 16, 500, 1400),
    ("CLOCK-06", "Настенные часы", 3, 10, 900, 2400),
    ("GLASS-11", "Стакан", 15, 42, 100, 350),
    ("BLANKET-10", "Плед", 5, 17, 850, 2200),
]

COLUMNS = ["ДАТА", "SKU", "НАЗВАНИЕ", "ЗАКАЗЫ", "ВЫРУЧКА", "РЕКЛАМА", "ОСТАТОК"]


def generate_random_csv(destination: Path, days: int = 3) -> int:
    """Создаёт свежие случайные данные и возвращает число строк CSV."""
    today = date.today()
    dates = [today - timedelta(days=days - index - 1) for index in range(days)]
    rows = []

    # Для каждого SKU генерируем спрос, цену и начальный запас.
    for sku, name, min_orders, max_orders, min_price, max_price in PRODUCTS:
        usual_orders = random.randint(min_orders, max_orders)
        price = random.randint(min_price, max_price)
        # Запас на 4–14 дней даёт примеры как с дефицитом, так и с запасом.
        stock = usual_orders * random.randint(4, 14)

        # Каждый день спрос немного меняется; заказы не могут превысить остаток.
        for day in dates:
            expected_orders = random.randint(
                max(1, round(usual_orders * 0.7)),
                max(1, round(usual_orders * 1.3)),
            )
            orders = min(expected_orders, stock)
            revenue = orders * price
            # Рекламная доля колеблется, чтобы часть товаров пересекала порог сигнала.
            ad_share = random.uniform(0.04, 0.30) if revenue else 0
            ad_spend = round(revenue * ad_share)
            stock -= orders

            rows.append(
                {
                    "ДАТА": day.isoformat(),
                    "SKU": sku,
                    "НАЗВАНИЕ": name,
                    "ЗАКАЗЫ": orders,
                    "ВЫРУЧКА": revenue,
                    "РЕКЛАМА": ad_spend,
                    "ОСТАТОК": stock,
                }
            )

    # Сохраняем UTF-8 с BOM для удобного открытия русского CSV в Excel на Windows.
    with destination.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    return len(rows)