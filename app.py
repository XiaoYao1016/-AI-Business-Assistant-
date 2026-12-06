import streamlit as st

from dianxiaoer import chat, dashboard, experience, home, profile, reports, todos
from dianxiaoer.data import state
from dianxiaoer.orders import init_database
from dianxiaoer.ui import ASSETS, asset, button_icons, navigate, set_ui, status_bar


NAVIGATION = st.components.v2.component(
    "dianxiaoer_navigation", isolate_styles=False, js=asset("navigation.js"),
)


st.set_page_config(page_title="店小二｜经营助手与经验库", layout="centered")
st.html(ASSETS / "style.css")
st.html(button_icons())
init_database()
data = state()

PAGES = {
    "home": ("店小二", home.render),
    "data": ("数据", dashboard.render),
    "experience": ("经验库", experience.render_library),
    "mine": ("我的", experience.render_mine),
}

page = st.session_state.setdefault("page", "home")
views = {
    **{key: render for key, (_, render) in PAGES.items()},
    "todos": todos.render,
    "settings": home.render_settings,
    "messages": home.render_messages,
    "detail": experience.render_detail_page,
}
view = page
if st.session_state.get("settings"):
    view = "settings"
elif st.session_state.get("messages"):
    view = "messages"
elif st.session_state.get("experience_view") == "detail":
    view = "detail"

previous_view, revision = st.session_state.get("screen_revision", (None, 0))
if previous_view != view:
    revision += 1
    st.session_state.screen_revision = (view, revision)
screen_token = f"{view}-{revision}"
show_navigation = view in PAGES
progressive = view in ("home", "experience")
pending_content = "" if progressive else f", .st-key-screen-{view}"
loading_until_heading = f":not(:has(.st-key-screen-{view} .page-heading))" if progressive else ""
demo = st.session_state.get("contest_demo", False)
st.html(status_bar())
if demo:
    st.html('<span class="contest-demo-badge">演示数据</span>')
with st.container(key="navigation-events", gap=None):
    NAVIGATION(key="navigation-listener")
st.html(f"""<span hidden data-screen-start="{screen_token}" data-screen-nav="{str(show_navigation).lower()}"
data-screen-progressive="{str(progressive).lower()}"></span>
<span class="screen-loading" role="status">正在加载…</span><style>
[data-testid="stLayoutWrapper"]:has(> [class*="st-key-screen-"]):not(:has(> .st-key-screen-{view})) {{
  display: none;
}}
[data-testid="stMainBlockContainer"]:not(:has([data-screen-ready="{screen_token}"]))
  :is(.st-key-data-fab, .st-key-share-fab, .st-key-todo-floating-action{pending_content}) {{
  visibility: hidden;
}}
[data-testid="stMainBlockContainer"]:not(:has([data-screen-ready="{screen_token}"])){loading_until_heading} .screen-loading {{
  display: block;
}}
</style>""")
# Keep each view at a distinct Streamlit delta path so a rerun cannot reuse another view's children.
screens = {key: st.container(key=f"screen-{key}") for key in views}
with st.container(key="bottom-nav"):
    if show_navigation:
        fab = st.empty()
        if page == "data" and not demo:
            fab.button("上传经营数据", key="data-fab", type="primary", on_click=set_ui,
                      kwargs={"file_panel": "upload"})
        elif page == "experience":
            fab.button("分享经验", key="share-fab", type="primary", on_click=experience.begin_form)
        cols = st.columns(4, gap=None)
        for column, (target, (label, _)) in zip(cols, PAGES.items()):
            column.button(
                label, key=f"nav-{target}", width="stretch",
                type="primary" if page == target else "secondary",
                on_click=navigate, args=(target,),
            )
with st.container(key="safe-area", gap=None):
    st.html('<div class="home-safe-area" aria-hidden="true"><i></i></div>')

with st.container(key="todo-floating-action", gap=None):
    if view == "todos":
        st.button("新建待办", key="todo-create", type="primary",
                  on_click=set_ui, kwargs={"todo_create_open": True})

with screens[view]:
    conversation = views[view]()

if st.session_state.get("drawer"):
    home.render_drawer()

st.html(f'<span hidden data-screen-ready="{screen_token}"></span>')

if view == "home" and conversation is not None and st.session_state.get("storage_ready"):
    with conversation:
        chat.render_pending_reply()

if st.session_state.get("file_panel") and (not demo or st.session_state.file_panel == "refunds"):
    dashboard.file_dialog()
elif st.session_state.get("experience_sheet"):
    experience.render_sheet()
elif st.session_state.get("profile_edit"):
    profile.edit_dialog()
elif st.session_state.get("profile_avatar"):
    profile.avatar_dialog()
elif view == "todos" and st.session_state.get("todo_create_open"):
    todos.create_dialog()
elif page == "home" and st.session_state.get("daily_report_open"):
    reports.report_dialog()

data.sync()
