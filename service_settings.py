"""Streamlit settings for the local desktop edition."""

import streamlit as st

from coach.desktop_services import CredentialStore, CredentialUnavailable, InvalidKey
from product_ui import heading, section


SETTINGS_PAGE = "服务设置"


def show_service_settings(store: CredentialStore, translate) -> None:
    t = translate
    heading(t("服务设置", "Service settings"), t("使用自己的 API Key，用量计入对应的服务账号。", "Use your own API keys. Usage is billed to the corresponding provider account."))
    st.caption(t("密钥保存在本机系统凭据库。保存时不会调用服务商 API。", "Keys are kept in your system credential store. Saving makes no provider API requests."))
    openai_status = _provider(
        store, t, "openai", "OpenAI", "https://platform.openai.com/api-keys",
        t("必填 · 语音面试与复盘", "Required · voice interviews and feedback"),
    )
    _provider(
        store, t, "firecrawl", "Firecrawl", "https://www.firecrawl.dev/app/api-keys",
        t("可选 · 搜索公开面经", "Optional · search public interview references"),
    )
    if openai_status == "configured":
        st.button(t("开始面试", "Go to interview"), type="primary", on_click=_open_interview)


def _open_interview() -> None:
    st.session_state.page = "AI 面试"


def _provider(store: CredentialStore, t, account: str, name: str, url: str, purpose: str) -> str:
    status = store.status(account)
    state = st.session_state
    editor = f"desktop_{account}_editor"
    removing = f"desktop_{account}_removing"
    notice = f"desktop_{account}_notice"
    field = f"desktop_{account}_input"

    def save() -> None:
        value = state.pop(field, "")
        try:
            store.save(account, value)
        except InvalidKey:
            state[notice] = "invalid"
        except CredentialUnavailable:
            state[notice] = "save_failed"
        else:
            state[editor] = False
            state[notice] = "saved"

    def remove() -> None:
        state[removing] = False
        try:
            store.remove(account)
        except CredentialUnavailable:
            state[notice] = "remove_failed"
        else:
            state[notice] = "removed"

    def toggle(key: str, value: bool) -> None:
        state[key] = value
        state.pop(field, None)
        state.pop(notice, None)

    def retry_read() -> None:
        store.invalidate_read(account)
        state.pop(notice, None)

    with st.container(border=True):
        section(name, purpose)
        show_editor = account == "openai" and status == "missing" or state.get(editor, False)
        if status == "configured":
            st.markdown(f"**{t('已配置', 'Configured')}**")
        elif status == "unavailable":
            st.warning(t("暂时无法读取系统凭据库。请解锁后重试。", "The system credential store is unavailable. Unlock it and try again."))
            st.button(t("重试读取", "Try again"), key=f"{editor}_read", on_click=retry_read)
        else:
            st.markdown(t("未配置", "Not configured"))

        feedback = state.get(notice)
        if feedback == "saved":
            st.success(t(f"{name} Key 已保存。", f"{name} key saved."))
        elif feedback == "removed":
            st.success(t(f"{name} Key 已移除。", f"{name} key removed."))
        elif feedback == "remove_failed":
            st.error(t("无法移除密钥。请检查系统凭据库权限。", "Could not remove the key. Check access to the system credential store."))
        elif feedback == "save_failed":
            st.error(t("无法确认保存。请检查系统凭据库权限后重试。", "Could not confirm the save. Check access to the system credential store and try again."))

        if status == "configured" and not show_editor:
            a, b = st.columns(2)
            a.button(t("替换", "Replace"), key=f"{editor}_open", on_click=toggle, args=(editor, True))
            b.button(t("移除", "Remove"), key=f"{removing}_open", on_click=toggle, args=(removing, True))
        if state.get(removing) and status == "configured":
            st.warning(t(f"移除此设备保存的 {name} Key？", f"Remove the {name} key saved on this device?"))
            a, b = st.columns(2)
            a.button(t("确认移除", "Confirm removal"), key=f"{removing}_confirm", on_click=remove)
            b.button(t("取消", "Cancel"), key=f"{removing}_cancel", on_click=toggle, args=(removing, False))
        if status == "missing" and not show_editor:
            st.button(t("添加 Key", "Add key"), key=f"{editor}_add", on_click=toggle, args=(editor, True))
        if show_editor and status != "unavailable":
            st.link_button(t("获取 API Key", "Get an API key"), url)
            with st.form(f"desktop_{account}_form", clear_on_submit=True):
                st.text_input(f"{name} API Key", type="password", autocomplete="off", key=field, max_chars=1024)
                if feedback == "invalid":
                    st.error(t("请输入有效的 API Key，密钥中不能含空格或换行。", "Enter an API key without spaces or line breaks."))
                st.form_submit_button(t(f"保存 {name} Key", f"Save {name} key"), on_click=save, type="primary")
            if status == "configured" or account == "firecrawl":
                st.button(t("取消编辑", "Cancel editing"), key=f"{editor}_cancel", on_click=toggle, args=(editor, False))
    return status
