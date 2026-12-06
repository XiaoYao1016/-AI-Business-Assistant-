from datetime import date, datetime, time, timedelta
from decimal import Decimal
from html import escape
from itertools import groupby
from math import floor, log10
from pathlib import Path
import sqlite3

import streamlit as st

from .data import STORES, current_shop
from .orders import (Metrics, business_now, delete_import, import_orders, import_refunds, import_trial_feedback, list_imports,
                     query_business_metrics, query_hourly_orders, query_refunds, query_sales_breakdowns,
                     refund_channel_group, summarize_metrics)
from .ui import asset, empty, icon, segmented, set_ui, shop_selector, title


PERIODS = {"今日": 1, "近 7 天": 7, "近 30 天": 30}
METRICS = (("实收销售额", "revenue"), ("成交订单数", "order_count"), ("实收客单价", "average_order_value"))
TREND_FIELDS = {"订单量": "order_count", "实收额": "revenue"}
CHANNEL_COLORS = ("#275fc2", "#7560be", "#237f90", "#a65c27")
TREND_CHART = st.components.v2.component(
    "dianxiaoer_trend_chart", isolate_styles=False,
    html='<div class="trend-plot" tabindex="0" role="group"></div><p class="dash-peak" aria-live="polite"></p>',
    js=asset("trend_chart.js"),
)


def money(value):
    return f"¥{value:,.2f}".rstrip("0").rstrip(".")


def date_label(start, end):
    if start == end:
        return start.strftime("%Y/%m/%d")
    shape = "%Y/%m/%d" if start.year != end.year else "%m/%d"
    return f"{start:{shape}}–{end:{shape}}"


def render_overview(current, previous, start, end):
    cards = []
    comparable = bool(current and previous)
    for label, field in METRICS:
        value = getattr(current, field) if current else None
        baseline = getattr(previous, field) if previous else None
        if value is None:
            formatted = "—"
        else:
            formatted = f"{value:,}" if field == "order_count" else money(value)
        delta = ""
        if comparable:
            if baseline:
                change = (value / baseline - 1) * 100
                delta = "持平" if abs(change) < .05 else f"{change:+.1f}%"
            else:
                delta = "持平" if value == 0 else "—"
        caption = f'<span class="dash-kpi-change">{delta}</span>' if delta else ""
        cards.append(f'<div class="dash-kpi"><span>{label}</span><strong>{formatted}</strong>{caption}</div>')
    comparison = '<p class="dash-overview-note">较前一等长区间</p>' if comparable else ""
    st.html('<section class="dash-overview"><div class="dash-overview-head">'
            f'<h2>经营总览</h2><span>{date_label(start, end)}</span></div>'
            f'<div class="dash-kpis">{"".join(cards)}</div>{comparison}</section>')


def render_refund_alert(shop, start, end):
    refunds = query_refunds(shop, start, end)
    online = sum(refund_channel_group(refund.channel) == "线上" for refund in refunds)
    summary = f"有 {len(refunds)} 笔退款" if refunds else "所选日期暂无退款"
    if online:
        summary += f"，线上 {online} 笔"
    with st.container(key="dash-refund-alert", gap=None):
        st.html(f'<p class="dash-refund-copy"><span aria-hidden="true">!</span>{summary}</p>')
        st.button("查看明细 ›", key="dash-refund-details", on_click=set_ui,
                  kwargs={"file_panel": "refunds", "refund_scope": (shop, start, end), "refund_channel": "全部"})


