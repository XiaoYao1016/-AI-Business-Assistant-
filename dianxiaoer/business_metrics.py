from datetime import date, time, timedelta
import json

from .data import STORES
from .orders import (
    Metrics, business_now, business_today, query_business_metrics, query_hourly_orders,
    query_refunds, query_sales_breakdowns, refund_channel_group, summarize_metrics,
)


BUSINESS_METRICS_TOOL = {
    "type": "function",
    "function": {
        "name": "get_business_metrics",
        "description": "按北京时间查询当前店铺已导入订单的营业额、订单量和客单价。",
        "parameters": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "enum": ["today", "yesterday", "both"],
                    "description": "按问题选择今天、昨天或两天。对比今天和昨天时选 both。",
                },
            },
            "required": ["period"],
            "additionalProperties": False,
        },
    },
}


HOURLY_ORDERS_TOOL = {
    "type": "function",
    "function": {
        "name": "get_hourly_orders",
        "description": "查询当前店铺的分时订单量、营业额和缺少下单时间的订单数。both 将两天截到今天的同一时刻。",
        "parameters": BUSINESS_METRICS_TOOL["function"]["parameters"],
    },
}


SALES_RANGE_TOOL = {
    "type": "function",
    "function": {
        "name": "get_sales_range",
        "description": "查询当前门店任意日期区间（含首尾）的实收、订单、客单价、渠道、商品排行和退款。查历史、最近几周/月、商品表现时使用。查两个区间分别调用。",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "YYYY-MM-DD"},
                "channel": {"type": "string", "description": "可选，销售渠道的原始名称"},
                "start_time": {"type": "string", "description": "可选，每日起始时刻 HH:MM"},
                "end_time": {"type": "string", "description": "可选，每日结束时刻 HH:MM（含该分钟）"},
                "product": {"type": "string", "description": "可选，查询指定商品时传入商品原名"},
            },
            "required": ["start_date", "end_date"],
            "additionalProperties": False,
        },
    },
}


def get_sales_range(shop, arguments):
    if arguments.keys() - SALES_RANGE_TOOL["function"]["parameters"]["properties"].keys():
        raise ValueError
    start = date.fromisoformat(arguments["start_date"])
    end = date.fromisoformat(arguments["end_date"])
    if start > end:
        raise ValueError
    channel = arguments.get("channel")
    product = arguments.get("product")
    if any(value is not None and (not isinstance(value, str) or not value.strip()) for value in (channel, product)):
        raise ValueError
    window = None
    if "start_time" in arguments or "end_time" in arguments:
        begin = time.fromisoformat(arguments["start_time"])
        cutoff = time.fromisoformat(arguments["end_time"]).replace(second=59, microsecond=999999)
        if begin.tzinfo or cutoff.tzinfo or begin > cutoff:
            raise ValueError
        window = (begin, cutoff)
    name = STORES[shop]
    days = query_business_metrics(name, start, end, channel=channel, time_window=window)
    channels, products = query_sales_breakdowns(name, start, end, channel=channel, time_window=window)
    refunds = None
    if not window:
        refunds = [row for row in query_refunds(name, start, end)
                   if not channel or row.channel == channel
                   or (not row.from_order and row.channel == refund_channel_group(channel))]
    total = summarize_metrics(days.values())
    return {
        "店铺": name, "开始": start.isoformat(), "结束": end.isoformat(), "渠道筛选": channel,
        "统计口径": "实收已扣除关联订单退款。没有记录的日期不代表实际没有交易。分时筛选仅统计有下单时间的订单。",
        "有订单的日期数": len(days),
        "汇总": {"订单量（单）": total.order_count, "实收（元）": total.revenue,
               "客单价（元）": total.average_order_value} if total else None,
        "每日指标": [{"日期": day.isoformat(), "订单量": row.order_count, "实收（元）": row.revenue}
                 for day, row in sorted(days.items())] if (end - start).days <= 92 else None,
        "渠道表现": [{"渠道": channel_name, "订单量": row.order_count, "实收（元）": row.revenue}
                 for channel_name, row in channels],
        "商品表现": [{"商品": row.name, "销量": row.quantity, "缺少数量记录数": row.missing_quantity,
                   "实收（元）": row.revenue_cents / 100}
                 for row in ([row for row in products if row.name == product] if product else products[:20])],
        "退款": {"笔数": len(refunds), "金额（元）": sum(row.amount_cents for row in refunds) / 100,
               "口径": "独立退款表按退款日期，订单表内退款金额按订单日期归集。"} if refunds is not None else None,
    }


