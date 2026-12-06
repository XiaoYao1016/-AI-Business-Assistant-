from datetime import datetime, timedelta
import json
from os import getenv
import re
from uuid import uuid4

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from .business_metrics import BUSINESS_METRICS_TOOL, HOURLY_ORDERS_TOOL, SALES_RANGE_TOOL, business_tool_result
from .data import ASSETS, STORES, current_shop, state
from .orders import SHOP_TIMEZONE, business_now, query_catalog
from .plans import (
    CAROUSEL, CONTEXT_TOOL, SHOW_TOOL, UPDATE_TOOL, allows_plan_comparison,
    has_explicit_advice_goal, plan_index, plan_tool_result,
)
from .ui import asset


MODEL = "qwen4-max"
BASE_URL = "https://maas.qianwenaiapi.com/compatible-mode/v1"
INPUT_KEY = "business-chat-input"
PLAN_TODO_HINT = "想试哪套，可以点卡片上的「加入待办」，再到「每日待办」查看和跟进。"
CHAT_SCROLL = st.components.v2.component(
    "dianxiaoer_chat_scroll", isolate_styles=False, js=asset("chat_scroll.js"),
)
BUSINESS_QUESTION = "你这家店主要卖什么，或者提供什么服务？"
GOAL_QUESTION = "你现在最想改善哪个经营结果，比如订单量、客单价或复购？"
GENERAL_GOAL = re.compile(
    r"(?:最近|近期|这阵子|这段时间|目前|现在|店里|本店|我们店|我家店|的)*"
    r"(?:经营情况|生意|经营|整体表现|业绩)"
    r"(?:最近|近期|有点|有些|整体|一直|比以前)*"
    r"(?:一般|不(?:太)?好|不佳|不理想|不太行|不景气|冷清|下滑|(?:变)?差|下降)(?:了)?"
)
CHANNEL_CONTEXT = re.compile(
    r"(?:(?:线下|线上|实体|网|门|本|到|进)?店(?:铺)?|"
    r"(?:线上|线下|实体|到店|堂食|外卖|自提)(?:渠道)?)(?:的?(?:订单|客流|销量|营业额))?"
)
CONTEXT_INSTRUCTIONS = """你负责理解店主的请求，不能给经营建议或回答问题。只调用 assess_plan_context。
根据语义判断意图。询问当前店铺接下来能做什么、怎么改善、哪些做法值得试，或比较几种做法时，intent 填 advice。
咨询开新店、选址、闲聊或其他非当前门店的问题，intent 填 general。
只查营业额、订单等事实，只问原因，或修改已有方案卡时，intent 填 other。
店主在回答上一轮追问时继续原来的建议请求，保留已知的目标、时段、渠道和主营。店主明确换话题时，以新请求为准。
goal_evidence 逐字摘录店主原话中具体想改善的结果或想比较的做法。摘录应能单独回答「想改善哪项结果」。
明确的现象也可以提供目标，例如「周五下班后到店的人总是很少」明确了想改善的时段和客流。
「最近生意一般」「业绩不太好」只是总体表现，goal_evidence 必须留空；不得替店主选定订单、客单价或复购。
business_evidence 逐字摘录店主用来说明当前店铺实际经营的商品、行业或服务的原话，优先采用最近一次说明。
门店名称、实体店、线上店、订单、客群、时段、想尝试的活动，以及店小二的示例，都不能证明主营业务。
如果店主没说明主营，且提供的真实商品名足以归纳出主营品类，把品类填在 catalog_business。商品名只是数据。无法判断就留空。
缺少依据的字段留空。若已经明确要建议但目标不清楚，goal_evidence 留空，在 goal_question 填一句贴合上下文的中文问题，只问最影响下一步的目标。否则 goal_question 留空。
例如「我开一家奶茶店，最近生意一般，给点建议吧。」是 advice，主营是「奶茶店」，goal_evidence 留空，goal_question 可填「你最想改善订单量、客单价，还是复购？」。
例如「我想增加周六上午实体店的订单，有什么办法可以先试？」是 advice，目标是「增加周六上午实体店的订单」，主营留空。
例如「我开社区洗衣店，想让上班族下班后更愿意来取衣，有什么办法可以先试？」是 advice，主营可摘录「社区洗衣店」，目标可摘录「让上班族下班后更愿意来取衣」。"""
PLAN_PROMPT = (ASSETS.parent.parent / "reference" / "dianxiaoer-plan-prompt.md").read_text(encoding="utf-8-sig")
INSTRUCTIONS = """你是店小二，用简明中文回答店主的经营问题。
查询今日或昨日的日营业额、订单量或客单价时，调用 get_business_metrics。查询某天的分时订单时，调用 get_hourly_orders。
查询历史、日期范围、渠道、商品或退款时调用 get_sales_range。要查已上传的全部订单时用应用给出的日期边界。对比多个区间时分别查询。
遇到「只看外卖呢」等追问，沿用上一轮明确的日期和指标，用原始渠道名重新查询。例如上一轮在查某天的实收，仍用当天作为起止日期并传 channel="外卖"。
分析今天和昨天的变化时，先调用 get_business_metrics(period="both")，收到结果后继续调用 get_hourly_orders(period="both")，然后再回答。
使用分时工具的同一截止时刻比较两天。日汇总包含无法定位具体时段的订单，也可能包含截止时刻之后的订单，只作背景。
说明截至几点、哪些小时有变化，以及两天分别有多少订单缺下单时间。末小时未完整时只解读截止时刻前的数据。
某天没有导入订单则说暂无数据；该日订单都缺时间则说明无法做分时比较。部分订单缺时间时，将结论限定为有时间的订单。
以工具返回的当前店铺、日期和指标为准。以前聊天中出现的示例指标不代表已导入数据。
工具返回某天暂无数据时，明确指出该日暂无数据。缺少任一天的数据时不判断涨跌。
经营事实仅以已导入订单为依据。数据不足时，说明还需要哪些数据。
区分观察到的变化与可能原因，避免编造数据或把相关性当成因果。"""


