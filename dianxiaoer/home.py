from datetime import datetime
from html import escape
import re
from time import monotonic

import streamlit as st

from . import chat, reports, todos
from .data import state
from .profile import avatar_art, profile_name
from .ui import asset, empty, icon, navigate, return_header, set_ui, shop_selector, svg_image, title


TOPICS = (
    ("最近生意<br>怎么样？", "小二帮你梳理<strong>销售、订单和商品表现</strong>，看看有哪些变化值得关注。",
     ("最近销售表现如何？", "有哪些变化值得关注？", "接下来可以怎么做？")),
    ("销售额<br>为何下降？", "是<strong>订单变少、客单价降低</strong>，还是部分商品表现变化？让小二帮你找找原因。",
     ("哪个环节变化最大？", "哪些商品影响最多？", "可以采取哪些改善措施？")),
    ("哪些商品<br>值得关注？", "找出<strong>卖得好的、增长快的</strong>，以及需要调整的商品，为下一步经营提供参考。",
     ("哪些商品卖得最好？", "哪些商品增长更快？", "哪些商品需要调整？")),
)
MASCOT_LABELS = ("小二正在整理经营小票", "小二拿着放大镜分析经营问题", "小二举起经营图表给出建议")
SETTINGS = {
    "账户与权益": (("plans", "购买套餐"), ("points", "我的积分"), ("orders", "我的订单")),
    "管理": (("feedback", "我的反馈"),),
    "账号与安全": (("password", "设置登录密码"), ("cancel", "账号注销")),
    "关于应用": (("version", "版本号"), ("agreement", "用户协议"), ("privacy", "隐私政策")),
}
SETTING_DETAILS = {
    "plans": ("当前套餐：体验版", "套餐信息即将上线。"),
    "points": ("当前积分  0", "暂无积分记录"),
    "orders": ("", "暂无订单"),
    "password": ("登录密码", "体验账号暂不支持设置密码。"),
    "cancel": ("账号注销", "体验账号暂不支持注销。"),
    "agreement": ("用户协议", "协议内容待补充。"),
    "privacy": ("隐私政策", "隐私政策内容待补充。"),
}


def choose_topic(index):
    set_ui(topic=index, topic_at=monotonic())


def show_placeholder(feature):
    st.toast(f"{feature}暂未开放")


def upload():
    set_ui(file_panel="upload")


def open_drawer():
    set_ui(drawer=True, topic_at=monotonic())


def close_drawer():
    set_ui(drawer=False, topic_at=monotonic())


def new_conversation():
    chat.start_conversation()
    choose_topic(0)
    navigate("home")


def open_conversation(record_id):
    chat.select_conversation(record_id)
    navigate("home")


def open_messages():
    set_ui(messages=True)


@st.fragment(run_every=4.8)
def render_topics(interactive=True):
    if interactive and chat.current_messages():
        st.rerun()

    now = monotonic()
    index = st.session_state.get("topic", 0)
    started = st.session_state.setdefault("topic_at", now)
    steps = int((now - started) / 4.8)
    if steps and interactive:
        index = (index + steps) % len(TOPICS)
        set_ui(topic=index, topic_at=started + steps * 4.8)

    headline, summary, questions = TOPICS[index]
    mascot = asset("mascot.svg").replace(
        'aria-label="小二正在整理经营小票"', f'aria-label="{MASCOT_LABELS[index]}"'
    ).replace('mascot-pose active', 'mascot-pose').replace(
        f'class="mascot-pose" data-pose="{index}"',
        f'class="mascot-pose active" data-pose="{index}"',
    )
    mascot = mascot.replace("</svg>", "<style>.mascot-pose{display:none}.mascot-pose.active{display:inline}</style></svg>")
    st.html(
        f'<div class="topic-lead">{svg_image(mascot, "receipt-mascot", MASCOT_LABELS[index])}'
        f'<div class="card-kicker">{icon("sparkle")}小二洞察</div>'
        f'<h1>{headline}</h1></div><p class="topic-summary">{summary}</p>'
    )
    for number, question in enumerate(questions):
        st.button(question, key=f"question-{number}", width="stretch",
                  on_click=chat.submit_question, args=(question,), disabled=not interactive)
    with st.container(key="topic-dots"):
        cols = st.columns(3, gap=None)
        for number, column in enumerate(cols):
            column.button(f"话题{number + 1}", key=f"topic-dot-{number}",
                          type="primary" if index == number else "secondary",
                          on_click=choose_topic, args=(number,), disabled=not interactive)


