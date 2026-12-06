from base64 import b64encode
from datetime import datetime
from functools import lru_cache
from html import escape
from uuid import uuid4

import streamlit as st

from .data import ASSETS, DEMO, INDUSTRIES, state
from .profile import profile_name, render_card
from .ui import IMAGE_LIMIT_MB, IMAGE_TYPES, empty, return_header, segmented, set_ui, title


LEGACY_SECTIONS = (("background", "经营背景"), ("action", "实际做法"), ("feedback", "实施反馈"))
EXPERIENCE_INDUSTRIES = (*INDUSTRIES, "生活服务", "其他")
CHANNELS = ("到店", "线上")
TOPICS = ("引流", "定价", "复购", "日常运营", "其他")
FILTER_FIELDS = (
    ("library_industry", "行业", ("全部行业", *EXPERIENCE_INDUSTRIES)),
    ("library_channel", "经营场景", ("全部场景", *CHANNELS)),
    ("library_order", "排序", ("推荐", "最新")),
)
FILTER_DEFAULTS = {key: options[0] for key, _, options in FILTER_FIELDS}
SAMPLE_PHOTOS = {post["photo"] for post in DEMO["sampleExperiences"] if "photo" in post}
EMPTY_MINE = {
    "shared": ("upload", "还没有分享经验", "记录一次经营中的尝试"),
    "saved": ("saved", "暂无收藏", "把有用的经营经验收藏在这里"),
    "liked": ("saved", "暂无点赞", "为有用的经营经验点个赞"),
}


def posts():
    return [*state().posts, *DEMO["sampleExperiences"]]


def matches(post, query):
    keys = ("title", "author", "industry", "channel", "topic")
    text = " ".join([*(post.get(key, "") for key in keys), experience_body(post)])
    return query.strip().casefold() in text.casefold()


def experience_body(post):
    return post.get("body") or "\n\n".join(
        f"{label}：{post[key]}" for key, label in LEGACY_SECTIONS if post.get(key)
    )


def toggle(kind, post_id):
    selected = getattr(state(), kind)
    if post_id in selected:
        selected.remove(post_id)
        if kind == "saved":
            st.toast("已取消收藏")
    else:
        selected.append(post_id)
        if kind == "saved":
            st.toast("已收藏，可在“我的”中查看")


@lru_cache
def sample_photo(name):
    return b64encode((ASSETS / "experience" / f"{name}.webp").read_bytes()).decode("ascii")


def photo_markup(post, detail=False):
    image = post.get("image") or ""
    photo = post.get("photo")
    image_type = image.split(";base64,", 1)[0].removeprefix("data:")
    if image.startswith("data:") and image_type in IMAGE_TYPES.values() and ";base64," in image:
        content = f'<img src="{escape(image)}" alt="">'
    elif photo in SAMPLE_PHOTOS:
        content = f'<img src="data:image/webp;base64,{sample_photo(photo)}" alt="{escape(post.get("photo_alt", ""))}">'
    else:
        return ""
    height = int(post.get("height", 156))
    size = "aspect-ratio: 4 / 3" if detail else f"height:{height}px"
    if not detail:
        content = content.replace("<img ", '<img loading="lazy" decoding="async" ', 1)
    return f'<div class="post-cover{" detail-cover" if detail else ""}" style="{size}">{content}</div>'


def avatar(post):
    color = post.get("color", "")
    if len(color) != 7 or color[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in color[1:]):
        color = "#e6edf9"
    return f'<span class="author-avatar" style="background:{color}">{escape(post["avatar"])}</span>'


