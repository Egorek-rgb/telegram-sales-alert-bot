#!/usr/bin/env python3
"""Строит три PNG-графика по сигналам из CSV."""

from collections import defaultdict
from io import BytesIO

import matplotlib

# Серверный backend сохраняет изображения без запуска оконного интерфейса.
matplotlib.use("Agg")
import matplotlib.pyplot as plt


DATE_COLUMN = "ДАТА"
SKU_COLUMN = "SKU"
NAME_COLUMN = "НАЗВАНИЕ"
ORDERS_COLUMN = "ЗАКАЗЫ"
REVENUE_COLUMN = "ВЫРУЧКА"
ADS_COLUMN = "РЕКЛАМА"
STOCK_COLUMN = "ОСТАТОК"


def _products_summary(rows: list[dict[str, str]]) -> tuple[list[dict], list[str]]:
    """Собирает значения трёх графиков по каждому SKU."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[SKU_COLUMN]].append(row)

    dates = sorted({row[DATE_COLUMN] for row in rows})
    products = []
    for sku, product_rows in grouped.items():
        product_rows.sort(key=lambda row: row[DATE_COLUMN])
        revenue = sum(int(row[REVENUE_COLUMN]) for row in product_rows)
        ad_spend = sum(int(row[ADS_COLUMN]) for row in product_rows)
        orders = [int(row[ORDERS_COLUMN]) for row in product_rows]
        average_orders = sum(orders) / len(orders) if orders else 0
        stock = int(product_rows[-1][STOCK_COLUMN])
        products.append(
            {
                "sku": sku,
                "name": product_rows[-1][NAME_COLUMN],
                "ad_share": ad_spend / revenue if revenue else 0,
                "stock_days": stock / average_orders if average_orders else 0,
                "previous_orders": orders[-2] if len(orders) >= 2 else 0,
                "latest_orders": orders[-1] if orders else 0,
            }
        )
    return products, dates


def _png_bytes(figure) -> bytes:
    """Сохраняет рисунок в памяти и закрывает объект Matplotlib."""
    output = BytesIO()
    figure.tight_layout()
    figure.savefig(output, format="png", dpi=150, bbox_inches="tight")
    plt.close(figure)
    return output.getvalue()


def create_signal_charts(rows: list[dict[str, str]]) -> list[tuple[str, str, bytes]]:
    """Создаёт графики рекламы, покрытия запасов и заказов за два дня."""
    # Берём те же пороги, что использует текстовая сводка.
    from generate_signals import AD_SHARE_LIMIT, ORDERS_DROP_LIMIT, STOCK_DAYS_LIMIT

    products, dates = _products_summary(rows)
    plt.rcParams["font.family"] = "DejaVu Sans"
    plt.rcParams["axes.unicode_minus"] = False
    charts = []

    # График 1: расходы на рекламу как доля выручки и бизнес-порог 15%.
    ad_products = sorted(products, key=lambda item: item["ad_share"])
    fig, ax = plt.subplots(figsize=(9, 6))
    y = range(len(ad_products))
    values = [item["ad_share"] * 100 for item in ad_products]
    ad_threshold = AD_SHARE_LIMIT * 100
    colors = ["#d9534f" if value > ad_threshold else "#4c78a8" for value in values]
    ax.barh(y, values, color=colors)
    ax.set_yticks(list(y), [item["sku"] for item in ad_products])
    ax.axvline(
        ad_threshold,
        color="#333333",
        linestyle="--",
        linewidth=1.5,
        label=f"Порог {ad_threshold:.0f}%",
    )
    ax.set_xlabel("Рекламные расходы / выручка, %")
    ax.set_title("Доля рекламных расходов по товарам")
    ax.grid(axis="x", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right")
    charts.append(("ad_share.png", f"1/3 · Доля рекламы в выручке; пунктир — порог {ad_threshold:.0f}%.", _png_bytes(fig)))

    # График 2: текущий запас в днях средних продаж и порог 7 дней.
    stock_products = sorted(products, key=lambda item: item["stock_days"])
    fig, ax = plt.subplots(figsize=(9, 6))
    y = range(len(stock_products))
    values = [item["stock_days"] for item in stock_products]
    stock_threshold = STOCK_DAYS_LIMIT
    colors = ["#d9534f" if value < stock_threshold else "#59a14f" for value in values]
    ax.barh(y, values, color=colors)
    ax.set_yticks(list(y), [item["sku"] for item in stock_products])
    ax.axvline(
        stock_threshold,
        color="#333333",
        linestyle="--",
        linewidth=1.5,
        label=f"Порог {stock_threshold} дней",
    )
    ax.set_xlabel("Оценка остатка, дней средних заказов")
    ax.set_title("Покрытие остатка по товарам")
    ax.grid(axis="x", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right")
    charts.append(("stock_coverage.png", f"2/3 · Запас в днях; пунктир — порог {stock_threshold} дней.", _png_bytes(fig)))

    # График 3: сравнение заказов каждого SKU за два последних дня CSV.
    order_products = sorted(products, key=lambda item: item["sku"])
    fig, ax = plt.subplots(figsize=(9, 6))
    y = list(range(len(order_products)))
    latest_colors = [
        "#d9534f"
        if item["previous_orders"] >= 5
        and (item["previous_orders"] - item["latest_orders"])
        / item["previous_orders"]
        >= ORDERS_DROP_LIMIT
        else "#f28e2b"
        for item in order_products
    ]
    ax.barh(
        [position - 0.18 for position in y],
        [item["previous_orders"] for item in order_products],
        height=0.34,
        color="#4c78a8",
        label=dates[-2] if len(dates) >= 2 else "Предыдущий день",
    )
    ax.barh(
        [position + 0.18 for position in y],
        [item["latest_orders"] for item in order_products],
        height=0.34,
        color=latest_colors,
        label=dates[-1] if dates else "Последний день",
    )
    ax.set_yticks(y, [item["sku"] for item in order_products])
    ax.set_xlabel("Количество заказов")
    ax.set_title("Заказы за два последних дня")
    ax.grid(axis="x", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right")
    caption = (
        f"3/3 · Заказы за {dates[-2]} и {dates[-1]}; красный — падение от {ORDERS_DROP_LIMIT:.0%}."
        if len(dates) >= 2
        else f"3/3 · Сравнение заказов; красный — падение от {ORDERS_DROP_LIMIT:.0%}."
    )
    charts.append(("orders_comparison.png", caption, _png_bytes(fig)))

    return charts