def render(interactive=True):
    can_submit = interactive and st.session_state.get("storage_ready", False)
    with st.container(key="home"):
        header = st.columns((1, 6), vertical_alignment="center", gap=None)
        header[0].button("菜单", key="open-menu", on_click=open_drawer, disabled=not interactive)
        with header[1]:
            title("店小二")
        messages = chat.current_messages()
        if messages:
            conversation = chat.render_conversation(messages, interactive=interactive)
        else:
            with st.container(key="topic-card"):
                render_topics(can_submit)
        with st.container(key="quick-actions", horizontal=True, gap="xsmall"):
            if not messages:
                st.button("上传今日数据", key="quick-upload", on_click=upload, disabled=not interactive)
            st.button("生成经营日报", key="quick-report", on_click=reports.open_report, disabled=not can_submit)
            st.button("每日待办", key="quick-todos", on_click=todos.open_page, disabled=not can_submit)
        selection = chat.selected_plan()
        if selection:
            st.caption(f"正在调整 · {selection['name']}")
        with st.container(key="composer", horizontal=True, vertical_alignment="center", gap=None):
            st.button("语音输入", key="open-mic", on_click=show_placeholder, args=("语音输入",),
                      disabled=not interactive)
            st.chat_input("问问小二今天的生意…", key=chat.INPUT_KEY,
                          on_submit=chat.submit_question, disabled=not can_submit, submit_mode="disable")
            st.button("拍照", key="open-camera", on_click=show_placeholder, args=("拍照",),
                      disabled=not interactive)
    return conversation if messages else None


def render_history():
    if not st.session_state.get("storage_ready"):
        st.html('<p class="history-empty">正在读取对话记录…</p>')
        return

    groups = chat.history_groups()
    if not any(groups.values()):
        st.html('<p class="history-empty">暂无对话记录</p>')
        return

    for group, records in groups.items():
        if records:
            st.html(f'<div class="history-group">{group}</div>')
        for record_id, title in records:
            label = re.sub(r"([\\\x60!*_\[\]#<>~$|+().-])", r"\\\1", title)
            st.button(
                label, key=f"history-{record_id}", width="stretch", on_click=open_conversation,
                args=(record_id,), type="primary" if record_id == chat.active_conversation_id() else "secondary",
            )


def render_drawer():
    with st.container(key="drawer-shell", gap=None):
        st.button("收起侧栏", key="drawer-scrim", width="stretch", on_click=close_drawer)
        with st.container(key="drawer-page", gap=None):
            st.html(
                f'<div class="drawer-profile"><div class="drawer-avatar">{avatar_art()}</div>'
                f'<div><strong>{escape(profile_name())}</strong><p>让每一家店，都有好帮手</p></div></div>'
            )
            st.html('<div class="small-heading">当前店铺</div>')
            shop_selector("drawer-shop")
            st.html('<div class="drawer-history-title">对话记录</div>')
            with st.container(key="drawer-history", gap=None):
                render_history()
            st.button("新建对话", key="new-chat", on_click=new_conversation)
            with st.container(key="drawer-footer", horizontal=True, vertical_alignment="center", gap=None):
                st.html('<span>各店铺的数据、对话和待办独立保存</span>')
                st.button("设置", key="open-settings",
                          on_click=lambda: set_ui(drawer=False, settings="overview"))


def back_from_settings():
    if st.session_state.settings == "overview":
        set_ui(settings=None, topic_at=monotonic())
    else:
        set_ui(settings="overview")


def render_settings():
    section = st.session_state.settings
    names = dict(pair for group in SETTINGS.values() for pair in group)
    with st.container(key="settings-page", gap=None):
        return_header(names.get(section, "设置"), back_from_settings, "settings-back")
        with st.container(key="settings-content", gap=None):
            if section == "overview":
                for number, (label, entries) in enumerate(SETTINGS.items()):
                    st.html(f'<div class="settings-label">{label}</div>')
                    with st.container(key=f"settings-group-{number}", gap=None):
                        for key, name in entries:
                            if key == "version":
                                st.html('<div class="settings-version">版本号<span>v0.1.0</span></div>')
                            else:
                                st.button(name, key=f"setting-{key}", width="stretch",
                                          on_click=set_ui, kwargs={"settings": key})
            elif section == "feedback":
                with st.form("feedback-form", clear_on_submit=True, border=False):
                    value = st.text_area("你的反馈", max_chars=1000, height=148,
                                         placeholder="说说你的使用体验或建议")
                    if st.form_submit_button("提交反馈", type="primary", width="stretch"):
                        if value.strip():
                            state().feedback.append({"text": value.strip(), "date": datetime.now().isoformat()})
                            st.success("已保存你的反馈。")
                        else:
                            st.warning("请输入反馈内容。")
            else:
                heading, copy = SETTING_DETAILS[section]
                with st.container(key="setting-detail"):
                    if heading:
                        st.html(f'<strong>{heading}</strong>')
                    st.write(copy)


def render_messages():
    with st.container(key="messages-page"):
        return_header("消息中心", lambda: set_ui(messages=False), "message-back")
        empty("message", "暂无消息", "暂时没有新消息")
