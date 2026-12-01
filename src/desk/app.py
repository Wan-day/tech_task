"""HTTP routes. Business logic (money, flagging, routing) lives in its own modules."""

import os
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import parse_qs, urlencode

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from desk.config import load_settings
from desk.data import DataError
from desk.sandbox import (
    SandboxError,
    delete_mark,
    fetch_all,
    fetch_today,
    make_client,
    put_mark,
)
from desk.today import LABELS, MARKS, History, build_rows, load_history

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
REASON_MIN, REASON_MAX = 3, 200

app = FastAPI(title="Sold-out desk")


@cache
def _history(data_dir: str, flags_path: str) -> History | DataError:
    return load_history(Path(data_dir), Path(flags_path))


def get_history() -> History | DataError:
    """Data pack and flag cache, loaded once per process."""
    return _history(
        os.environ.get("DESK_DATA_DIR", "data-pack/data"),
        os.environ.get("DESK_FLAGS", "cache/flags.json"),
    )


def get_sandbox() -> Iterator[httpx.Client | SandboxError]:
    client = make_client(load_settings())
    yield client
    if isinstance(client, httpx.Client):
        client.close()


HistoryDep = Annotated[History | DataError, Depends(get_history)]
SandboxDep = Annotated[httpx.Client | SandboxError, Depends(get_sandbox)]


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    history: HistoryDep,
    sandbox: SandboxDep,
    rep: str = "",
    done: str = "",
    error: str = "",
) -> HTMLResponse:
    context: dict[str, Any] = {
        "rep": rep,
        "done": done,
        "error": error,
        "problem": None,
        "warning": None,
        "rows": [],
        "reps": [],
        "marks": MARKS,
        "labels": LABELS,
        "today": None,
    }
    if isinstance(history, DataError):
        context["problem"] = f"Couldn't load the data pack: {history.message}"
    elif isinstance(sandbox, SandboxError):
        context["problem"] = f"Couldn't load today's sold-outs: {sandbox.message}"
    else:
        today = fetch_today(sandbox)
        if isinstance(today, SandboxError):
            context["problem"] = f"Couldn't load today's sold-outs: {today.message}"
        else:
            marks = fetch_all(sandbox, "/marks")
            if isinstance(marks, SandboxError):
                context["warning"] = f"Marks not shown: {marks.message}"
                marks = []
            by_merchant = {str(m.get("merchant_id")): m for m in marks}
            rows = build_rows(today.sold_outs, today.date, history, by_merchant)
            counts: dict[str, int] = {}
            for r in rows:
                counts[r.rep_id] = counts.get(r.rep_id, 0) + 1
            context.update(
                today=today,
                rows=[r for r in rows if not rep or r.rep_id == rep],
                reps=sorted(
                    ((rid, history.reps.get(rid, rid), n) for rid, n in counts.items()),
                    key=lambda t: t[1],
                ),
                total=len(rows),
            )
    return TEMPLATES.TemplateResponse(request, "index.html", context)


@app.post("/marks/{merchant_id}")
async def set_mark(
    merchant_id: str, request: Request, history: HistoryDep, sandbox: SandboxDep
) -> RedirectResponse:
    form = {k: v[0].strip() for k, v in parse_qs((await request.body()).decode()).items()}
    rep = form.get("rep", "")
    mark, reason, marked_by = (
        form.get("mark", ""),
        form.get("reason", ""),
        form.get("marked_by", ""),
    )

    def back(**params: str) -> RedirectResponse:
        query = urlencode({"rep": rep, **params})
        return RedirectResponse(f"/?{query}#{merchant_id}", status_code=303)

    if isinstance(history, DataError):
        return back(error=f"Couldn't load the data pack: {history.message}")
    if merchant_id not in set(history.merchants["merchant_id"]):
        return back(error=f"Unknown merchant {merchant_id}.")
    if mark != "remove" and mark not in MARKS:
        return back(error="Pick a mark.")
    if not REASON_MIN <= len(reason) <= REASON_MAX:
        return back(error=f"Say why in a sentence ({REASON_MIN}-{REASON_MAX} characters).")
    if marked_by not in history.reps:
        return back(error="Say who you are (your rep id, e.g. R10).")
    if isinstance(sandbox, SandboxError):
        return back(error=f"Mark not saved: {sandbox.message}")
    result = (
        delete_mark(sandbox, merchant_id, f"{marked_by}: {reason}")
        if mark == "remove"
        else put_mark(sandbox, merchant_id, mark, reason, marked_by)
    )
    if isinstance(result, SandboxError):
        return back(error=f"Mark not saved: {result.message}")
    return back(done=merchant_id)
