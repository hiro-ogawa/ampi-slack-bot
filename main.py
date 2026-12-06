import logging
import os
import threading
from datetime import datetime

import coloredlogs
import requests
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from settings import settings

load_dotenv()

if os.environ.get("DEBUG"):
    coloredlogs.install(level=logging.DEBUG)

app = App(token=os.environ["SLACK_BOT_TOKEN"])
DUMMY_SERVER_URL = os.environ.get("DUMMY_SERVER_URL", "http://localhost:8000")

# sheet_name -> threading.Event (setされたら停止)
_auto_refresh_events: dict[str, threading.Event] = {}


@app.event("message")
def handle_message(message, say):
    if message.get("subtype") is None and message.get("channel_type") != "im":
        say(message["text"])


REQUIRED_FIELDS = ["本人の安否", "出社可否", "家族の安否", "家屋の状況", "安否代行", "返答日時", "応答区分"]


def build_safety_blocks(event_name: str) -> list:
    res = requests.get(f"{DUMMY_SERVER_URL}/api/safety/list", params={"event_name": event_name})
    records = res.json() if res.ok else []
    employee_ids = {str(m.employee_id) for m in settings.safety_check.members}
    answered = {
        str(r["ユーザーID"])
        for r in records
        if isinstance(r, dict) and str(r.get("ユーザーID")) in employee_ids and all(r.get(f) for f in REQUIRED_FIELDS)
    }
    lines = []
    for m in settings.safety_check.members:
        status = "✅ 回答済" if str(m.employee_id) in answered else "⏳ 未回答"
        lines.append(f"<@{m.slack_user_id}>  {status}")

    updated_at = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
    is_auto = event_name in _auto_refresh_events and not _auto_refresh_events[event_name].is_set()
    auto_label = "🟢 自動更新: ON" if is_auto else "⚫ 自動更新: OFF"
    toggle_action = "stop_auto_refresh" if is_auto else "start_auto_refresh"
    toggle_label = "⏹ 自動更新を停止" if is_auto else "▶ 自動更新を開始"

    return [
        {"type": "header", "text": {"type": "plain_text", "text": f"📋 {event_name} - 安否確認状況"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": f"{auto_label}　｜　更新日時: {updated_at}"}]},
        {"type": "actions", "block_id": f"ampi_{event_name}", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": "🔄 今すぐ更新"}, "action_id": "refresh_safety"},
            {"type": "button", "text": {"type": "plain_text", "text": toggle_label}, "action_id": toggle_action,
             "value": event_name},
        ]},
    ]


def auto_refresh(client, channel: str, ts: str, sheet_name: str, interval: int = 30):
    stop_event = _auto_refresh_events[sheet_name]
    employee_ids = {str(m.employee_id) for m in settings.safety_check.members}
    while not stop_event.wait(interval):
        blocks = build_safety_blocks(sheet_name)
        client.chat_update(channel=channel, ts=ts, blocks=blocks, text=f"{sheet_name} - 安否確認状況")
        res = requests.get(f"{DUMMY_SERVER_URL}/api/safety/list", params={"event_name": sheet_name})
        records = res.json() if res.ok else []
        answered = {
            str(r["ユーザーID"])
            for r in records
            if isinstance(r, dict) and str(r.get("ユーザーID")) in employee_ids and all(r.get(f) for f in REQUIRED_FIELDS)
        }
        if answered >= employee_ids:
            stop_event.set()
    # 停止後に最終更新
    client.chat_update(
        channel=channel, ts=ts,
        blocks=build_safety_blocks(sheet_name),
        text=f"{sheet_name} - 安否確認状況",
    )


@app.command("/ampi")
def handle_ampi(ack, client, command):
    ack()
    event_name = command["text"].strip()
    if not event_name:
        client.chat_postMessage(channel=command["channel_id"], text="使い方: `/ampi [イベント名]`")
        return
    now = datetime.now().strftime("%Y-%m-%d %H-%M")
    sheet_name = f"{event_name} {now}"
    res = requests.post(f"{DUMMY_SERVER_URL}/api/event", json={"event_name": sheet_name})
    if not res.ok:
        client.chat_postMessage(channel=command["channel_id"], text=f"エラー: {res.text}")
        return
    _auto_refresh_events[sheet_name] = threading.Event()
    post = client.chat_postMessage(
        channel=settings.safety_check.channel_id,
        blocks=build_safety_blocks(sheet_name),
        text=f"{sheet_name} - 安否確認状況",
    )
    threading.Thread(
        target=auto_refresh,
        args=(client, settings.safety_check.channel_id, post["ts"], sheet_name),
        daemon=True,
    ).start()
    for m in settings.safety_check.members:
        dm = client.conversations_open(users=m.slack_user_id)
        dm_channel = dm["channel"]["id"]
        post_res = client.chat_postMessage(
            channel=dm_channel,
            text="安否確認の回答をお願いします",
            blocks=[
                {"type": "section", "text": {"type": "mrkdwn", "text": f"*{event_name}*の安否確認に回答してください"}},
                {"type": "actions", "block_id": f"ampi_{sheet_name}", "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "安否を回答する"},
                     "action_id": "open_safety_modal", "value": "placeholder"}
                ]},
            ],
        )
        ts = post_res["ts"]
        client.chat_update(
            channel=dm_channel, ts=ts,
            text="安否確認の回答をお願いします",
            blocks=[
                {"type": "section", "text": {"type": "mrkdwn", "text": f"*{event_name}*の安否確認に回答してください"}},
                {"type": "actions", "block_id": f"ampi_{sheet_name}", "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "安否を回答する"},
                     "action_id": "open_safety_modal", "value": f"{sheet_name}:{m.employee_id}:{dm_channel}:{ts}"}
                ]},
            ],
        )


