import os
import threading
import time

import gspread
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

app = FastAPI()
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
    _spreadsheet.duplicate_sheet(template.id, new_sheet_name=body.event_name)
    return {"event_name": body.event_name}


@app.get("/api/safety")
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
    threading.Thread(target=_fetch, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=8000)
