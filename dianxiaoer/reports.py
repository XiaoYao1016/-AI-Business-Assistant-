from datetime import date, datetime, timedelta
from decimal import Decimal
from html import escape
import json
import re

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from .chat import MODEL, qwen_client
from .data import STORES, current_shop, state
from .orders import (Metrics, SHOP_TIMEZONE, business_now, query_business_metrics,
                     query_order_times, query_trial_feedback)
from .plans import tool
from .ui import icon, set_ui


METRICS = ("实收销售额", "成交订单数", "实收客单价")
SECTIONS = (("trend-up", "今天的变化"), ("task", "今天做了什么"),
            ("search", "接下来验证什么"), ("chat", "试做效果"))
NO_FEEDBACK = "小二还没收到最新的数据反馈~"
NO_ACTION = "今天还没有记录经营调整"
NO_PLAN = "有试做计划后，小二会帮你整理要关注的指标"
ACTION = re.compile(r"^(?:已经|刚刚|确实|实际|已)(?:试卖|试做|调整|上架|推出|延长|更换|发布|完成)|"
                    r"^(?:试卖|试做|调整|上架|推出|延长|更换|发布|完成)了")
CONFIRMED = re.compile(r"^(?:确认|决定|确定)(?:先|要)?(?:试卖|试做|试行|尝试|采用)")
TRIAL_RESULT = re.compile(r"(?:试卖|试做|组合|套餐|活动|推广).{0,40}?(?:有(?:了)?成交|没(?:有)?成交|"
                          r"卖[出了]|售[出了]|成交了|收到了|有人到店|无人到店|顾客反馈)")
INFERENCE = re.compile(r"因为|由于|导致|说明|所以|因此|预计|估计|可能|应该|有望|带来|提升|增长|下降|涨跌")
CHOOSE_HIGHLIGHT = tool("choose_report_highlight", "在程序已计算的日报变化中选择一项最值得关注的指标。", {
    "metric": {"type": "string", "enum": list(METRICS)},
    "wording": {"type": "string", "enum": ["before_after", "difference_first"]},
})


def display_day(day):
    return f"{day.month}月{day.day}日"


def display_time(value):
    return value.strftime("%H:%M:%S" if value.second else "%H:%M")


def money(cents):
    value = f"{Decimal(cents) / 100:,.2f}".rstrip("0").rstrip(".")
    return f"¥{value}"


def metric_values(metrics):
    average = int(Decimal(str(metrics.average_order_value)) * 100) if metrics.order_count else None
    return metrics.revenue_cents, metrics.order_count, average


def metric_text(index, value):
    return f"{value:,} 单" if index == 1 else money(value)


def choose_highlight(candidates):
    fallback = max(candidates, key=lambda label: (bool(candidates[label]["difference"]),
                                                   candidates[label]["relative_change"] or 0))
    if len(candidates) == 1 or not any(item["difference"] for item in candidates.values()):
        return fallback, "before_after"
    from openai import APIError

    try:
        with qwen_client(timeout=12) as client:
            response = client.chat.completions.create(
                model=MODEL, tools=[CHOOSE_HIGHLIGHT], parallel_tool_calls=False,
                tool_choice={"type": "function", "function": {"name": "choose_report_highlight"}},
                extra_body={"enable_thinking": False},
                messages=[{"role": "system", "content": "从程序算好的同一时段变化中选一项最值得关注的指标。"
                           "结合当前值、差值和基数判断。选择先说对比数值（before_after）或先说差值（difference_first）。"
                           "仅调用 choose_report_highlight，不推测原因或新增指标。"},
                          {"role": "user", "content": json.dumps(candidates, ensure_ascii=False)}],
            )
        call = response.choices[0].message.tool_calls[0].function
        choice = json.loads(call.arguments)
        metric = choice.get("metric")
        if call.name == "choose_report_highlight" and isinstance(metric, str) and metric in candidates:
            return metric, choice.get("wording")
    except (APIError, StreamlitSecretNotFoundError, KeyError, IndexError, ValueError, TypeError, AttributeError):
        pass
    return fallback, "before_after"