def grid(records, source):
    left, right = st.columns(2, gap="small")
    heights = [0, 0]
    library = source == "library"
    for post in records:
        post_id = post["id"]
        photo = photo_markup(post)
        col = 0 if heights[0] <= heights[1] else 1
        heights[col] += int(post.get("height", 156)) + (104 if photo and library else 70)
        with (left, right)[col], st.container(key=f"post-{source}-{post_id}", gap=None):
            caption = " · ".join(escape(post[key]) for key in ("industry", "channel") if post.get(key))
            if photo:
                st.html(photo)
                if library:
                    st.html(f'<p class="library-post-industry">{caption}</p>')
            st.button(post["title"], key=f"open-post-{source}-{post_id}", width="stretch",
                      type="secondary" if photo else "tertiary",
                      on_click=set_ui, kwargs={"experience_view": "detail", "selected_post": post_id})
            if library and not photo:
                st.html(f'<p class="library-post-industry">{caption}</p>')
            with st.container(key=f"meta-{source}-{post_id}", horizontal=True, vertical_alignment="center", gap=None):
                st.html(f'<div class="post-author">{avatar(post)}<span>{escape(post["author"])}</span></div>')
                liked = post_id in state().liked
                count = post["likes"] + int(liked)
                st.button(f"{'♥' if liked else '♡'} {count}", key=f"like-{source}-{post_id}",
                          type="tertiary" if library and liked else "secondary",
                          help="取消点赞" if liked else "点赞", on_click=toggle, args=("liked", post_id))


def search(label, key):
    search_key = f"{key}_widget"
    st.session_state[search_key] = st.session_state.get(key, "")
    with st.container(key=f"{key}-search"):
        value = st.text_input(
            label, key=search_key, label_visibility="collapsed", placeholder=label,
            autocomplete="off", max_chars=80,
            on_change=lambda: set_ui(**{key: st.session_state[search_key]}),
        )
        if key == "library_query" and value:
            st.button("清除搜索", key="library-clear-query", on_click=set_ui, kwargs={key: ""})
        return value


def render_library():
    topic_default = "全部"
    filters = current_filters()
    active_filters = {key: value for key, value in filters.items() if value != FILTER_DEFAULTS[key]}
    with st.container(key="experience-page"):
        with st.container(key="library-header", gap="small"):
            with st.container(key="library-heading", gap=None):
                title("经验库")
                st.button("消息中心", key="library-messages", on_click=set_ui, kwargs={"messages": True})
            with st.container(key="library-search-row", horizontal=True, vertical_alignment="center", gap="small"):
                query = search("搜索经营问题或经验", "library_query")
                st.button("筛选与排序", key="library-filters", on_click=open_filters,
                          type="tertiary" if active_filters else "secondary")
            topic = segmented("按主题筛选", (topic_default, *TOPICS), "library_topic", topic_default, width="stretch")
            if active_filters:
                with st.container(key="library-applied", horizontal=True, gap="small"):
                    for key, value in active_filters.items():
                        st.button(f"{value} ×", key=f"clear-{key}", help=f"清除{value}筛选",
                                  on_click=set_ui, kwargs={key: FILTER_DEFAULTS[key]})
        records = [
            post for post in posts() if matches(post, query)
            and (topic == topic_default or topic == (post.get("topic") or "其他"))
            and ("library_industry" not in active_filters or post["industry"] == filters["library_industry"])
            and ("library_channel" not in active_filters or post.get("channel") == filters["library_channel"])
        ]
        records.sort(key=lambda post: datetime.fromisoformat(post["created"]), reverse=True)
        if filters["library_order"] == "推荐":
            records.sort(key=lambda post: post.get("rank", 100), reverse=True)
        if records:
            with st.container(key="library-feed", gap=None):
                grid(records, "library")
        else:
            empty("search", "搜索无结果", "换个关键词，小二再找找")
            st.button("清除搜索与筛选", key="reset-library", on_click=set_ui,
                      kwargs={"library_query": "", "library_topic": topic_default, **FILTER_DEFAULTS})


def current_filters():
    return {
        key: value if (value := st.session_state.get(key)) in options else options[0]
        for key, _, options in FILTER_FIELDS
    }


def open_filters():
    set_ui(experience_sheet="filters", **{f"draft-{key}": value for key, value in current_filters().items()})


def reset_filter_draft():
    set_ui(**{f"draft-{key}": value for key, value in FILTER_DEFAULTS.items()})


