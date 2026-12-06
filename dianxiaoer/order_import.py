from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
import re
from warnings import catch_warnings, simplefilter
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pandas as pd
from openpyxl.utils.exceptions import InvalidFileException

from .orders import ImportedOrder, SHOP_TIMEZONE, business_today, refund_channel_group


FIELDS = ("订单号", "日期", "订单金额")
FEEDBACK_FIELDS = ("反馈日期", "试做方案", "观察结果")
REFUND_FIELDS = ("退款单号", "退款日期", "退款金额")
REFUND_OPTIONAL_FIELDS = ("退款时间", "渠道", "订单号")
TIME_FIELD = "下单时间"
CHANNEL_FIELD = "销售渠道"
PRODUCT_FIELD = "商品名称"
QUANTITY_FIELD = "数量"
REFUND_AMOUNT_FIELD = "退款金额"
ORDER_STATUS_FIELD = "订单状态"
DATE_PATTERN = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T].+)?")
TIME_PATTERN = re.compile(r"\d{1,2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?")


class OrderImportError(ValueError):
    pass


def read_order_table(filename, content):
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                with catch_warnings():
                    simplefilter("error", pd.errors.ParserWarning)
                    return pd.read_csv(BytesIO(content), encoding=encoding, dtype=str,
                                       keep_default_na=False, skip_blank_lines=False, index_col=False)
            except UnicodeDecodeError:
                continue
        raise OrderImportError("无法识别文件编码，请将 CSV 另存为 UTF-8。")
    if suffix == ".xlsx":
        return pd.read_excel(BytesIO(content), engine="openpyxl", dtype=object, keep_default_na=False)
    raise OrderImportError("请选择 CSV 或 .xlsx 文件。")


def local_timestamp(value):
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise ValueError
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert(SHOP_TIMEZONE).tz_localize(None)
    return timestamp


def parse_order_date(value):
    if not isinstance(value, datetime) and not DATE_PATTERN.fullmatch(str(value).strip()):
        raise ValueError
    return local_timestamp(value).date().isoformat()