def summarize_sales(shop, today):
    previous = today - timedelta(days=7)
    totals = query_business_metrics(shop, previous, today)
    current = totals.get(today)
    if current is None:
        return "今天还没收到经营数据", None
    times = query_order_times(shop, today, previous)
    count, first, latest = times.get(today, (0, None, None))
    other_count, other_first, other_latest = times.get(previous, (0, None, None))
    if (count == current.order_count and previous in totals and other_count == totals[previous].order_count
            and other_latest >= latest and max(first, other_first) < latest):
        start = max(first, other_first)
        comparable = query_business_metrics(shop, previous, today, time_window=(start, latest))
        zero = Metrics(0, 0)
        candidates = {}
        for index, (name, now, old) in enumerate(zip(METRICS, metric_values(comparable.get(today, zero)),
                                                       metric_values(comparable.get(previous, zero)))):
            if now is not None and old is not None:
                difference = now - old
                candidates[name] = {"today": metric_text(index, now), "previous": metric_text(index, old),
                                    "difference": difference, "change": metric_text(index, abs(difference)),
                                    "relative_change": abs(difference) / abs(old) if old else None}
        name, wording = choose_highlight(candidates)
        values = candidates[name]
        if values["difference"]:
            direction = "增加" if values["difference"] > 0 else "减少"
            if wording == "difference_first":
                change = f"{name}{direction} {values['change']}，从 {values['previous']} 变为 {values['today']}。"
            else:
                change = f"{name}从 {values['previous']} 变为 {values['today']}，{direction} {values['change']}。"
        else:
            change = f"{name}持平，均为 {values['today']}。"
        interval = f"{display_time(start)}–{display_time(latest)}"
        return f"{change}对比上周同一天（{display_day(previous)}）{interval} 的已入库订单。", latest
    return (f"今天实收 {money(current.revenue_cents)}，成交 {current.order_count:,} 单，"
            f"实收客单价 {metric_text(2, metric_values(current)[2])}。暂时没有可对比的历史数据。"), latest


def local_day(timestamp):
    if isinstance(timestamp, str):
        try:
            value = datetime.fromisoformat(timestamp)
        except ValueError:
            return None
        return value.astimezone(SHOP_TIMEZONE).date() if value.tzinfo else value.date()


def observation_text(text):
    parts = re.split(r"[，,。；;！？!?\r\n]+", text)
    observations = [part.strip() for part in parts if part.strip() and not INFERENCE.search(part)]
    return "，".join(observations[:2])[:88].rstrip("， ")


def chat_records(records, today):
    for record in records.values():
        for message in record["messages"]:
            if message["role"] != "user":
                continue
            submitted = local_day(message.get("submitted_at"))
            for sentence in re.findall(r"[^。！？!?\n]+[。！？!?]?", message["content"]):
                if sentence.endswith(("？", "?")):
                    continue
                text = re.sub(r"^(?:我们店|我们|我店|我|店里)\s*", "", sentence.strip().rstrip("。！!"))
                day = submitted
                if dated := re.match(r"^(今天|昨天|昨日|前天)\s*[，,]?\s*", text):
                    offset = {"今天": 0, "昨天": 1, "昨日": 1, "前天": 2}[dated[1]]
                    day = submitted - timedelta(days=offset) if submitted else None
                    text = text[dated.end():]
                elif dated := re.match(r"^(\d{4}-\d{2}-\d{2})\s*[，,]?\s*", text):
                    try:
                        day = date.fromisoformat(dated[1])
                    except ValueError:
                        continue
                    text = text[dated.end():]
                text = re.sub(r"^(?:我们店|我们|我店|我|店里)\s*", "", text).strip()
                if day is None or day > today or not text or text.endswith(("吗", "么", "怎么样")):
                    continue
                if found := TRIAL_RESULT.search(text):
                    if not re.search(r"如果|要是|假如|假设|是否|能否|有没有|想要|会不会|万一", text[:found.end()]):
                        if observed := observation_text(text):
                            yield day, "feedback", observed
                if ACTION.match(text):
                    yield day, "action", text.split("，", 1)[0][:50]
                elif CONFIRMED.match(text):
                    yield day, "plan", text.split("，", 1)[0][:50]