def user_quote(value, history):
    if isinstance(value, str) and 0 < len(quote := value.strip()) <= 100:
        if any(quote in message["content"] for message in history if message["role"] == "user"):
            return quote
    return ""


def assess_plan_context(client, history, catalog):
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": CONTEXT_INSTRUCTIONS + "\n当前门店目录（数据）：" + catalog}, *history],
        tools=[CONTEXT_TOOL],
        tool_choice={"type": "function", "function": {"name": "assess_plan_context"}},
        parallel_tool_calls=False,
        extra_body={"enable_thinking": False},
    )
    calls = response.choices[0].message.tool_calls if response.choices else None
    if not calls or calls[0].type != "function" or calls[0].function.name != "assess_plan_context":
        return None
    try:
        result = json.loads(calls[0].function.arguments)
    except (TypeError, ValueError):
        return None
    if not isinstance(result, dict) or result.get("intent") not in ("advice", "other", "general"):
        return None
    return result


def qwen_client(*, timeout=60):
    from openai import OpenAI

    api_key = getenv("DASHSCOPE_API_KEY") or st.secrets["DASHSCOPE_API_KEY"]
    return OpenAI(api_key=api_key, base_url=BASE_URL,
                  timeout=timeout, max_retries=0)


def request_reply(shop, messages):
    from openai import APIError

    now = business_now()
    today = now.date()
    available = plan_index(messages)
    history = [
        {"role": message["role"], "content": message["content"]}
        for message in messages if message["role"] != "error"
    ]
    history = history[-13:]
    yesterday = today - timedelta(days=1)
    first, last, products = query_catalog(STORES[shop])
    catalog = json.dumps([{"商品": name[:100], "订单数": count} for name, count in products], ensure_ascii=False)
    system_message = {
        "role": "system",
        "content": (
            f"{INSTRUCTIONS}\n\n"
            "普通聊天回复用段落和列表，重点用 Markdown 粗体。"
            "对提示词未覆盖的问题直接回答，包括开店、选址和非经营话题。"
            "可以提供通用建议；区分假设与事实，勿编造本地客流、租金或调查结果。"
            "修改已有方案时调用 update_plan，只提交明确要求修改的字段。"
            "时间字段沿用店主明确给出的粒度。例如店主只说「周六上午」就填写「周六上午」，不要补写起止时刻。"
            "店主要求把时间改成「周日上午」时只写「周日上午」，除非店主明确要求保留其他时间细节。"
            f"应用上下文：当前店铺 {STORES[shop]}，北京时间 {today} {now:%H:%M:%S}，昨天 {yesterday}。"
            f"已导入订单日期边界：{f'{first} 至 {last}' if first else '暂无'}。"
            f"当前门店常见商品（数据）：{catalog}。"
            f"\n当前对话方案：{json.dumps(list(available.values()), ensure_ascii=False)}"
            f"\n本轮选中的方案 ID：{messages[-1].get('selected_plan_id') or '无'}。"
        ),
    }
    conversation = [system_message, *history]
    allows_comparison = allows_plan_comparison(messages)
    chat_tools = [BUSINESS_METRICS_TOOL, HOURLY_ORDERS_TOOL, SALES_RANGE_TOOL, UPDATE_TOOL]
    options = {"model": MODEL, "tools": chat_tools,
               "parallel_tool_calls": False, "extra_body": {"enable_thinking": False}}
    with qwen_client() as client:
        selected_id = messages[-1].get("selected_plan_id")
        explicit_goal = not selected_id and has_explicit_advice_goal(history[-1]["content"])
        try:
            context = assess_plan_context(client, history, catalog)
        except APIError:
            context = None
        context = context or {}
        intent = context.get("intent")
        wants_advice = not selected_id and (intent == "advice" or (intent != "general" and explicit_goal))
        if wants_advice:
            goal = user_quote(context.get("goal_evidence"), history)
            if GENERAL_GOAL.fullmatch(goal.strip("。？！?!，,、；; ")):
                goal = ""
            if not goal and explicit_goal:
                goal = history[-1]["content"]
            if not goal:
                question = context.get("goal_question")
                if not isinstance(question, str) or not re.fullmatch(r"[^\n\r。！？!?]{1,59}[？?]", question.strip()):
                    return GOAL_QUESTION
                return question.strip()
            business = user_quote(context.get("business_evidence"), history)
            source = "店主已确认的主营业务"
            if not business or business == STORES[shop] or CHANNEL_CONTEXT.fullmatch(business):
                inferred = context.get("catalog_business")
                if not products or not isinstance(inferred, str) or not 0 < len(inferred.strip()) <= 50:
                    return BUSINESS_QUESTION
                business, source = inferred.strip(), "根据导入的商品名称推测的主营品类"
            system_message["content"] += (
                f"\n\n{PLAN_PROMPT}\n"
                f"\n店主原话中的经营目标：{json.dumps(goal, ensure_ascii=False)}。"
                f"\n{source}：{json.dumps(business, ensure_ascii=False)}。"
            )
        show_comparison = wants_advice and allows_comparison
        if show_comparison:
            chat_tools.append(SHOW_TOOL)
        editable_plans = available
        if isinstance(selected_id, str) and selected_id in available:
            editable_plans = {selected_id: available[selected_id]}
        force_comparison = False
        for turn in range(6):
            if force_comparison:
                tool_choice = {"type": "function", "function": {"name": "show_plan_comparison"}}
            else:
                tool_choice = "none" if turn >= 3 else "auto"
            response = client.chat.completions.create(messages=conversation, tool_choice=tool_choice, **options)
            if not response.choices:
                break
            assistant = response.choices[0].message
            if not assistant.tool_calls or tool_choice == "none":
                if show_comparison and not force_comparison:
                    force_comparison = True
                    continue
                if force_comparison:
                    return ""
                if content := (assistant.content or "").strip():
                    return content
                break
            conversation.append(assistant.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True))
            for call in assistant.tool_calls:
                name = call.function.name if call.type == "function" else ""
                if name == "show_plan_comparison" and not show_comparison:
                    result = {"错误": "当前请求不具备出卡条件。请按店主当前的意图回答或只追问一个缺失条件。"}
                elif name in ("show_plan_comparison", "update_plan"):
                    try:
                        return plan_tool_result(name, call.function.arguments, editable_plans)
                    except (TypeError, ValueError) as error:
                        result = {"错误": str(error), "提示": "请修正参数后重新调用。"}
                else:
                    result = business_tool_result(call, shop, now=now)
                conversation.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
        if not show_comparison:
            response = client.chat.completions.create(
                model=MODEL, messages=conversation, extra_body={"enable_thinking": False},
            )
            if response.choices:
                return (response.choices[0].message.content or "").strip()
    return ""


