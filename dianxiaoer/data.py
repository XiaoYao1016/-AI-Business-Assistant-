import json
from pathlib import Path
from uuid import uuid4

import streamlit as st

from .orders import business_now


ASSETS = Path(__file__).parent / "assets"
DEMO = json.loads((ASSETS / "demo.json").read_text(encoding="utf-8"))
STORES = tuple(store["name"] for store in DEMO["stores"])
INDUSTRIES = ("餐饮", "零售", "服饰", "线上电商")
DEFAULT_PROFILE = {"nickname": "林老板", "signature": "认真经营，慢慢积累。", "avatar": ""}
TODO_FIELDS = ("name", "time", "channel", "preparation", "verify")

_storage = st.components.v2.component(
    "dianxiaoer_browser_storage",
    html='<span hidden></span>',
    css=":host { display: none; }",
    js="""
    export default function ({ data, setStateValue }) {
        const key = "dianxiaoer-streamlit-v1";
        try {
            if (data.action === "load") {
                const raw = localStorage.getItem(key);
                const snapshot = raw ? JSON.parse(raw) : null;
                let legacyTodos = [];
                if (!snapshot?.todos) {
                    try { legacyTodos = JSON.parse(localStorage.getItem("dianxiaoer-plan-compare-todos")); } catch {}
                }
                setStateValue("loaded", { snapshot, legacyTodos });
            } else {
                const raw = localStorage.getItem(key);
                let previous;
                try { previous = JSON.parse(raw); } catch {}
                function mergeRecords(previousRecords, nextRecords) {
                    const shops = { ...previousRecords };
                    for (const [shop, records] of Object.entries(nextRecords)) {
                        const saved = { ...shops[shop] };
                        for (const [id, record] of Object.entries(records)) {
                            if (!saved[id] || saved[id].updated_at <= record.updated_at) saved[id] = record;
                        }
                        shops[shop] = saved;
                    }
                    return shops;
                }
                const chats = mergeRecords(previous?.chats, data.snapshot.chats);
                const todos = mergeRecords(previous?.todos, data.snapshot.todos);
                const updated = JSON.stringify({ ...data.snapshot, chats, todos });
                if (raw !== updated) localStorage.setItem(key, updated);
                setStateValue("error", false);
            }
        } catch (error) {
            if (data.action === "load") setStateValue("loaded", { snapshot: null });
            setStateValue("error", true);
        }
    }
    """,
)


class BrowserData:
    def __init__(self):
        self.posts = []
        self.liked = []
        self.saved = []
        self.feedback = []
        self.profile = DEFAULT_PROFILE.copy()
        self.chats = {}
        self.todos = {}

    def sync(self):
        def restore():
            response = st.session_state.browser_storage.loaded
            if st.session_state.get("storage_ready") or response is None:
                return
            snapshot = response.get("snapshot")
            if isinstance(snapshot, dict):
                for key in ("posts", "liked", "saved", "feedback"):
                    if isinstance(snapshot.get(key), list):
                        setattr(self, key, snapshot[key])
                profile = snapshot.get("profile")
                if isinstance(profile, dict):
                    self.profile.update({
                        key: profile[key] for key in DEFAULT_PROFILE
                        if isinstance(profile.get(key), str)
                    })
                self.restore_chats(snapshot.get("chats"))
                self.restore_todos(snapshot.get("todos"), response.get("legacyTodos"))
            st.session_state.storage_ready = True

        ready = st.session_state.get("storage_ready", False)
        with st.container(key="browser-storage"):
            result = _storage(
                key="browser_storage",
                data={"action": "save", "snapshot": vars(self)} if ready else {"action": "load"},
                default={"loaded": None, "error": False},
                on_loaded_change=restore,
                on_error_change=lambda: None,
            )
        if result.error:
            st.toast("当前浏览器无法保存，本次操作仍可体验。")

    def restore_chats(self, chats):
        if not isinstance(chats, dict):
            return
        for shop in STORES:
            records = chats.get(shop)
            if not isinstance(records, dict):
                continue
            valid_records = {}
            for record_id, record in records.items():
                if not isinstance(record, dict) or not isinstance(record.get("updated_at"), str):
                    continue
                messages = record.get("messages")
                if not isinstance(messages, list) or not messages:
                    continue
                if all(
                    isinstance(message, dict)
                    and message.get("role") in ("user", "assistant", "error")
                    and isinstance(message.get("content"), str)
                    for message in messages
                ) and messages[0]["role"] == "user":
                    valid_records[record_id] = record
            self.chats[shop] = valid_records

    def restore_todos(self, todos, legacy_ids):
        if isinstance(todos, dict):
            for shop in STORES:
                records = todos.get(shop)
                if isinstance(records, dict):
                    self.todos[shop] = {
                        plan_id: item for plan_id, item in records.items()
                        if isinstance(item, dict)
                        and all(isinstance(item.get(field), str) for field in (*TODO_FIELDS, "updated_at"))
                        and isinstance(item.get("completed"), bool) and isinstance(item.get("deleted"), bool)
                    }
            return
        if not isinstance(legacy_ids, list):
            return
        ids = {plan_id for plan_id in legacy_ids if isinstance(plan_id, str)}
        if not ids:
            return
        for shop, conversations in self.chats.items():
            for record_id, record in conversations.items():
                for message in record["messages"]:
                    comparison = message.get("comparison")
                    plans = comparison.get("plans") if isinstance(comparison, dict) else None
                    if isinstance(plans, list):
                        for plan in plans:
                            if isinstance(plan, dict) and all(isinstance(plan.get(field), str) for field in ("id", *TODO_FIELDS)):
                                if plan["id"] in ids:
                                    self.set_plan_todo(shop, record_id, plan, added=True)

    def create_todo(self, shop, name):
        task = dict.fromkeys(TODO_FIELDS, "")
        task.update(id=uuid4().hex, name=name)
        self.set_plan_todo(shop, None, task, added=True)

    def set_plan_todo(self, shop, record_id, plan, *, added):
        todos = self.todos.setdefault(shop, {})
        plan_id = plan["id"]
        item = todos.get(plan_id)
        if item is None:
            if not added:
                return
            item = todos[plan_id] = {field: plan[field] for field in TODO_FIELDS}
            item.update(conversation_id=record_id, completed=False)
        elif item["deleted"] == (not added):
            return
        item.update(deleted=not added, updated_at=business_now().isoformat())

    def change_todo(self, shop, plan_id, action):
        item = self.todos.get(shop, {}).get(plan_id)
        if item is None:
            return
        timestamp = business_now().isoformat()
        if action == "complete" and not item["deleted"] and not item["completed"]:
            item.update(completed=True, completed_at=timestamp)
        elif action == "delete" and not item["deleted"]:
            item["deleted"] = True
        elif action == "restore" and item["deleted"]:
            item["deleted"] = False
        else:
            return
        item["updated_at"] = timestamp

    def sync_todo_plan(self, shop, plan):
        item = self.todos.get(shop, {}).get(plan["id"])
        if item is not None:
            item.update({field: plan[field] for field in TODO_FIELDS})
            item["updated_at"] = business_now().isoformat()


def state():
    if "business" not in st.session_state:
        st.session_state.business = BrowserData()
    return st.session_state.business


def current_shop():
    return st.session_state.get("shop", 0)