def trend_chart(values, previous, labels, metric, *, hourly):
    peak = max([2, *(value for value in (*values, *previous) if value is not None)])
    magnitude = 10 ** floor(log10(peak))
    ceiling = next(n for n in (1, 2, 5, 10) if n >= peak / magnitude) * magnitude

    def x(i):
        return 38 + i * 276 / (len(labels) - 1) if len(labels) > 1 else 176

    def y(value):
        return 128 - value / ceiling * 106

    def plot(series, color, dashed=False):
        shapes = []
        dash = ' stroke-dasharray="4 4"' if dashed else ""
        for available, run in groupby(enumerate(series), key=lambda point: point[1] is not None):
            if not available:
                continue
            points = [(x(i), y(value)) for i, value in run]
            if len(points) == 1:
                px, py = points[0]
                shapes.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{color}"/>')
            else:
                coordinates = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
                shapes.append(f'<polyline points="{coordinates}" fill="none" stroke="{color}" '
                              f'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"{dash}/>')
        return "".join(shapes)

    lines = []
    for value in (0, ceiling // 2, ceiling):
        label = f"{value / 10000:g}万" if value >= 10000 else f"{value:g}"
        lines.append(f'<line x1="38" x2="314" y1="{y(value)}" y2="{y(value)}"/>'
                     f'<text x="30" y="{y(value) + 3}" text-anchor="end">{label}</text>')
    ticks = (0, 6, 12, 18, 23) if hourly else sorted({round(i * (len(labels) - 1) / 3) for i in range(4)})
    for i in ticks:
        anchor = "end" if i == len(labels) - 1 else "middle"
        lines.append(f'<text x="{x(i)}" y="150" text-anchor="{anchor}">{labels[i]}</text>')
    svg = (
        '<svg class="trend-chart" viewBox="0 0 324 158" aria-hidden="true">'
        f'{"".join(lines)}{plot(previous, "#9eb1cd", dashed=True)}{plot(values, "#2b66dc")}'
        '<g class="trend-guide"><line y2="128" stroke-dasharray="3 4"/>'
        '<circle r="4" fill="#2b66dc" stroke="#fff" stroke-width="1.5"/></g></svg>'
    )
    alt = f"{metric}{'按小时' if hourly else '按日'}趋势"
    if any(value is not None for value in previous):
        alt += "，灰色为前一天同一时段" if hourly else "，灰色为前一等长区间"
    peak_index = max((i for i, value in enumerate(values) if value is not None), key=values.__getitem__, default=None)
    points = []
    for i, value in enumerate(values):
        value_text = "暂无数据" if value is None else f"{value:,} 单" if metric == "订单量" else money(value)
        points.append({"x": x(i), "y": y(value) if value is not None else None,
                       "caption": f"{labels[i]} · {value_text}"})
    TREND_CHART(key="dashboard-trend-chart", data={"svg": svg, "label": alt, "points": points, "peak": peak_index})


def select_range(today):
    with st.container(key="period-tabs", gap=None):
        period = segmented("统计周期", (*PERIODS, "自定义"), "dashboard_period", "近 30 天", "stretch") or "近 30 天"
    if period in PERIODS:
        return today - timedelta(days=PERIODS[period] - 1), today
    with st.container(key="dash-custom-range", gap=None):
        dates = st.date_input("统计日期", value=(today - timedelta(days=29), today), max_value=today,
                              format="YYYY/MM/DD", key="dashboard_dates_widget", persist_state="session")
        if dates:
            if len(dates) == 1:
                st.caption("已按当天统计，再选一天可查看日期区间。")
            return dates[0], dates[-1]
        st.caption("请选择统计日期。")


def hourly_series(buckets, cutoff, field):
    zero = Metrics(0, 0)
    has_timed_orders = bool(buckets.keys() - {"missing"})
    return [getattr(buckets.get(f"{hour:02d}", zero), field) if has_timed_orders and hour <= cutoff.hour else None
            for hour in range(24)]


def render_trend(shop, days, start, end, duration, now):
    with st.container(key="trend-card", gap="small"):
        with st.container(key="dash-trend-head", horizontal=True, horizontal_alignment="distribute",
                          vertical_alignment="center", gap="xsmall"):
            st.html('<h2 class="card-heading">经营趋势</h2>', width="content")
            metric = segmented("趋势指标", tuple(TREND_FIELDS), "dashboard_trend", "订单量") or "订单量"
        field = TREND_FIELDS[metric]
        hourly = start == end
        missing = prior_missing = 0
        if hourly:
            prior_day = start - timedelta(days=1)
            cutoff = now.time() if start == now.date() else time.max
            hourly_data = query_hourly_orders(shop, prior_day, start, cutoff)
            current_buckets, prior_buckets = (hourly_data.get(day, {}) for day in (start, prior_day))
            values = hourly_series(current_buckets, cutoff, field)
            earlier = hourly_series(prior_buckets, cutoff, field)
            missing = current_buckets.get("missing", Metrics(0, 0)).order_count
            prior_missing = prior_buckets.get("missing", Metrics(0, 0)).order_count
            labels = [f"{hour:02d}:00" for hour in range(24)]
        else:
            dates = [start + timedelta(days=i) for i in range(duration.days)]
            values = [getattr(days.get(day), field, None) for day in dates]
            earlier = [getattr(days.get(day - duration), field, None) for day in dates]
            labels = [day.strftime("%m/%d") for day in dates]
        current = '<span>本期</span>' if any(value is not None for value in values) else ""
        if not current:
            notice = "所选日期的订单缺少下单时间" if missing else "所选日期暂无订单"
            st.html(f'<p class="dash-empty">{notice}</p>')
        prior_label = "前一天同一时段" if hourly else "前一等长区间"
        comparison = f'<span class="chart-legend-prior">{prior_label}</span>' if any(value is not None for value in earlier) else ""
        st.html(f'<div class="chart-legend">{current}{comparison}<small>{"按小时" if hourly else "按天"}</small></div>')
        trend_chart(values, earlier, labels, metric, hourly=hourly)
        if missing or prior_missing:
            notes = [f"{label} {count:,} 单缺少下单时间" for label, count in (("所选日", missing), ("前一日", prior_missing)) if count]
            st.html(f'<p class="dash-empty">{"，".join(notes)}，未纳入分时趋势。</p>')


def render_sales_breakdowns(channels, products):
    if any(name for name, _ in channels):
        total = sum(metrics.order_count for _, metrics in channels)
        segments = []
        cards = []
        for i, (name, metrics) in enumerate(channels):
            color = CHANNEL_COLORS[i % len(CHANNEL_COLORS)]
            share = metrics.order_count / total
            segments.append(f'<span style="flex-grow:{metrics.order_count};background:{color}"></span>')
            cards.append(f'<div class="dash-channel-card" style="--channel-color:{color}">'
                         f'<div class="dash-channel-label">{escape(name or "未标注渠道")} · {share:.0%}</div>'
                         f'<strong>{metrics.order_count:,} 单</strong><small>实收 {money(metrics.revenue)}</small></div>')
        channel_content = (f'<div class="dash-channel-bar" aria-hidden="true">{"".join(segments)}</div>'
                           f'<div class="dash-channel-grid">{"".join(cards)}</div>')
    else:
        channel_content = '<p>暂无渠道明细。导入含「销售渠道」的订单表后显示。</p>'
    st.html(f'<section class="dash-data-note"><h2 class="card-heading">渠道表现</h2>{channel_content}</section>')

    with st.container(key="dash-product-card", gap="small"):
        with st.container(key="dash-product-head", horizontal=True, horizontal_alignment="distribute",
                          vertical_alignment="center", gap="xsmall"):
            st.html('<h2 class="card-heading">商品排行</h2>', width="content")
            metric = "实收金额"
            if any(product.quantity is not None for product in products):
                if st.session_state.get("dashboard_rank") == "订单金额":
                    st.session_state.dashboard_rank = metric
                metric = segmented("商品排行指标", ("销量", "实收金额"), "dashboard_rank", "销量") or "销量"
        if not products:
            st.html('<p class="dash-empty">暂无商品明细。导入含「商品名称」的订单表后显示。</p>')
            return
        by_quantity = metric == "销量"
        if by_quantity:
            products.sort(key=lambda product: product.quantity if product.quantity is not None else -1, reverse=True)
        rows = []
        for rank, product in enumerate(products[:10], 1):
            if by_quantity:
                value = f"{product.quantity:,} 件" if product.quantity is not None else "未提供销量"
            else:
                value = money(Decimal(product.revenue_cents) / 100)
            rows.append(f'<li><span class="dash-rank" aria-hidden="true">{rank}</span>'
                        f'<div>{escape(product.name)}</div><strong>{value}</strong></li>')
        st.html(f'<ol class="dash-breakdown dash-product-ranking">{"".join(rows)}</ol>')
        if by_quantity and any(product.missing_quantity for product in products):
            st.html('<p class="dash-breakdown-note">销量仅统计订单表中已提供的数量。</p>')


def render():
    shop = STORES[current_shop()]
    with st.container(key="data-page", gap="small"):
        with st.container(key="dash-page-header", gap=None):
            title("经营看板")
            with st.container(key="dash-toolbar", horizontal=True, vertical_alignment="center", gap="small"):
                with st.container(key="dash-shop-picker", width="content"):
                    shop_selector("dashboard-shop", width=152)
                st.button("数据管理", key="manage-files", on_click=set_ui, kwargs={"file_panel": "manage"})
        now = business_now()
        selected = select_range(now.date())
        if selected is None:
            return
        start, end = selected
        duration = end - start + timedelta(days=1)
        days = query_business_metrics(shop, start - duration, end)
        current = summarize_metrics(value for day, value in days.items() if day >= start)
        previous = summarize_metrics(value for day, value in days.items() if day < start)
        render_overview(current, previous, start, end)
        render_refund_alert(shop, start, end)
        render_trend(shop, days, start, end, duration, now)
        render_sales_breakdowns(*query_sales_breakdowns(shop, start, end))


def close_dialog():
    set_ui(file_panel=None, refund_scope=None, last_import_notice=None, pending_import_delete=None)


def file_dialog():
    panel = st.session_state.file_panel
    heading = {"upload": "上传经营数据", "manage": "数据管理", "refunds": "退款明细"}[panel]
    st.dialog(heading, on_dismiss=close_dialog)(render_file_panel)()


def render_file_panel():
    shop = STORES[current_shop()]
    with st.container(key="file-panel", gap="small"):
        if st.session_state.file_panel == "refunds":
            render_refund_details(shop)
            return
        st.html(f'<p class="sheet-shop">当前店铺：{escape(shop)}</p>')
        if st.session_state.file_panel == "upload":
            render_upload(shop)
        else:
            render_import_history(shop)


def render_refund_details(shop):
    scope = st.session_state.get("refund_scope")
    if not scope or scope[0] != shop:
        return
    _, start, end = scope
    with st.container(key="refund-channel-tabs", gap=None):
        channel = segmented("退款渠道", ("全部", "线上", "到店"), "refund_channel", "全部", width="stretch")
    st.html(f'<p class="sheet-shop">当前店铺：{escape(shop)}</p>')
    refunds = query_refunds(shop, start, end)
    if channel and channel != "全部":
        refunds = [refund for refund in refunds if refund_channel_group(refund.channel) == channel]
    total = money(Decimal(sum(refund.amount_cents for refund in refunds)) / 100)
    rows = []
    for refund in refunds:
        when = date.fromisoformat(refund.day).strftime("%Y/%m/%d")
        if refund.at:
            when += f" {datetime.fromisoformat(refund.at):%H:%M}"
        metadata = [when, refund.channel or "渠道未提供"]
        if refund.from_order:
            metadata.append("订单日期")
        elif refund.order_id:
            metadata.append(f"订单 {refund.order_id}")
        title_text = f"订单 {refund.order_id}" if refund.from_order else f"退款 {refund.id}"
        rows.append(
            f'<li><div><strong>{escape(title_text)}</strong><small>{escape(" · ".join(metadata))}</small></div>'
            f'<span>{money(Decimal(refund.amount_cents) / 100)}</span></li>'
        )
    details = (f'<ul class="refund-detail-list">{"".join(rows)}</ul>' if rows
               else '<p class="refund-detail-empty">所选日期和渠道暂无退款。</p>')
    st.html(f'<p class="refund-detail-total">{date_label(start, end)} · {len(refunds)} 笔退款 · 合计 {total}</p>'
            f'{details}')


def render_upload(shop):
    st.html('<div class="sheet-file"><strong>导入订单</strong>'
            '<p>支持 CSV 和 .xlsx。必填订单号、日期、订单金额。添加下单时间可查看小时趋势；添加销售渠道、商品名称和数量可查看渠道和商品明细。</p>'
            '<strong>导入退款</strong><p>订单表中的退款金额会一并读取，按订单日期归集。也可单独上传含退款单号、退款日期、退款金额的退款表。</p>'
            '<strong>导入试做反馈</strong><p>表头需包含反馈日期、试做方案、观察结果。</p></div>')
    version = st.session_state.get("uploader_version", 0)
    with st.container(key="upload-shop", gap=None):
        file = st.file_uploader("选择数据文件", type=["csv", "xlsx"],
                                key=f"shop-file-{version}", label_visibility="collapsed")
    if file is not None:
        # Load the spreadsheet parser only when there is a file to read.
        from .order_import import OrderImportError, parse_business_upload

        name = Path(file.name).name
        try:
            kind, records = parse_business_upload(name, file.getvalue())
            if kind == "feedback":
                added = import_trial_feedback(shop, records)
                notice = f"{name} 导入 {added} 条试做反馈，跳过 {len(records) - added} 条重复记录。"
            elif kind == "refunds":
                added, skipped = import_refunds(shop, name, records)
                notice = f"{name} 导入 {added} 笔退款，跳过 {skipped} 笔重复退款。"
            else:
                added, filled, skipped = import_orders(shop, name, records)
                notice = f"{name}：导入 {added} 条订单，补齐 {filled} 条订单明细，跳过 {skipped} 条重复订单。"
                if refund_count := sum((order.refund_cents or 0) > 0 for order in records):
                    notice += f" 文件含 {refund_count} 笔订单退款。"
        except OrderImportError as error:
            st.error(str(error))
        except sqlite3.Error:
            st.error("写入经营数据失败，请稍后重新选择文件。")
        else:
            set_ui(uploader_version=version + 1, last_import_notice=(shop, notice))
            st.rerun()
        return
    result = st.session_state.get("last_import_notice")
    if result and result[0] == shop:
        st.success(result[1])


def render_import_history(shop):
    records = list_imports(shop, include_refunds=True)
    pending = st.session_state.get("pending_import_delete")
    if pending and pending[0] == shop:
        for import_id, name, timestamp, *_ in records:
            if pending == (shop, import_id, timestamp):
                render_delete_confirmation(shop, import_id, timestamp, name)
                return
    st.html(f'<div class="file-list-heading"><strong>导入记录</strong><span>{len(records)} 个文件</span></div>')
    if not records:
        empty("upload", "暂无导入记录", "当前店铺没有可管理的导入批次。")
    for import_id, name, timestamp, count, filled, refund_count in records:
        added = datetime.fromisoformat(timestamp).strftime("%m/%d %H:%M")
        summary = f"{count} 条新订单" + (f" · 补齐 {filled} 条订单明细" if filled else "")
        if refund_count:
            summary = f"{summary} · {refund_count} 笔退款" if count or filled else f"{refund_count} 笔退款"
        with st.container(key=f"file-row-{import_id}", horizontal=True, horizontal_alignment="distribute",
                          vertical_alignment="center", gap="xsmall", wrap=False):
            st.html(f'<div class="file-item">{icon("report")}<div>'
                      f'<strong>{escape(name)}</strong><small>{added} · {summary}</small></div></div>')
            st.button("删除数据", key=f"delete-{import_id}", width=34, on_click=set_ui,
                      kwargs={"pending_import_delete": (shop, import_id, timestamp)})


def render_delete_confirmation(shop, import_id, timestamp, name):
    with st.container(key="file-delete-confirm", gap="small"):
        st.html(f'<h3>确认删除这批数据？</h3><p>{escape(name)}</p>')
        st.caption("删除后，此批订单和退款将从经营统计中移除。")
        with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
            st.button("取消", key="cancel-file-delete", on_click=set_ui, kwargs={"pending_import_delete": None})
            if st.button("确认删除", key="confirm-file-delete", type="primary"):
                try:
                    delete_import(shop, import_id, timestamp)
                except sqlite3.Error:
                    st.error("删除失败，请重试。")
                else:
                    set_ui(pending_import_delete=None)
                    st.rerun()