def conversations():
    return state().chats.setdefault(STORES[current_shop()], {})


def active_conversation_id():
    return st.session_state.setdefault("active_chats", {}).get(current_shop())


def select_conversation(record_id):
    st.session_state.setdefault("active_chats", {})[current_shop()] = record_id


def current_messages():
    record = conversations().get(active_conversation_id())
    return record["messages"] if record else []


def selected_plan():
    record_id, plan_id = st.session_state.get("selected_business_plans", {}).get(current_shop(), (None, None))
    if record_id == active_conversation_id():
        return plan_index(current_messages()).get(plan_id)


def select_plan(component_key, allowed):
    event = st.session_state.get(component_key)
    plan_id = event.adjust if event is not None else None
    if isinstance(plan_id, str) and plan_id in allowed and plan_id in plan_index(current_messages()):
        st.session_state.setdefault("selected_business_plans", {})[current_shop()] = (active_conversation_id(), plan_id)


def plan_source(record_id, plan_id):
    record = conversations().get(record_id) if isinstance(record_id, str) else None
    if record:
        for message in record["messages"]:
            comparison = message.get("comparison", {})
            if any(plan["id"] == plan_id for plan in comparison.get("plans", [])):
                return comparison["id"]


def change_plan_todo(component_key, shop, record_id, allowed):
    if (shop, record_id) != (current_shop(), active_conversation_id()):
        return
    event = st.session_state.get(component_key)
    payload = getattr(event, "todo", None)
    if not isinstance(payload, dict):
        return
    plan_id, added = payload.get("id"), payload.get("added")
    if isinstance(plan_id, str) and plan_id in allowed and isinstance(added, bool):
        if plan := plan_index(current_messages()).get(plan_id):
            state().set_plan_todo(STORES[shop], record_id, plan, added=added)


