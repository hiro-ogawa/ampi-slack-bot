import logging
import os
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


@app.event("message")
def handle_message(message, say):
    if message.get("subtype") is None:
        say(message["text"])


REQUIRED_FIELDS = ["本人の安否", "出社可否", "家族の安否", "家屋の状況", "安否代行", "返答日時", "応答区分"]


def build_safety_blocks(event_name: str) -> list:
    res = requests.get(f"{DUMMY_SERVER_URL}/api/safety", params={"event_name": event_name})
    records = res.json()
    employee_ids = {str(m.employee_id) for m in settings.safety_check.members}
    answered = {
        str(r["ユーザーID"])
        for r in records
        if str(r["ユーザーID"]) in employee_ids and all(r.get(f) for f in REQUIRED_FIELDS)
    }
    lines = []
    for m in settings.safety_check.members:
        status = "✅ 回答済" if str(m.employee_id) in answered else "⏳ 未回答"
        lines.append(f"<@{m.slack_user_id}>  {status}")
    return [
        {"type": "header", "text": {"type": "plain_text", "text": f"📋 {event_name} - 安否確認状況"}},
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {"type": "actions", "block_id": f"ampi_{event_name}", "elements": [
            {"type": "button", "text": {"type": "plain_text", "text": "🔄 更新"}, "action_id": "refresh_safety"}
        ]},
    ]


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
    client.chat_postMessage(
        channel=settings.safety_check.channel_id,
        blocks=build_safety_blocks(sheet_name),
        text=f"{sheet_name} - 安否確認状況",
    )


@app.action("refresh_safety")
def handle_refresh(ack, body, client):
    ack()
    block_id = next(b["block_id"] for b in body["message"]["blocks"] if b.get("block_id", "").startswith("ampi_"))
    event_name = block_id.removeprefix("ampi_")
    client.chat_update(
        channel=body["channel"]["id"],
        ts=body["message"]["ts"],
        blocks=build_safety_blocks(event_name),
        text=f"{event_name} - 安否確認状況",
    )


if __name__ == "__main__":
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
