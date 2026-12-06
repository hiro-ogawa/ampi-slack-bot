import logging
import os

import coloredlogs
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from settings import settings

load_dotenv()

if os.environ.get("DEBUG"):
    coloredlogs.install(level=logging.DEBUG)

app = App(token=os.environ["SLACK_BOT_TOKEN"])


@app.event("message")
def handle_message(message, say):
    if message.get("subtype") is None:
        say(message["text"])


if __name__ == "__main__":
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