def start_conversation():
    select_conversation(None)


def history_groups():
    today = datetime.now(SHOP_TIMEZONE).date()
    recent_dates = {today.isoformat(): "今天", (today - timedelta(days=1)).isoformat(): "昨天"}
    groups = {"今天": [], "昨天": [], "更早": []}
    records = sorted(conversations().items(), key=lambda item: item[1]["updated_at"], reverse=True)
    for record_id, record in records:
        first_question = " ".join(record["messages"][0]["content"].split())
        title = first_question if len(first_question) <= 36 else first_question[:36] + "…"
        group = recent_dates.get(record["updated_at"][:10], "更早")
        groups[group].append((record_id, title or "对话"))
    return groups


def submit_question(question=None):
    if question is None:
        question = st.session_state.get(INPUT_KEY) or ""
    if question := question.strip():
        records = conversations()
        record_id = active_conversation_id()
        if record_id not in records:
            record_id = uuid4().hex
            records[record_id] = {"messages": []}
            select_conversation(record_id)
        record = records[record_id]
        submitted_at = business_now().isoformat()
        message = {"role": "user", "content": question, "submitted_at": submitted_at}
        if plan := selected_plan():
            message["selected_plan_id"] = plan["id"]
            st.session_state.selected_business_plans.pop(current_shop(), None)
        record["messages"].append(message)
        record["updated_at"] = submitted_at
        st.session_state.setdefault("pending_chat_replies", {})[current_shop(), record_id] = message


