from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sqlite3
from typing import NamedTuple

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx


DB_PATH = Path(__file__).resolve().parent.parent / "business.db"
SHOP_TIMEZONE = timezone(timedelta(hours=8))
REFUND_CHANNEL_ALIASES = {
    "线上店": "线上", "网店": "线上", "外卖": "线上",
    "实体店": "到店", "线下": "到店", "线下店": "到店", "门店收银": "到店", "堂食": "到店",
}


def database_path():
    if get_script_run_ctx(suppress_warning=True) is not None:
        directory = st.session_state.get("demo_database_directory")
        if directory is not None:
            return Path(directory.name) / "demo.db"
    return DB_PATH


def refund_channel_group(channel):
    return REFUND_CHANNEL_ALIASES.get(channel, channel)


def business_now():
    return datetime.now(SHOP_TIMEZONE)


def business_today():
    return business_now().date()


def init_database():
    with closing(sqlite3.connect(database_path())) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                shop TEXT NOT NULL,
                order_id TEXT NOT NULL,
                order_date TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                order_at TEXT,
                import_id INTEGER REFERENCES order_imports(id),
                sales_channel TEXT,
                product_name TEXT,
                product_quantity INTEGER,
                PRIMARY KEY (shop, order_id)
            );
            CREATE INDEX IF NOT EXISTS orders_shop_date ON orders (shop, order_date);
            CREATE TABLE IF NOT EXISTS order_imports (
                id INTEGER PRIMARY KEY,
                shop TEXT NOT NULL,
                filename TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                order_count INTEGER NOT NULL,
                backfill_count INTEGER NOT NULL DEFAULT 0,
                hidden INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS trial_feedback (
                id INTEGER PRIMARY KEY,
                shop TEXT NOT NULL,
                feedback_date TEXT NOT NULL,
                trial TEXT NOT NULL,
                observation TEXT NOT NULL,
                UNIQUE (shop, feedback_date, trial, observation)
            );
            CREATE TABLE IF NOT EXISTS refunds (
                shop TEXT NOT NULL,
                refund_id TEXT NOT NULL,
                refund_date TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
                refund_at TEXT,
                channel TEXT,
                order_id TEXT,
                import_id INTEGER NOT NULL REFERENCES order_imports(id),
                PRIMARY KEY (shop, refund_id)
            );
            CREATE INDEX IF NOT EXISTS refunds_shop_date ON refunds (shop, refund_date);
            CREATE INDEX IF NOT EXISTS refunds_import_id ON refunds (import_id);
            CREATE INDEX IF NOT EXISTS refunds_shop_order ON refunds (shop, order_id);
            CREATE TABLE IF NOT EXISTS order_refund_snapshots (
                shop TEXT NOT NULL,
                order_id TEXT NOT NULL,
                import_id INTEGER NOT NULL REFERENCES order_imports(id),
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                PRIMARY KEY (shop, order_id, import_id)
            );
            CREATE INDEX IF NOT EXISTS order_refund_snapshots_import ON order_refund_snapshots (import_id);
        """)
        for table, column, definition in (
            ("orders", "order_at", "TEXT"),
            ("order_imports", "backfill_count", "INTEGER NOT NULL DEFAULT 0"),
            ("orders", "import_id", "INTEGER REFERENCES order_imports(id)"),
            ("orders", "sales_channel", "TEXT"),
            ("orders", "product_name", "TEXT"),
            ("orders", "product_quantity", "INTEGER"),
        ):
            if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                        if column == "import_id":
                            link_existing_orders(db)
        db.executescript("""
            CREATE INDEX IF NOT EXISTS orders_import_id ON orders (import_id);
            CREATE VIEW IF NOT EXISTS active_orders AS
            SELECT orders.* FROM orders
            LEFT JOIN order_imports ON order_imports.id = orders.import_id
            WHERE COALESCE(order_imports.hidden, 0) = 0;
            CREATE VIEW IF NOT EXISTS active_refunds AS
            SELECT r.* FROM refunds AS r JOIN order_imports AS b ON b.id = r.import_id AND b.shop = r.shop
            WHERE b.hidden = 0;
            CREATE VIEW IF NOT EXISTS active_order_refunds AS
            SELECT o.*,
                   COALESCE((SELECT r.amount_cents FROM order_refund_snapshots AS r
                             JOIN order_imports AS b ON b.id = r.import_id AND b.hidden = 0
                             WHERE r.shop = o.shop AND r.order_id = o.order_id
                             ORDER BY r.import_id DESC LIMIT 1), 0) AS order_refund_cents,
                   COALESCE((SELECT SUM(r.amount_cents) FROM active_refunds AS r
                             WHERE r.shop = o.shop AND r.order_id = o.order_id), 0) AS separate_refund_cents
            FROM active_orders AS o;
            CREATE VIEW IF NOT EXISTS active_order_sales AS
            SELECT *, MAX(0, amount_cents - MAX(order_refund_cents, separate_refund_cents)) AS net_cents
            FROM active_order_refunds;
        """)


def link_existing_orders(db):
    for (shop,) in db.execute("SELECT DISTINCT shop FROM orders").fetchall():
        ids = db.execute("SELECT rowid FROM orders WHERE shop = ? ORDER BY rowid", (shop,)).fetchall()
        batches = db.execute("""
            SELECT id, order_count FROM order_imports WHERE shop = ? AND order_count > 0 ORDER BY id
        """, (shop,)).fetchall()
        # The old importer appended orders and their batch record together in one transaction.
        if sum(count for _, count in batches) != len(ids):
            continue
        offset = 0
        for import_id, count in batches:
            db.executemany("UPDATE orders SET import_id = ? WHERE rowid = ?",
                           ((import_id, rowid) for (rowid,) in ids[offset:offset + count]))
            offset += count


def create_import(db, shop, filename):
    return db.execute("""
        INSERT INTO order_imports (shop, filename, imported_at, order_count)
        VALUES (?, ?, ?, 0)
    """, (shop, filename, business_now().isoformat(timespec="microseconds"))).lastrowid


class ImportedOrder(NamedTuple):
    order_id: str
    order_date: str
    amount_cents: int
    order_at: str | None
    sales_channel: str | None = None
    product_name: str | None = None
    product_quantity: int | None = None
    refund_cents: int | None = None


def save_order_refunds(db, rows):
    result = db.executemany("""
        INSERT INTO order_refund_snapshots (shop, order_id, import_id, amount_cents)
        SELECT :shop, :order_id, :import_id, :refund_cents
        WHERE :refund_cents IS NOT NULL AND EXISTS (
            SELECT 1 FROM active_orders WHERE shop = :shop AND order_id = :order_id
              AND order_date = :order_date AND amount_cents = :amount_cents
        ) AND :refund_cents IS NOT COALESCE((
            SELECT r.amount_cents FROM order_refund_snapshots AS r
            JOIN order_imports AS b ON b.id = r.import_id AND b.hidden = 0
            WHERE r.shop = :shop AND r.order_id = :order_id ORDER BY r.import_id DESC LIMIT 1
        ), 0)
        ON CONFLICT (shop, order_id, import_id) DO UPDATE SET amount_cents = excluded.amount_cents
    """, rows)
    return result.rowcount


def import_orders(shop, filename, orders):
    with closing(sqlite3.connect(database_path())) as db, db:
        import_id = create_import(db, shop, filename)
        rows = [{**ImportedOrder(*order)._asdict(), "shop": shop, "import_id": import_id} for order in orders]
        result = db.executemany("""
            INSERT INTO orders (shop, order_id, order_date, amount_cents, order_at, import_id,
                                sales_channel, product_name, product_quantity)
            VALUES (:shop, :order_id, :order_date, :amount_cents, :order_at, :import_id,
                    :sales_channel, :product_name, :product_quantity)
            ON CONFLICT (shop, order_id) DO UPDATE SET
                order_date = excluded.order_date, amount_cents = excluded.amount_cents,
                order_at = excluded.order_at, import_id = excluded.import_id,
                sales_channel = excluded.sales_channel, product_name = excluded.product_name,
                product_quantity = excluded.product_quantity
            WHERE EXISTS (SELECT 1 FROM order_imports WHERE id = orders.import_id AND hidden = 1)
        """, rows)
        added = result.rowcount
        result = db.executemany("""
            UPDATE orders SET
                order_at = COALESCE(order_at, :order_at),
                sales_channel = COALESCE(sales_channel, :sales_channel),
                product_name = COALESCE(product_name, :product_name),
                product_quantity = CASE WHEN product_name IS NULL OR product_name = :product_name
                                        THEN COALESCE(product_quantity, :product_quantity)
                                        ELSE product_quantity END
            WHERE shop = :shop AND order_id = :order_id AND order_date = :order_date
              AND NOT EXISTS (SELECT 1 FROM order_imports WHERE id = orders.import_id AND hidden = 1)
              AND ((order_at IS NULL AND :order_at IS NOT NULL)
                OR (sales_channel IS NULL AND :sales_channel IS NOT NULL)
                OR (product_name IS NULL AND :product_name IS NOT NULL)
                OR (product_quantity IS NULL AND :product_quantity IS NOT NULL
                    AND (product_name IS NULL OR product_name = :product_name)))
        """, rows)
        filled = result.rowcount
        refunds_saved = save_order_refunds(db, rows)
        if added or filled or refunds_saved:
            db.execute("UPDATE order_imports SET order_count = ?, backfill_count = ? WHERE id = ?",
                       (added, filled, import_id))
        else:
            db.execute("DELETE FROM order_imports WHERE id = ?", (import_id,))
    return added, filled, len(rows) - added - filled


def import_refunds(shop, filename, refunds):
    with closing(sqlite3.connect(database_path())) as db:
        with db:
            import_id = create_import(db, shop, filename)
            result = db.executemany("""
                INSERT INTO refunds (shop, refund_id, refund_date, amount_cents, refund_at, channel, order_id, import_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (shop, refund_id) DO UPDATE SET
                    refund_date = excluded.refund_date, amount_cents = excluded.amount_cents,
                    refund_at = excluded.refund_at, channel = excluded.channel,
                    order_id = excluded.order_id, import_id = excluded.import_id
                WHERE EXISTS (SELECT 1 FROM order_imports WHERE id = refunds.import_id AND hidden = 1)
            """, ((shop, *refund, import_id) for refund in refunds))
            added = result.rowcount
            if not added:
                db.execute("DELETE FROM order_imports WHERE id = ?", (import_id,))
    return added, len(refunds) - added


def list_imports(shop, *, hidden=False, include_refunds=False):
    with closing(sqlite3.connect(database_path())) as db:
        rows = db.execute("""
            SELECT b.id, b.filename, b.imported_at, COUNT(o.import_id), b.backfill_count,
                   (SELECT COUNT(*) FROM refunds WHERE import_id = b.id)
                   + (SELECT COUNT(*) FROM order_refund_snapshots WHERE import_id = b.id AND amount_cents > 0)
            FROM order_imports AS b LEFT JOIN orders AS o ON o.import_id = b.id
            WHERE b.shop = ? AND b.hidden = ? GROUP BY b.id ORDER BY b.id DESC
        """, (shop, int(hidden))).fetchall()
    return rows if include_refunds else [row[:5] for row in rows]


def delete_import(shop, import_id, imported_at):
    with closing(sqlite3.connect(database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        scope = (shop, import_id)
        if not db.execute("""
            SELECT 1 FROM order_imports WHERE shop = ? AND id = ? AND imported_at = ? AND hidden = 0
        """, (*scope, imported_at)).fetchone():
            return
        db.execute("""
            DELETE FROM order_refund_snapshots WHERE shop = ? AND (
                import_id = ? OR order_id IN (SELECT order_id FROM orders WHERE shop = ? AND import_id = ?)
            )
        """, (*scope, *scope))
        db.execute("DELETE FROM refunds WHERE shop = ? AND import_id = ?", scope)
        db.execute("DELETE FROM orders WHERE shop = ? AND import_id = ?", scope)
        db.execute("DELETE FROM order_imports WHERE shop = ? AND id = ?", scope)


@dataclass(frozen=True)
class Refund:
    id: str
    day: str
    amount_cents: int
    at: str | None
    channel: str | None
    order_id: str | None
    from_order: bool = False


def query_refunds(shop, start, end):
    with closing(sqlite3.connect(database_path())) as db:
        scope = (shop, start.isoformat(), end.isoformat())
        rows = db.execute("""
            SELECT refund_id, refund_date, amount_cents, refund_at, channel, order_id, 0
            FROM active_refunds WHERE shop = ? AND refund_date BETWEEN ? AND ?
            UNION ALL
            SELECT order_id, order_date, order_refund_cents - separate_refund_cents,
                   NULL, sales_channel, order_id, 1
            FROM active_order_refunds WHERE shop = ? AND order_date BETWEEN ? AND ?
                AND order_refund_cents > separate_refund_cents
            ORDER BY 2 DESC, 4 DESC, 1
        """, (*scope, *scope)).fetchall()
    return [Refund(*row) for row in rows]


@dataclass(frozen=True)
class Metrics:
    order_count: int
    revenue_cents: int

    @property
    def revenue(self):
        return self.revenue_cents / 100

    @property
    def average_order_value(self):
        cents = (Decimal(self.revenue_cents) / self.order_count).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return float(cents / 100)


class ProductSales(NamedTuple):
    name: str
    quantity: int | None
    missing_quantity: int
    revenue_cents: int


def query_catalog(shop):
    with closing(sqlite3.connect(database_path())) as db:
        first, last = db.execute(
            "SELECT MIN(order_date), MAX(order_date) FROM active_orders WHERE shop = ?", (shop,)
        ).fetchone()
        products = db.execute("""
            SELECT product_name, COUNT(*) FROM active_orders
            WHERE shop = ? AND product_name IS NOT NULL
            GROUP BY product_name ORDER BY COUNT(*) DESC, product_name LIMIT 12
        """, (shop,)).fetchall()
    return first, last, products


def query_sales_breakdowns(shop, start, end, *, channel=None, time_window=None):
    begin, cutoff = (value.isoformat(timespec="microseconds") for value in time_window) if time_window else (None, None)
    scope = (shop, start.isoformat(), end.isoformat(), channel, channel, begin, begin, cutoff)
    conditions = """shop = ? AND order_date BETWEEN ? AND ? AND (? IS NULL OR sales_channel = ?)
                    AND (? IS NULL OR substr(order_at, 12) BETWEEN ? AND ?)"""
    with closing(sqlite3.connect(database_path())) as db:
        channels = db.execute(f"""
            SELECT sales_channel, COUNT(*), SUM(net_cents)
            FROM active_order_sales WHERE {conditions}
            GROUP BY sales_channel ORDER BY sales_channel IS NULL, COUNT(*) DESC, sales_channel
        """, scope).fetchall()
        products = db.execute(f"""
            SELECT product_name, SUM(product_quantity), COUNT(*) - COUNT(product_quantity), SUM(net_cents)
            FROM active_order_sales WHERE {conditions} AND product_name IS NOT NULL
            GROUP BY product_name ORDER BY SUM(net_cents) DESC, product_name
        """, scope).fetchall()
    return [(name, Metrics(count, cents)) for name, count, cents in channels], [ProductSales(*row) for row in products]


def query_business_metrics(shop, start, end, *, time_window=None, channel=None):
    """Return daily aggregates for an inclusive range, omitting days with no orders."""
    begin, cutoff = (value.isoformat(timespec="microseconds") for value in time_window) if time_window else (None, None)
    with closing(sqlite3.connect(database_path())) as db:
        rows = db.execute("""
            SELECT order_date, COUNT(*), SUM(net_cents)
            FROM active_order_sales WHERE shop = ? AND order_date BETWEEN ? AND ?
            AND (? IS NULL OR substr(order_at, 12) BETWEEN ? AND ?)
            AND (? IS NULL OR sales_channel = ?)
            GROUP BY order_date
        """, (shop, start.isoformat(), end.isoformat(), begin, begin, cutoff, channel, channel)).fetchall()
    return {date.fromisoformat(day): Metrics(count, revenue) for day, count, revenue in rows}


def query_order_times(shop, day, comparison_day):
    with closing(sqlite3.connect(database_path())) as db:
        rows = db.execute("""
            SELECT order_date, COUNT(order_at), MIN(order_at), MAX(order_at)
            FROM active_orders WHERE shop = ? AND order_date IN (?, ?)
            GROUP BY order_date
        """, (shop, day.isoformat(), comparison_day.isoformat())).fetchall()
    return {
        date.fromisoformat(value): (count, datetime.fromisoformat(first).time(), datetime.fromisoformat(latest).time())
        for value, count, first, latest in rows if first and latest
    }


def import_trial_feedback(shop, records):
    with closing(sqlite3.connect(database_path())) as db, db:
        result = db.executemany("""
            INSERT INTO trial_feedback (shop, feedback_date, trial, observation) VALUES (?, ?, ?, ?)
            ON CONFLICT (shop, feedback_date, trial, observation) DO NOTHING
        """, ((shop, *record) for record in records))
        return result.rowcount


def query_trial_feedback(shop, start, end):
    with closing(sqlite3.connect(database_path())) as db:
        rows = db.execute("""
            SELECT feedback_date, trial, observation FROM trial_feedback
            WHERE shop = ? AND feedback_date BETWEEN ? AND ? ORDER BY feedback_date DESC, id DESC
        """, (shop, start.isoformat(), end.isoformat())).fetchall()
    return [(date.fromisoformat(day), trial, observation) for day, trial, observation in rows]


def query_hourly_orders(shop, start, end, cutoff):
    """Aggregate local hours, undated times, and orders after the shared cutoff."""
    with closing(sqlite3.connect(database_path())) as db:
        rows = db.execute("""
            SELECT order_date,
                   CASE WHEN order_at IS NULL THEN 'missing'
                        WHEN substr(order_at, 12) > ? THEN 'after_cutoff'
                        ELSE substr(order_at, 12, 2)
                   END AS bucket,
                   COUNT(*), SUM(net_cents)
            FROM active_order_sales WHERE shop = ? AND order_date BETWEEN ? AND ?
            GROUP BY order_date, bucket
            ORDER BY order_date, bucket
        """, (cutoff.isoformat(timespec="microseconds"), shop, start.isoformat(), end.isoformat()))
        grouped = {}
        for day, bucket, count, revenue in rows:
            grouped.setdefault(date.fromisoformat(day), {})[bucket] = Metrics(count, revenue)
    return grouped


def summarize_metrics(days):
    days = tuple(days)
    if days:
        return Metrics(sum(day.order_count for day in days), sum(day.revenue_cents for day in days))
