from html import escape

import streamlit as st

from . import chat
from .data import ASSETS, STORES, current_shop, state
from .ui import icon, navigate, segmented, set_ui, title


FILTERS = ("待完成", "已完成", "已删除")


def open_page():
    navigate("todos")
    set_ui(todo_filter=FILTERS[0])


def close_create():
    set_ui(todo_create_open=False)


@st.dialog("新建待办", on_dismiss=close_create)
def create_dialog():
    shop = STORES[current_shop()]
    with st.form("create-todo", border=False):
        name = st.text_area("待办内容", key="todo-create-name", max_chars=80, height=112,
                            label_visibility="collapsed", placeholder="输入待办内容").strip()
        if st.form_submit_button("创建待办", type="primary", width="stretch"):
            if not name:
                st.error("请输入待办事项。")
            else:
                state().create_todo(shop, name)
                close_create()
                set_ui(todo_filter=FILTERS[0])
                st.rerun()


def open_source(record_id, plan_id):
    if comparison_id := chat.plan_source(record_id, plan_id):
        chat.select_conversation(record_id)
        set_ui(plan_focus=(current_shop(), record_id, comparison_id, plan_id))
        navigate("home")


def render_summary(shop, items):
    active = [item for item in items if not item["deleted"]]
    completed = sum(item["completed"] for item in active)
    pending = len(active) - completed
    if pending:
        heading = f"还有 {pending} 项待完成"
    else:
        heading = "待办都完成啦" if completed else "暂无待办"
    copy = f"已完成 {completed} 项 · 共 {len(active)} 项" if active else "手动创建或从方案卡加入待办。"
    with st.container(key="todo-summary", gap=None):
        st.html(f'<div class="todo-summary-copy"><span class="todo-shop">{escape(shop)}</span>'
                f'<h2>{heading}</h2><p>{copy}</p></div>')
        with st.container(key="todo-summary-image"):
            st.image(str(ASSETS / "todo-mascot.png"), width="stretch")


def render_task(shop, plan_id, item):
    with st.container(key=f"todo-row-{plan_id}", gap=None):
        if not item["deleted"]:
            completed = item["completed"]
            st.button(
                "已完成" if completed else "标记完成", width=30,
                key=f"todo-{'done' if completed else 'complete'}-{plan_id}", disabled=completed,
                on_click=state().change_todo, args=(shop, plan_id, "complete"),
            )
        with st.container(key=f"todo-task-copy-{plan_id}", gap=None):
            meta = ' · '.join(filter(None, (item["time"], item["channel"])))
            st.html(f'<p class="todo-task-title">{escape(item["name"])}</p>'
                    + (f'<p class="todo-task-meta">{escape(meta)}</p>' if meta else ""))
        record_id = item.get("conversation_id")
        if record_id and chat.plan_source(record_id, plan_id):
            st.button("查看原方案", key=f"todo-source-{plan_id}", type="tertiary",
                      on_click=open_source, args=(record_id, plan_id))
        action, label = ("restore", "恢复") if item["deleted"] else ("delete", "删除")
        st.button(label, key=f"todo-{action}-{plan_id}", width=32,
                  on_click=state().change_todo, args=(shop, plan_id, action))


def render():
    shop = STORES[current_shop()]
    items = state().todos.get(shop, {})
    with st.container(key="todo-page", gap=None):
        with st.container(key="todo-bar", gap=None):
            st.button("返回首页", key="todo-back", width=40, on_click=navigate, args=("home",))
            title("每日待办")
        with st.container(key="todo-content", gap=None):
            render_summary(shop, items.values())
            with st.container(key="todo-filters"):
                selected = segmented("待办状态", FILTERS, "todo_filter", FILTERS[0], "stretch") or FILTERS[0]
            visible = [
                (plan_id, item) for plan_id, item in items.items()
                if selected == ("已删除" if item["deleted"] else "已完成" if item["completed"] else "待完成")
            ]
            if visible:
                with st.container(key="todo-list", gap=None):
                    for plan_id, item in visible:
                        render_task(shop, plan_id, item)
            else:
                st.html(f'<div class="todo-empty">{icon("task")}<p>暂无{selected}的待办</p></div>')