def render_filters():
    with st.container(key="experience-filter-sheet", gap=None), st.form("experience-filters", border=False):
        values = {
            key: st.pills(label, options, key=f"draft-{key}", required=True)
            for key, label, options in FILTER_FIELDS
        }
        reset, apply = st.columns((1, 2), gap="small")
        reset.form_submit_button("重置", key="reset-filter-draft", width="stretch", on_click=reset_filter_draft)
        if apply.form_submit_button("应用筛选", key="apply-experience-filters", type="primary", width="stretch"):
            set_ui(**values)
            close_sheet()
            st.rerun()


def render_mine():
    data = state()
    sources = {
        "shared": data.posts,
        "saved": [post for post in posts() if post["id"] in data.saved],
        "liked": [post for post in posts() if post["id"] in data.liked],
    }
    received_likes = sum(post["likes"] + (post["id"] in data.liked) for post in data.posts)
    received_saves = sum(post.get("saves", 0) + (post["id"] in data.saved) for post in data.posts)
    with st.container(key="mine-page"):
        render_card(received_likes, received_saves)
        mode = st.session_state.get("mine_mode", "shared")
        with st.container(key="mine-tabs"):
            for column, (kind, label) in zip(st.columns(3, gap="small"), zip(sources, ("经验贴", "收藏", "赞过"))):
                column.button(f"{label} {len(sources[kind])}", key=f"mine-{kind}",
                              type="primary" if kind == mode else "secondary", width="stretch",
                              on_click=change_mine_tab, args=(kind,))
        label = {"shared": "搜索我的经验贴", "saved": "搜索收藏的经验", "liked": "搜索赞过的经验"}[mode]
        query = search(label, "mine_search")
        records = [post for post in sources[mode] if matches(post, query)]
        if records:
            grid(records, "mine")
        elif query.strip():
            empty("search", "搜索无结果", "换个关键词，小二再找找")
            st.button("清空搜索", key="empty-mine-clear", on_click=set_ui, kwargs={"mine_search": ""})
        else:
            empty(*EMPTY_MINE[mode])


def change_mine_tab(mode):
    if mode != st.session_state.get("mine_mode", "shared"):
        set_ui(mine_mode=mode, mine_search="")


def begin_form(post=None):
    set_ui(experience_sheet="form", edit_post=post, post_draft=dict(post or {}))


def close_overlay():
    set_ui(experience_view=None)


def close_sheet():
    set_ui(experience_sheet=None, post_draft=None, edit_post=None)


def render_detail_page():
    post_id = st.session_state.selected_post
    post = next(post for post in posts() if post["id"] == post_id)
    with st.container(key="detail-page"):
        return_header(post["author"], close_overlay, "post-back")
        if any(item["id"] == post_id for item in state().posts):
            st.button("编辑", key="edit-experience", on_click=begin_form, args=(post,))
        render_detail(post)
        left, right = st.columns(2, gap="small")
        liked = post_id in state().liked
        saved = post_id in state().saved
        left.button(f"{'♥' if liked else '♡'} 点赞 {post['likes'] + int(liked)}", key="detail-like",
                    width="stretch", on_click=toggle, args=("liked", post_id))
        right.button("已收藏" if saved else "收藏", key="detail-save", width="stretch",
                     on_click=toggle, args=("saved", post_id))


def render_sheet():
    if st.session_state.experience_sheet == "filters":
        st.dialog("筛选与排序", on_dismiss=close_sheet)(render_filters)()
    elif st.session_state.experience_sheet == "form":
        heading = "编辑经验" if st.session_state.edit_post else "分享经验"
        st.dialog(heading, on_dismiss=close_sheet)(render_form)()
    else:
        st.dialog("预览经验", on_dismiss=close_sheet)(render_preview)()


def render_preview():
    with st.container(key="preview-sheet"):
        if st.button("返回编辑", key="preview-back", type="tertiary"):
            set_ui(experience_sheet="form")
            st.rerun()
        render_detail(st.session_state.post_draft, preview=True)
        if st.button("确认发布", key="publish-experience", type="primary", width="stretch"):
            publish()
            st.rerun()