def parse_order_time(value, order_date):
    if pd.isna(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    if isinstance(value, time) or TIME_PATTERN.fullmatch(text):
        value = f"{order_date} {text}"
    elif not isinstance(value, datetime) and not (DATE_PATTERN.fullmatch(text) and ":" in text):
        raise ValueError
    timestamp = local_timestamp(value)
    if timestamp.date().isoformat() != order_date:
        raise ValueError
    return timestamp.isoformat(timespec="microseconds")


def parse_amount(value):
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation as error:
        raise ValueError from error
    if not amount.is_finite() or not 0 <= amount <= Decimal("999999999999.99"):
        raise ValueError
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise ValueError
    return int(cents)


def load_table(filename, content):
    try:
        table = read_order_table(filename, content)
    except OrderImportError:
        raise
    except (ValueError, OSError, BadZipFile, InvalidFileException, ParseError, pd.errors.ParserWarning) as error:
        raise OrderImportError("无法读取文件，请检查表格格式和内容。") from error

    table.columns = table.columns.map(lambda title: str(title).strip())
    if table.columns.has_duplicates:
        raise OrderImportError("表格列名重复，请检查表头。")
    return table


def require_fields(table, fields):
    missing = [field for field in fields if field not in table.columns]
    if missing:
        raise OrderImportError(f"缺少列：{'、'.join(missing)}。")


def parse_orders(filename, content):
    return parse_order_rows(load_table(filename, content))


def optional_text(value):
    return None if pd.isna(value) else (str(value).strip() or None)


def product_quantity(value):
    try:
        quantity = Decimal(optional_text(value) or "NaN")
    except InvalidOperation:
        return None
    if quantity.is_finite() and 0 <= quantity <= 2**63 - 1 and quantity == quantity.to_integral_value():
        return int(quantity)
    return None


def parse_order_rows(table):
    require_fields(table, FIELDS)
    if CHANNEL_FIELD not in table and "渠道" in table:
        table = table.rename(columns={"渠道": CHANNEL_FIELD})
    orders = []
    rows = table.reindex(columns=[*FIELDS, TIME_FIELD, CHANNEL_FIELD, PRODUCT_FIELD, QUANTITY_FIELD,
                                  REFUND_AMOUNT_FIELD, ORDER_STATUS_FIELD], fill_value="")
    for number, row in enumerate(rows.itertuples(index=False, name=None), 2):
        if not any(not pd.isna(value) and str(value).strip() for value in row):
            continue
        raw_id, raw_date, raw_amount, raw_time, channel, product, raw_quantity, refund, status = row
        order_id = "" if pd.isna(raw_id) else str(raw_id).strip()
        if not order_id:
            raise OrderImportError(f"第 {number} 行的订单号为空。")
        try:
            order_date = parse_order_date(raw_date)
        except (ValueError, OverflowError) as error:
            raise OrderImportError(f"第 {number} 行的日期无效，请使用 YYYY-MM-DD 格式。") from error
        try:
            amount = parse_amount(raw_amount)
        except ValueError as error:
            raise OrderImportError(f"第 {number} 行的订单金额无效，请填写非负金额，最多保留两位小数。") from error
        try:
            order_at = parse_order_time(raw_time, order_date)
        except (ValueError, OverflowError) as error:
            raise OrderImportError(f"第 {number} 行的下单时间无效，请填写 HH:MM 或与日期一致的完整时间。") from error
        name = optional_text(product)
        quantity = product_quantity(raw_quantity) if name else None
        refunded = None
        try:
            if optional_text(refund):
                refunded = parse_amount(refund)
            elif (optional_text(status) or "").lower() in {"refunded", "fully_refunded", "全额退款", "已全额退款"}:
                refunded = amount
            if refunded is not None and refunded > amount:
                raise ValueError
        except ValueError as error:
            raise OrderImportError(f"第 {number} 行的退款金额无效，需为非负金额且不能超过订单金额。") from error
        orders.append(ImportedOrder(order_id, order_date, amount, order_at, optional_text(channel), name, quantity,
                                    refunded))
    if not orders:
        raise OrderImportError("表格中没有订单记录。")
    return orders


def parse_business_upload(filename, content):
    table = load_table(filename, content)
    if all(field in table for field in FIELDS):
        return "orders", parse_order_rows(table)
    if any(field in table for field in REFUND_FIELDS[:2]):
        return "refunds", parse_refund_rows(table)
    if not any(field in table for field in FEEDBACK_FIELDS):
        return "orders", parse_order_rows(table)
    require_fields(table, FEEDBACK_FIELDS)
    today = business_today().isoformat()
    records = []
    for number, row in enumerate(table[list(FEEDBACK_FIELDS)].itertuples(index=False, name=None), 2):
        values = ["" if pd.isna(value) else str(value).strip() for value in row]
        if not any(values):
            continue
        _, trial, observation = values
        try:
            day = parse_order_date(row[0])
        except (ValueError, OverflowError) as error:
            raise OrderImportError(f"第 {number} 行的反馈日期无效，请使用 YYYY-MM-DD 格式。") from error
        if day > today:
            raise OrderImportError(f"第 {number} 行的反馈日期不能晚于今天。")
        if not 0 < len(trial) <= 50 or not 0 < len(observation) <= 240:
            raise OrderImportError(f"第 {number} 行需填写具体的试做方案和观察结果，最多分别填写 50 和 240 个字符。")
        records.append((day, trial, observation))
    if not records:
        raise OrderImportError("表格中没有试做反馈。")
    return "feedback", records


def parse_refund_rows(table):
    require_fields(table, REFUND_FIELDS)
    rows = table.reindex(columns=[*REFUND_FIELDS, *REFUND_OPTIONAL_FIELDS], fill_value="")
    refunds = []
    for number, row in enumerate(rows.itertuples(index=False, name=None), 2):
        values = ["" if pd.isna(value) else str(value).strip() for value in row]
        refund_id, _, raw_amount, raw_time, channel, order_id = values
        if not any(values[:3]):
            continue
        if not refund_id:
            raise OrderImportError(f"第 {number} 行的退款单号为空。")
        try:
            day = parse_order_date(row[1])
        except (ValueError, OverflowError) as error:
            raise OrderImportError(f"第 {number} 行的退款日期无效，请填写 YYYY-MM-DD。") from error
        try:
            cents = parse_amount(raw_amount)
            if not cents:
                raise ValueError
        except ValueError as error:
            raise OrderImportError(f"第 {number} 行的退款金额无效，请填写大于零的金额，最多保留两位小数。") from error
        try:
            at = parse_order_time(raw_time, day)
        except (ValueError, OverflowError) as error:
            raise OrderImportError(f"第 {number} 行的退款时间无效，请填写 HH:MM 或与退款日期一致的完整时间。") from error
        refunds.append((refund_id, day, cents, at, refund_channel_group(channel) or None, order_id or None))
    if not refunds:
        raise OrderImportError("表格中没有退款记录。")
    return refunds
