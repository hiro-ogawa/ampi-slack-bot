import os
import threading
import time

import gspread
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

app = FastAPI()
_records: list[dict] = []


def _fetch():
    gc = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    sheet = gc.open_by_key(os.environ["GOOGLE_SPREADSHEET_ID"]).sheet1
    while True:
        global _records
        _records = sheet.get_all_records()
        time.sleep(30)


@app.get("/api/safety")
def get_safety(employee_id: int | None = None):
    if employee_id is not None:
        return [r for r in _records if str(r.get("ユーザーID")) == str(employee_id)]
    return _records


if __name__ == "__main__":
    threading.Thread(target=_fetch, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=8000)