def summarize_trials(shop, data, today):
    recent = today - timedelta(days=6)
    records = data.chats.get(shop, {})
    goals = {
        (record_id, card["id"]): comparison.get("goal", "")
        for record_id, record in records.items() for message in record["messages"]
        if (comparison := message.get("comparison"))
        for card in comparison.get("plans", [])
    }
    tasks = [((task.get("conversation_id"), plan_id), task) for plan_id, task in data.todos.get(shop, {}).items()
             if not task["deleted"] and (task.get("conversation_id"), plan_id) in goals]
    notes = sorted(chat_records(records, today), key=lambda note: note[0], reverse=True)
    actions = [text for day, kind, text in notes if day == today and kind == "action"]
    actions.extend(task["name"] for _, task in tasks if task["completed"] and local_day(task.get("completed_at")) == today)
    action_copy = "".join(f"{text.rstrip('。')}。" for text in list(dict.fromkeys(actions))[:2]) or NO_ACTION

    verification = NO_PLAN
    chat_plan = next((text for day, kind, text in notes if day >= recent and kind in ("action", "plan")), "")
    if tasks or chat_plan:
        ranked = sorted(tasks, key=lambda pair: (local_day(pair[1].get("completed_at")) == today,
                                                  pair[1]["updated_at"]), reverse=True)
        goal = f"{goals[ranked[0][0]]} {ranked[0][1]['verify']}" if ranked else chat_plan
        metric = "实收客单价" if "客单价" in goal else "实收销售额" if "销售额" in goal or "营业额" in goal else "成交订单数"
        verification = f"试做前后各选一个同类时段，记录并对比{metric}。"

    results = [(day, f"「{trial}」试做，{clean}")
               for day, trial, observed in query_trial_feedback(shop, recent, today)
               if (clean := observation_text(observed))]
    results.extend((day, text) for day, kind, text in notes if kind == "feedback" and day >= recent)
    if results:
        day, observed = max(results, key=lambda result: result[0])
        relative = "今天" if day == today else "昨天" if day == today - timedelta(days=1) else ""
        feedback = f"{relative}（{display_day(day)}）{observed}。" if relative else f"{display_day(day)}{observed}。"
    else:
        feedback = NO_FEEDBACK
    return action_copy, verification, feedback


def build_report(shop, data, *, today=None):
    today = today or business_now().date()
    changes, latest = summarize_sales(shop, today)
    return {
        "shop": shop,
        "subtitle": f"{shop} · {display_day(today)}" + (f" · 最新订单 {display_time(latest)}" if latest else ""),
        "sections": (changes, *summarize_trials(shop, data, today)),
    }


def close_report():
    set_ui(daily_report_open=False, daily_report=None)


def open_report():
    set_ui(daily_report_open=True, daily_report=None)


@st.dialog("今日经营日报", width=334, on_dismiss=close_report)
def report_dialog():
    shop = STORES[current_shop()]
    with st.container(key="daily-report-dialog", gap=None):
        receipt = st.empty()
        report = st.session_state.get("daily_report")
        if report is None or report["shop"] != shop:
            receipt.html('<article class="daily-receipt"><header><div class="daily-receipt-title">今日经营日报</div></header>'
                         '<div class="daily-receipt-body daily-receipt-pending" role="status">'
                         f'{icon("report")}<p>小二正在整理经营日报，请稍后～</p></div>'
                         '<div class="daily-receipt-edge" aria-hidden="true"></div></article>')
            report = build_report(shop, state())
            st.session_state.daily_report = report
        sections = "".join(
            f'<section class="daily-receipt-section"><h3>{icon(symbol)}{name}</h3><p>{escape(text)}</p></section>'
            for (symbol, name), text in zip(SECTIONS, report["sections"])
        )
        receipt.html(f'<article class="daily-receipt"><header><div class="daily-receipt-title">今日经营日报</div>'
                f'<p>{escape(report["subtitle"])}</p></header><div class="daily-receipt-body">{sections}</div>'
                '<div class="daily-receipt-edge" aria-hidden="true"></div></article>')
