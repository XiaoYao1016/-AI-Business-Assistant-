import json
import re
from uuid import uuid4

import streamlit as st

from .data import ASSETS


TIERS = ("轻量试做", "适度调整", "集中投入")
FIELDS = ("name", "tier", "action", "time", "channel", "preparation", "expectation", "verify")
FIELD_PROPERTIES = {field: {"type": "string", "maxLength": 50} for field in FIELDS}
FIELD_PROPERTIES["tier"] = {"type": "string", "enum": list(TIERS), "maxLength": 50}
FIELD_PROPERTIES["time"]["description"] = "方案所改善的经营时段，沿用店主给出的时段。提前通知或准备的时间写在具体做法或准备事项。"
FIELD_PROPERTIES["channel"]["description"] = "方案所改善的交易或服务渠道。到店服务填实体店。微信、短信等提醒方式写在具体做法。"
ADVICE_REQUEST = re.compile(
    r"有什么(?:办法|建议|做法)|给.{0,3}(?:点|些|个)建议|怎么(?:做|办|试|才能|增加|提升|提高|改善|降低|减少)|"
    r"如何(?:增加|提升|提高|改善|降低|减少)|值得.{0,5}试"
)
BUSINESS_GOAL = re.compile(r"(?:增加|提升|提高|改善|降低|减少|稳定).{0,28}(?:订单|客流|营业额|销售|销量|客单价|转化|复购|退款|成本|利润)")


def allows_plan_comparison(messages):
    latest = messages[-1]
    return not (latest.get("selected_plan_id") or re.search(r"不要.{0,4}卡|不用.{0,4}卡|别.{0,4}卡", latest["content"]))


def has_explicit_advice_goal(text):
    return bool(ADVICE_REQUEST.search(text) and BUSINESS_GOAL.search(text))


def tool(name, description, properties):
    return {"type": "function", "function": {
        "name": name, "description": description, "parameters": {
            "type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False,
        },
    }}


CONTEXT_TOOL = tool("assess_plan_context", "识别当前请求的意图，并找出店主已说明的经营目标和主营业务。", {
    "intent": {"type": "string", "enum": ["advice", "other", "general"]},
    "goal_evidence": {"type": "string", "maxLength": 100},
    "business_evidence": {"type": "string", "maxLength": 100},
    "catalog_business": {"type": "string", "maxLength": 50},
    "goal_question": {"type": "string", "maxLength": 60},
})

SHOW_TOOL = tool("show_plan_comparison", "店主寻求建议，且目标和当前店铺的主营业务均已明确时，展示推荐语和可横滑的方案卡。", {
    "goal": {"type": "string", "maxLength": 50},
    "recommendation": {"type": "string", "maxLength": 160},
    "plans": {"type": "array", "minItems": 2, "items": {
        "type": "object", "properties": FIELD_PROPERTIES, "required": list(FIELDS),
        "additionalProperties": False,
    }},
})
UPDATE_TOOL = tool("update_plan", "按方案 ID 原位更新已有卡片，只填店主要求调整的字段。", {
    "plan_id": {"type": "string"},
    "patch": {"type": "object", "properties": FIELD_PROPERTIES, "additionalProperties": False},
})


def validate_text(value, field, limit=50):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} 须为非空文本，最多 {limit} 个字符。")
    return value.strip()


def validate_fields(fields, *, partial=False):
    if not isinstance(fields, dict) or not fields or set(fields) - set(FIELDS):
        raise ValueError("方案字段无效。")
    if not partial and set(fields) != set(FIELDS):
        raise ValueError("每套方案必须填写全部字段。")
    values = {field: validate_text(value, field) for field, value in fields.items()}
    if "tier" in values and values["tier"] not in TIERS:
        raise ValueError("tier 须为轻量试做、适度调整或集中投入。")
    return values


def plan_index(messages):
    return {plan["id"]: plan for message in messages if message["role"] == "assistant"
            for plan in message.get("comparison", {}).get("plans", [])}


def plan_tool_result(name, raw_args, available):
    args = json.loads(raw_args)
    if not isinstance(args, dict):
        raise ValueError("工具参数须为对象。")
    if name == "show_plan_comparison":
        if set(args) != {"goal", "recommendation", "plans"}:
            raise ValueError("请提供目标、推荐语和方案。")
        goal = validate_text(args["goal"], "goal")
        recommendation = validate_text(args["recommendation"], "recommendation", 160)
        cards = args["plans"]
        if not isinstance(cards, list) or len(cards) < 2:
            raise ValueError("请提供至少两套方案。")
        cards = [{"id": uuid4().hex, **validate_fields(card)} for card in cards]
        return {"content": recommendation, "comparison": {"id": uuid4().hex, "goal": goal, "plans": cards}}
    if set(args) != {"plan_id", "patch"}:
        raise ValueError("请提交方案 ID 和要改的字段。")
    plan_id = args["plan_id"]
    if not isinstance(plan_id, str) or plan_id not in available:
        raise ValueError("该方案不在当前对话中，请确认要调整哪套。")
    patch = validate_fields(args["patch"], partial=True)
    return {"content": f"已更新「{patch.get('name', available[plan_id]['name'])}」。",
            "update": (plan_id, patch)}


CAROUSEL = st.components.v2.component(
    "dianxiaoer_plan_carousel", html='<section aria-label="试做方案"></section>',
    css=(ASSETS / "plan_carousel.css").read_text(encoding="utf-8"),
    js=(ASSETS / "plan_carousel.js").read_text(encoding="utf-8"),
)
