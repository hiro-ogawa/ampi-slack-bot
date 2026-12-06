import os
import threading
import time
from datetime import datetime

from contextlib import asynccontextmanager

import gspread
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
    threading.Thread(target=_fetch, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan)
_records: list[dict] = []
_gc: gspread.Client | None = None
_spreadsheet: gspread.Spreadsheet | None = None


def _fetch():
    global _gc, _spreadsheet
    _gc = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    _spreadsheet = _gc.open_by_key(os.environ["GOOGLE_SPREADSHEET_ID"])
    while True:
        global _records
        _records = _spreadsheet.sheet1.get_all_records()
        time.sleep(30)


class EventRequest(BaseModel):
    event_name: str


@app.post("/api/event")
def create_event(body: EventRequest):
    if _spreadsheet is None:
        raise HTTPException(status_code=503, detail="Not ready")
    try:
        template = _spreadsheet.worksheet("template")
    except gspread.WorksheetNotFound:
        raise HTTPException(status_code=404, detail="template sheet not found")
    try:
        _spreadsheet.duplicate_sheet(template.id, new_sheet_name=body.event_name)
    except gspread.exceptions.APIError:
        pass
    return {"event_name": body.event_name}


class SafetyReport(BaseModel):
    event_name: str
    employee_id: int
    本人の安否: str
    出社可否: str
    家族の安否: str
    家屋の状況: str
    コメント: str = ""


@app.post("/api/safety")
def post_safety(body: SafetyReport):
    if _spreadsheet is None:
        raise HTTPException(status_code=503, detail="Not ready")
    try:
        sheet = _spreadsheet.worksheet(body.event_name)
    except gspread.WorksheetNotFound:
        raise HTTPException(status_code=404, detail=f"sheet '{body.event_name}' not found")
    records = sheet.get_all_records()
    now = datetime.now().strftime("%Y/%m/%d %H:%M")
    row = next((i + 2 for i, r in enumerate(records) if str(r.get("ユーザーID")) == str(body.employee_id)), None)
    values = [body.本人の安否, body.出社可否, body.家族の安否, body.家屋の状況, "登録", now, "Slack", body.コメント]
    headers = sheet.row_values(1)
    cols = {
        "本人の安否": headers.index("本人の安否") + 1,
        "出社可否": headers.index("出社可否") + 1,
        "家族の安否": headers.index("家族の安否") + 1,
        "家屋の状況": headers.index("家屋の状況") + 1,
        "安否代行": headers.index("安否代行") + 1,
        "返答日時": headers.index("返答日時") + 1,
        "応答区分": headers.index("応答区分") + 1,
        "コメント": headers.index("コメント") + 1,
    }
    if row:
        for key, val in zip(["本人の安否", "出社可否", "家族の安否", "家屋の状況", "安否代行", "返答日時", "応答区分", "コメント"], values):
            sheet.update_cell(row, cols[key], val)
    else:
        name_col = headers.index("利用者名") + 1
        no_col = headers.index("No") + 1
        new_row = len(records) + 2
        sheet.update_cell(new_row, no_col, new_row - 1)
        sheet.update_cell(new_row, name_col, str(body.employee_id))
        uid_col = headers.index("ユーザーID") + 1
        sheet.update_cell(new_row, uid_col, body.employee_id)
        for key, val in zip(["本人の安否", "出社可否", "家族の安否", "家屋の状況", "安否代行", "返答日時", "応答区分", "コメント"], values):
            sheet.update_cell(new_row, cols[key], val)
    return {"status": "ok"}


@app.get("/api/safety/list")
def get_safety(event_name: str, employee_id: int | None = None):
    if _spreadsheet is None:
        raise HTTPException(status_code=503, detail="Not ready")
    try:
        sheet = _spreadsheet.worksheet(event_name)
    except gspread.WorksheetNotFound:
        raise HTTPException(status_code=404, detail=f"sheet '{event_name}' not found")
    records = sheet.get_all_records()
    if employee_id is not None:
        return [r for r in records if str(r.get("ユーザーID")) == str(employee_id)]
    return records


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
