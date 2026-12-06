"""Streamlit competition entry point with a private sample database per session."""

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


def prepare_demo_database():
    if "demo_database_directory" in st.session_state:
        return
    directory = TemporaryDirectory(prefix="dianxiaoer-contest-")
    st.session_state.demo_database_directory = directory
    try:
        orders.init_database()
        orders.import_orders(STORES[0], "参赛样例订单.csv", list(sample_orders(orders.business_today())))
    except Exception:
        del st.session_state.demo_database_directory
        directory.cleanup()
        raise


if __name__ == "__main__":
    prepare_demo_database()
    runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
