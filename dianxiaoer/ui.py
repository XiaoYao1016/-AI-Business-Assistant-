import base64
import json
import re
from functools import lru_cache
from html import escape

import streamlit as st

from .data import ASSETS, STORES, current_shop


_ICONS = json.loads((ASSETS / "icons.json").read_text(encoding="utf-8"))
IMAGE_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "webp": "image/webp", "gif": "image/gif",
}
IMAGE_LIMIT_MB = 2


@lru_cache
def asset(filename):
    return (ASSETS / filename).read_text(encoding="utf-8")


def svg_image(svg, css_class="", alt=""):
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img class="{css_class}" src="data:image/svg+xml;base64,{encoded}" alt="{escape(alt)}">'


def icon_svg(name):
    view, paths = _ICONS[name]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" fill="none" '
        f'stroke="#4e729d" stroke-width="1.65" stroke-linecap="round" '
        f'stroke-linejoin="round">{paths}</svg>'
    )


def icon(name):
    return svg_image(icon_svg(name), "art-icon")


@lru_cache
def status_bar():
    def status_icon(match):
        svg = match.group().replace(
            "<svg ", '<svg xmlns="http://www.w3.org/2000/svg" fill="#1b2c46" color="#1b2c46" ', 1
        )
        return svg_image(svg, "status-icon")

    return re.sub(r"<svg .*?</svg>", status_icon, asset("status.html"), flags=re.DOTALL)


@lru_cache
def empty_sprite():
    return base64.b64encode((ASSETS / "empty-states.png").read_bytes()).decode("ascii")


def empty(kind, title, description=""):
    st.html(
        f'<div class="empty-state"><div class="empty-mascot {kind}" aria-hidden="true" '
        f'style="background-image:url(data:image/png;base64,{empty_sprite()})"></div>'
        f'<strong>{escape(title)}</strong><p>{escape(description)}</p></div>'
    )


def set_ui(**values):
    st.session_state.update(values)


def navigate(page):
    set_ui(page=page, drawer=False, settings=None, messages=False,
           experience_view=None, experience_sheet=None, file_panel=None, profile_edit=False, profile_avatar=None,
           daily_report_open=False, daily_report=None, todo_create_open=False)
    if page == "mine":
        set_ui(mine_mode="shared", mine_search="")


def title(text):
    st.html(f'<h1 class="page-heading">{escape(text)}</h1>')


def toolbar(text, label, key, on_click, args=()):
    left, right = st.columns((6, 1), vertical_alignment="center")
    with left:
        title(text)
    right.button(label, key=key, on_click=on_click, args=args)


def shop_selector(key, width="stretch"):
    st.session_state[key] = current_shop()
    st.selectbox(
        "当前店铺", range(len(STORES)), format_func=STORES.__getitem__,
        key=key, label_visibility="collapsed", width=width,
        on_change=lambda: set_ui(shop=st.session_state[key], pending_import_delete=None),
    )


def return_header(text, callback, key):
    with st.container(key=f"{key}-header", horizontal=True, vertical_alignment="center", gap=None):
        st.button("返回", key=key, on_click=callback)
        title(text)


def segmented(label, options, key, default, width="content"):
    widget = f"{key}_widget"
    st.session_state[widget] = st.session_state.get(key, default)
    return st.segmented_control(
        label, options, key=widget, label_visibility="collapsed", width=width,
        on_change=lambda: set_ui(**{key: st.session_state[widget] or default}),
    )

 
@lru_cache
def button_icons():
    icons = {
        "nav-home": "chat", "nav-data": "chart", "nav-experience": "book", "nav-mine": "user",
        "open-menu": "menu", "open-mic": "mic", "open-camera": "camera",
        "quick-upload": "upload", "quick-report": "report", "quick-todos": "task",
        "manage-files": "folder", "data-fab": "plus", "share-fab": "plus", "new-chat": "plus",
        "library-messages": "bell", "library-filters": "filter", "library-clear-query": "close",
        "open-settings": "settings",
        "profile-edit": "edit", "avatar-camera": "camera", "avatar-back": "back",
        "settings-back": "back", "message-back": "back", "post-back": "back",
        "preview-back": "back", "todo-back": "back", "todo-create": "plus",
    }
    rules = []
    for key, name in icons.items():
        encoded = base64.b64encode(icon_svg(name).encode()).decode("ascii")
        rules.append(
            f'.st-key-{key} button::before {{ content: ""; display: block; width: var(--icon-size, 20px); '
            f'height: var(--icon-size, 20px); flex: 0 0 auto; '
            f'background: currentColor; mask: url(data:image/svg+xml;base64,{encoded}) center/contain no-repeat; }}'
        )
    for name, selector in (
        ("chat", ".st-key-drawer-history button::before"),
        ("trash", '.st-key-file-panel [class*="st-key-delete-"] button::before'),
        ("task-circle", '.st-key-todo-list [class*="st-key-todo-complete-"] button::before'),
        ("task-done", '.st-key-todo-list [class*="st-key-todo-done-"] button::before'),
        ("trash", '.st-key-todo-list [class*="st-key-todo-delete-"] button::before'),
        ("restore", '.st-key-todo-list [class*="st-key-todo-restore-"] button::before'),
        ("send", ".st-key-composer [data-testid='stChatInputSubmitButton']::before"),
        ("shop", ".st-key-dash-shop-picker div:has(> input[role='combobox'])::before"),
        ("shop", ".st-key-drawer-shop div:has(> input[role='combobox'])::before"),
        ("chevron", ".st-key-dash-shop-picker button[aria-label='Open']::after"),
        ("search", ":is(.st-key-library_query-search, .st-key-mine_search-search) [data-testid='stTextInputRootElement']::before"),
        ("camera", ".st-key-upload-cover [data-testid='stFileUploaderDropzone'] button::before"),
        ("gallery", ".st-key-upload-avatar [data-testid='stFileUploaderDropzone'] button::before"),
    ):
        encoded = base64.b64encode(icon_svg(name).encode()).decode("ascii")
        rules.append(
            f'{selector} {{ content: ""; display: block; width: var(--icon-size, 16px); height: var(--icon-size, 16px); flex: 0 0 auto; '
            f'background: currentColor; mask: url(data:image/svg+xml;base64,{encoded}) center/contain no-repeat; }}'
        )
    return "<style>" + "\n".join(rules) + "</style>"
