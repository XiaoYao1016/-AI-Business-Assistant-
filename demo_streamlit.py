"""Streamlit competition entry point. Uses a fresh database of synthetic orders."""

from datetime import date, datetime, time, timedelta
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

import streamlit as st

from dianxiaoer import orders
from dianxiaoer.data import STORES


REFERENCE_DAY = date(2026, 12, 5)
PRODUCTS = (
    ("经典珍珠奶茶", 1800), ("桂花乌龙拿铁", 2200), ("茉莉奶绿", 1600),
    ("草莓芝士奶盖", 2400), ("青柠乌龙", 2000), ("小杯红茶", 1000),
)


def sample_orders(today):
    dates = {anchor - timedelta(days=offset) for anchor in (REFERENCE_DAY, today) for offset in range(66)}
    for day in sorted(dates):
        day_string = day.isoformat()
        for index in range(34 + day.day % 12 + (8 if day.weekday() >= 5 else 0)):
            product, price = PRODUCTS[(day.day + index) % len(PRODUCTS)]
            channel = "外卖" if index % 3 == 0 else "门店收银"
            quantity = 2 if index % 9 == 0 else 1
            at = datetime.combine(day, time(9 + index % 13, (index * 17) % 60))
            refund = price if (day.day + index) % 31 == 0 else 0
            yield orders.ImportedOrder(
                f"DEMO-{day:%Y%m%d}-{index:03d}", day_string, price * quantity,
                at.isoformat(timespec="microseconds"), channel, product, quantity, refund,
            )


@st.cache_resource
def prepare_demo_database():
    directory = TemporaryDirectory(prefix="dianxiaoer-contest-")
    orders.DB_PATH = Path(directory.name) / "demo.db"
    orders.init_database()
    orders.import_orders(STORES[0], "参赛演示订单.csv", list(sample_orders(orders.business_today())))
    return directory


if __name__ == "__main__":
    orders.DB_PATH = Path(prepare_demo_database().name) / "demo.db"
    st.session_state.contest_demo = True
    runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