def build_safety_modal(sheet_name: str, employee_id: int, dm_channel: str, ts: str, current: dict = {}) -> dict:
    def options(values):
        return [{"text": {"type": "plain_text", "text": v}, "value": v} for v in values]

    def select(values, key):
        el = {"type": "static_select", "action_id": "value", "options": options(values)}
        if current.get(key):
            el["initial_option"] = {"text": {"type": "plain_text", "text": current[key]}, "value": current[key]}
        return el

    return {
        "type": "modal",
        "callback_id": "submit_safety",
        "private_metadata": f"{sheet_name}:{employee_id}:{dm_channel}:{ts}",
        "title": {"type": "plain_text", "text": "安否確認"},
        "submit": {"type": "plain_text", "text": "送信"},
        "blocks": [
            {"type": "input", "block_id": "honin", "label": {"type": "plain_text", "text": "本人の安否"},
             "element": select(["安全", "負傷", "不明"], "本人の安否")},
            {"type": "input", "block_id": "shukkin", "label": {"type": "plain_text", "text": "出社可否"},
             "element": select(["出社済", "概ね1時間以内", "概ね3時間以内", "その他"], "出社可否")},
            {"type": "input", "block_id": "kazoku", "label": {"type": "plain_text", "text": "家族の安否"},
             "element": select(["全員無事", "負傷者あり", "不明"], "家族の安否")},
            {"type": "input", "block_id": "kaoku", "label": {"type": "plain_text", "text": "家屋の状況"},
             "element": select(["無事", "一部損壊", "全壊", "不明"], "家屋の状況")},
            {"type": "input", "block_id": "comment", "optional": True, "label": {"type": "plain_text", "text": "コメント"},
             "element": {"type": "plain_text_input", "action_id": "value", "multiline": True,
                         **({"initial_value": current["コメント"]} if current.get("コメント") else {})}},
        ],
    }


@app.action("open_safety_modal")
def handle_open_modal(ack, body, client):
    ack()
    sheet_name, employee_id, dm_channel, ts = body["actions"][0]["value"].split(":", 3)
    res = requests.get(f"{DUMMY_SERVER_URL}/api/safety/list", params={"event_name": sheet_name, "employee_id": int(employee_id)})
    current = res.json()[0] if res.ok and res.json() else {}
    client.views_open(trigger_id=body["trigger_id"], view=build_safety_modal(sheet_name, int(employee_id), dm_channel, ts, current))


@app.view("submit_safety")
def handle_submit_safety(ack, body, view, client):
    ack()
    sheet_name, employee_id, dm_channel, ts = view["private_metadata"].split(":", 3)
    v = view["state"]["values"]
    honin = v["honin"]["value"]["selected_option"]["value"]
    shukkin = v["shukkin"]["value"]["selected_option"]["value"]
    kazoku = v["kazoku"]["value"]["selected_option"]["value"]
    kaoku = v["kaoku"]["value"]["selected_option"]["value"]
    comment = v["comment"]["value"]["value"] or ""
    requests.post(f"{DUMMY_SERVER_URL}/api/safety", json={
        "event_name": sheet_name,
        "employee_id": int(employee_id),
        "本人の安否": honin,
        "出社可否": shukkin,
        "家族の安否": kazoku,
        "家屋の状況": kaoku,
        "コメント": comment,
    })
    lines = [f"本人の安否: {honin}", f"出社可否: {shukkin}", f"家族の安否: {kazoku}", f"家屋の状況: {kaoku}"]
    if comment:
        lines.append(f"コメント: {comment}")
    client.chat_update(
        channel=dm_channel, ts=ts,
        text="安否確認に回答しました",
        blocks=[
            {"type": "section", "text": {"type": "mrkdwn", "text": "✅ 安否確認に回答しました\n" + "\n".join(lines)}},
            {"type": "actions", "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "回答を変更する"},
                 "action_id": "open_safety_modal", "value": f"{sheet_name}:{employee_id}:{dm_channel}:{ts}"}
            ]},
        ],
    )


@app.action("refresh_safety")
def handle_refresh(ack, body, client):
    ack()
    block_id = next(b["block_id"] for b in body["message"]["blocks"] if b.get("block_id", "").startswith("ampi_"))
    event_name = block_id.removeprefix("ampi_")
    client.chat_update(
        channel=body["channel"]["id"], ts=body["message"]["ts"],
        blocks=build_safety_blocks(event_name),
        text=f"{event_name} - 安否確認状況",
    )


@app.action("stop_auto_refresh")
def handle_stop_auto_refresh(ack, body, client):
    ack()
    event_name = body["actions"][0]["value"]
    if event_name in _auto_refresh_events:
        _auto_refresh_events[event_name].set()
    client.chat_update(
        channel=body["channel"]["id"], ts=body["message"]["ts"],
        blocks=build_safety_blocks(event_name),
        text=f"{event_name} - 安否確認状況",
    )


@app.action("start_auto_refresh")
def handle_start_auto_refresh(ack, body, client):
    ack()
    event_name = body["actions"][0]["value"]
    channel = body["channel"]["id"]
    ts = body["message"]["ts"]
    _auto_refresh_events[event_name] = threading.Event()
    threading.Thread(target=auto_refresh, args=(client, channel, ts, event_name), daemon=True).start()
    client.chat_update(
        channel=channel, ts=ts,
        blocks=build_safety_blocks(event_name),
        text=f"{event_name} - 安否確認状況",
    )


if __name__ == "__main__":
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
