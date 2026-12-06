from base64 import b64encode
from html import escape
from io import BytesIO

import streamlit as st
from PIL import Image, ImageOps, UnidentifiedImageError

from .data import DEFAULT_PROFILE, state
from .ui import IMAGE_LIMIT_MB, IMAGE_TYPES, icon, set_ui


def profile_name():
    return state().profile.get("nickname") or DEFAULT_PROFILE["nickname"]


def avatar_art():
    photo = state().profile["avatar"]
    if photo.startswith("data:image/png;base64,"):
        return f'<img class="profile-photo" src="{escape(photo)}" alt="个人头像">'
    return f'<span class="profile-initial" aria-hidden="true">{escape(profile_name()[0])}</span>'


def render_card(received_likes, received_saves):
    profile = state().profile
    nickname = profile_name()
    signature = profile["signature"] or "添加简介"
    with st.container(key="mine-profile"):
        with st.container(key="mine-profile-top", horizontal=True, gap="small"):
            with st.container(key="mine-avatar-slot", width=54, gap=None):
                st.html(f'<div class="mine-avatar">{avatar_art()}</div>')
                st.button("修改头像", key="profile-avatar-edit",
                          on_click=set_ui, kwargs={"profile_avatar": "choose"})
            st.html(f'<div class="mine-profile-copy"><h1>{escape(nickname)}</h1>'
                    f'<p>{escape(signature)}</p></div>')
            st.button("编辑资料", key="profile-edit", on_click=set_ui, kwargs={"profile_edit": True})
        st.html(
            f'<div class="mine-stats"><div>{icon("heart")}<b>{received_likes:,}</b><span>获赞</span></div>'
            f'<div>{icon("bookmark")}<b>{received_saves:,}</b><span>被收藏</span></div></div>'
        )


def close_edit():
    set_ui(profile_edit=False)


@st.dialog("编辑资料", on_dismiss=close_edit)
def edit_dialog():
    data = state().profile
    with st.container(key="profile-sheet", gap=None), st.form("edit-profile", border=False):
        nickname = st.text_input("昵称", value=profile_name(),
                                 max_chars=20, key="profile-nickname").strip()
        signature = st.text_area("简介", value=data["signature"], height=108, max_chars=60, key="profile-intro").strip()
        if st.form_submit_button("保存", key="profile-save", type="primary"):
            if not nickname:
                st.error("请输入昵称。")
                return
            data.update(nickname=nickname, signature=signature)
            close_edit()
            st.toast("个人资料已保存")
            st.rerun()


def close_avatar():
    set_ui(profile_avatar=None)


@st.dialog("更换头像", on_dismiss=close_avatar)
def avatar_dialog():
    with st.container(key="profile-avatar-sheet", gap="small"):
        if st.session_state.profile_avatar == "camera":
            st.button("返回选择方式", key="avatar-back", on_click=set_ui, kwargs={"profile_avatar": "choose"})
            st.caption("允许浏览器使用相机后即可拍照。")
            captured = st.camera_input("拍摄头像", key="profile-camera", label_visibility="collapsed")
            if captured is not None and st.button("使用这张照片", key="avatar-use-photo", type="primary", width="stretch"):
                save_avatar(captured)
        else:
            with st.container(key="upload-avatar", gap=None):
                uploaded = st.file_uploader("从相册选择", key="profile-album", type=list(IMAGE_TYPES),
                                            max_upload_size=IMAGE_LIMIT_MB, label_visibility="collapsed")
            if uploaded is not None:
                save_avatar(uploaded)
            st.button("拍照", key="avatar-camera", width="stretch", on_click=set_ui,
                      kwargs={"profile_avatar": "camera"})
            if state().profile["avatar"] and st.button("恢复默认头像", key="avatar-reset", type="tertiary", width="stretch"):
                save_avatar()


def save_avatar(uploaded=None):
    try:
        photo = thumbnail(uploaded) if uploaded is not None else ""
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        st.error(f"无法读取图片，请选择 {IMAGE_LIMIT_MB} MB 以内的 PNG、JPG、WebP 或 GIF。")
        return
    state().profile["avatar"] = photo
    close_avatar()
    st.toast("头像已更新")
    st.rerun()


def thumbnail(uploaded):
    if uploaded.size > IMAGE_LIMIT_MB * 1024 * 1024:
        raise ValueError("Avatar exceeds the upload limit")
    with Image.open(uploaded) as source:
        if source.format not in ("PNG", "JPEG", "WEBP", "GIF") or source.width * source.height > 20_000_000:
            raise ValueError("Unsupported avatar image")
        photo = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGBA"), (256, 256))
        buffer = BytesIO()
        photo.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + b64encode(buffer.getvalue()).decode("ascii")