def period_days(period, today):
    yesterday = today - timedelta(days=1)
    return {"today": [("今天", today)], "yesterday": [("昨天", yesterday)],
            "both": [("今天", today), ("昨天", yesterday)]}[period]


def get_business_metrics(shop, period, *, today=None):
    days = period_days(period, today or business_today())
    dates = [day for _, day in days]
    metrics = query_business_metrics(STORES[shop], min(dates), max(dates))
    records = []
    for label, day in days:
        record = {"看板日期": label, "日期": day.isoformat()}
        if result := metrics.get(day):
            record.update(状态="有数据", 指标={
                "营业额（元）": result.revenue,
                "订单量（单）": result.order_count,
                "客单价（元）": result.average_order_value,
            })
        else:
            record.update(状态="暂无数据", 指标=None)
        records.append(record)
    return {"店铺": STORES[shop], "来源": "当前店铺已导入的订单", "每日指标": records}


def get_hourly_orders(shop, period, *, now=None):
    now = now or business_now()
    cutoff = time.max if period == "yesterday" else now.time().replace(microsecond=0)
    days = period_days(period, now.date())
    dates = [day for _, day in days]
    grouped = query_hourly_orders(STORES[shop], min(dates), max(dates), cutoff)
    records = []
    for label, day in days:
        buckets = grouped.get(day, {})
        zero = Metrics(0, 0)
        missing = buckets.get("missing", zero).order_count
        after = buckets.get("after_cutoff", zero).order_count
        hours = {f"{hour:02d}": buckets.get(f"{hour:02d}", zero) for hour in range(cutoff.hour + 1)}
        total = summarize_metrics(hours.values()) or zero
        imported = total.order_count + missing + after
        if total.order_count:
            status = "有分时数据"
        elif imported:
            status = "截止前暂无带时间的订单"
        else:
            status = "暂无数据"
        records.append({
            "日期标签": label,
            "日期": day.isoformat(),
            "状态": status,
            "该日导入订单数": imported,
            "缺少下单时间的订单数": missing,
            "截止后有时间订单数": after,
            "截止时段订单量": total.order_count,
            "截止时段营业额（元）": total.revenue,
            "分时指标": [
                {"小时": f"{hour}:00", "订单量": value.order_count, "营业额（元）": value.revenue}
                for hour, value in hours.items()
            ],
        })
    return {
        "店铺": STORES[shop],
        "时区": "北京时间",
        "截止时间": "全天" if period == "yesterday" else cutoff.isoformat(timespec="seconds"),
        "统计说明": "仅统计有下单时间且在截止时刻及之前的订单。缺少下单时间的订单按日计数，无法归入截止区间或具体小时。0 表示该口径下未查到对应订单。",
        "每日分时": records,
    }


def business_tool_result(call, shop, *, now):
    if call.type != "function" or call.function.name not in ("get_business_metrics", "get_hourly_orders", "get_sales_range"):
        return {"错误": "未知查询工具。"}
    try:
        arguments = json.loads(call.function.arguments)
    except (TypeError, json.JSONDecodeError):
        arguments = None
    if call.function.name == "get_sales_range":
        try:
            if not isinstance(arguments, dict):
                raise ValueError
            return get_sales_range(shop, arguments)
        except (KeyError, TypeError, ValueError):
            return {"错误": "请提供有效的起止日期；如查具体时段，需同时提供当天的起止时刻。"}
    if not isinstance(arguments, dict) or set(arguments) != {"period"} or arguments["period"] not in (
        "today", "yesterday", "both",
    ):
        return {"错误": "period 只支持 today、yesterday 或 both。"}
    period = arguments["period"]
    if call.function.name == "get_hourly_orders":
        return get_hourly_orders(shop, period, now=now)
    return get_business_metrics(shop, period, today=now.date())