def render_detail(post, preview=False):
    title_text = escape(post["title"])
    cover = photo_markup(post, detail=True) or (
        f'<div class="post-cover detail-cover detail-text-cover" aria-hidden="true">{title_text}</div>'
    )
    if post.get("body"):
        body = f'<p>{escape(post["body"])}</p>'
    else:
        body = "".join(f'<p><b>{label}：</b>{escape(post[key])}</p>'
                       for key, label in LEGACY_SECTIONS if post.get(key))
    date = datetime.fromisoformat(post["created"]).strftime("%Y-%m-%d")
    display_date = "发布后展示日期" if preview else date
    metadata = " · ".join([display_date, *(escape(post[key]) for key in ("industry", "channel", "topic") if post.get(key))])
    st.html(
        f'{cover}<article class="post-detail"><h1>{title_text}</h1>'
        f'{body}<small>{metadata}</small>'
        '<p class="post-disclaimer">经营经验仅供参考，请结合自己的店铺情况判断。</p></article>'
    )


def render_form():
    draft = st.session_state.post_draft
    previous_body = experience_body(draft)
    with st.container(key="experience-share-sheet", gap=None), st.form("share-experience-form", border=False):
        headline = st.text_input("标题", value=draft.get("title", ""), max_chars=50,
                                 placeholder="写下你在店里试过的一个做法").strip()
        left, right = st.columns(2, gap="small")
        industry = choose_post_field(left, draft, "industry", "行业", EXPERIENCE_INDUSTRIES)
        channel = choose_post_field(right, draft, "channel", "经营场景", CHANNELS)
        topic = choose_post_field(st, draft, "topic", "主题", TOPICS)
        body = st.text_area("你的经验", value=previous_body, height=112, max_chars=4200,
                            placeholder="当时遇到了什么问题？你怎么做的？").strip()
        with st.container(key="upload-cover"):
            file = st.file_uploader("封面图片（选填）", type=list(IMAGE_TYPES), max_upload_size=IMAGE_LIMIT_MB)
        image = draft.get("image", "")
        if image:
            st.html(photo_markup(draft))
            remove = st.checkbox("移除原封面图片")
        else:
            remove = False
        if not st.form_submit_button("预览经验", type="primary", width="stretch"):
            return
        if not headline or not body:
            st.error("请填写标题和你的经验。")
            return
        if file is not None:
            kind = IMAGE_TYPES.get(file.name.rsplit(".", 1)[-1].lower())
            if not kind or file.size > IMAGE_LIMIT_MB * 1024 * 1024:
                st.error("请选择 2 MB 以内的 PNG、JPG、WebP 或 GIF 图片。")
                return
            image = f"data:{kind};base64,{b64encode(file.getvalue()).decode('ascii')}"
        elif remove:
            image = ""
        original = st.session_state.edit_post or {}
        author = profile_name()
        post = {
            "id": draft.get("id") or uuid4().hex, "author": author, "avatar": author[0], "color": "#e6edf9",
            "height": 156, "likes": 0, "saves": 0, "rank": 100,
            "created": datetime.now().astimezone().isoformat(), **original,
            "title": headline, "industry": industry, "channel": channel, "topic": topic, "image": image,
        }
        if body != experience_body(original) or original.get("body"):
            post["body"] = body
        set_ui(experience_sheet="preview", post_draft=post)
        st.rerun()


def choose_post_field(container, draft, key, label, options):
    value = draft.get(key)
    index = options.index(value) if value in options else 0
    return container.selectbox(label, options, index=index, key=f"post-field-{key}")


def publish():
    draft = st.session_state.post_draft
    editing = bool(st.session_state.edit_post)
    data = state()
    data.posts = [draft, *(post for post in data.posts if post["id"] != draft["id"])]
    if st.session_state.page == "mine":
        set_ui(mine_mode="shared", mine_search="")
    set_ui(library_query="", library_topic="全部", **{**FILTER_DEFAULTS, "library_order": "最新"})
    close_sheet()
    close_overlay()
    st.toast("已更新经验" if editing else "已发布，可在“我的”的经验贴中查看")