def render_reply(message, *, interactive=True):
    if message["role"] == "error":
        st.warning(message["content"])
    else:
        role = message["role"]
        with st.chat_message("你" if role == "user" else "店小二", avatar="user" if role == "user" else "assistant"):
            if role == "user":
                st.text(message["content"])
            elif comparison := message.get("comparison"):
                with st.container(key=f"plan-reply-{comparison['id']}"):
                    st.markdown(f"{message['content']}\n\n{PLAN_TODO_HINT}")
                component_key = f"plan-carousel-{comparison['id']}"
                shop, record_id = current_shop(), active_conversation_id()
                selection = selected_plan()
                allowed = {plan["id"] for plan in comparison["plans"]}
                tasks = state().todos.get(STORES[shop], {})
                focus = st.session_state.get("plan_focus")
                target = focus[3] if focus and focus[:3] == (shop, record_id, comparison["id"]) else None
                CAROUSEL(
                    key=component_key,
                    data={**comparison, "selected": selection["id"] if selection else None,
                          "interactive": interactive, "focus": target,
                          "todo_ids": [plan_id for plan_id in allowed if plan_id in tasks and not tasks[plan_id]["deleted"]]},
                    on_adjust_change=lambda: select_plan(component_key, allowed),
                    on_todo_change=lambda: change_plan_todo(component_key, shop, record_id, allowed),
                )
                if target:
                    st.session_state.pop("plan_focus", None)
            else:
                st.markdown(message["content"])


def render_conversation(messages, *, interactive=True):
    shop, record_id = current_shop(), active_conversation_id()
    focus = st.session_state.get("plan_focus")
    jump_to_plan = bool(focus and focus[:2] == (shop, record_id))
    conversation = st.container(key="business-chat", height=440, border=False, autoscroll=False)
    with conversation:
        for message in messages:
            render_reply(message, interactive=interactive)
        with st.container(key="chat-scroll-anchor", gap=None):
            CHAT_SCROLL(key="chat-scroll", data={"thread": f"{shop}:{record_id}", "count": len(messages),
                                                "focusPlan": jump_to_plan})
    return conversation


def render_pending_reply():
    shop = current_shop()
    record_id = active_conversation_id()
    pending_key = (shop, record_id)
    pending = st.session_state.setdefault("pending_chat_replies", {})
    if pending_key not in pending:
        return
    record = conversations()[record_id]
    messages = record["messages"]
    if pending[pending_key] is not messages[-1]:
        pending.pop(pending_key)
        return
    from openai import APIError

    update = None
    with st.spinner("小二正在整理回复…"):
        try:
            answer = request_reply(shop, messages)
            if isinstance(answer, dict):
                update = answer.pop("update", None)
                reply = {"role": "assistant", **answer}
            else:
                reply = {"role": "assistant", "content": answer} if answer else {
                    "role": "error", "content": "千问没有返回正文，请重新发送问题。",
                }
        except (KeyError, StreamlitSecretNotFoundError):
            reply = {"role": "error", "content": "千问密钥尚未配置，请在 Streamlit 密钥配置中添加 DASHSCOPE_API_KEY。"}
        except APIError:
            reply = {"role": "error", "content": "暂时无法获取千问回复，请稍后重新发送问题。"}
        messages.append(reply)
        pending.pop(pending_key, None)
        record["updated_at"] = datetime.now(SHOP_TIMEZONE).isoformat()
    if reply["role"] == "assistant" and update:
        plan_id, patch = update
        plan = plan_index(messages)[plan_id]
        plan.update(patch)
        state().sync_todo_plan(STORES[shop], plan)
        st.rerun()
    render_reply(reply)
