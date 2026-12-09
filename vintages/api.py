"""Read-only HTTP API.  Run: uvicorn vintages.api:app"""
import datetime as dt
import os
from contextlib import closing

from fastapi import FastAPI, HTTPException

from . import store

app = FastAPI(title="vintages-ar", description="What did this store know, and when?")


def _db():
    return closing(store.connect(os.environ.get("VINTAGES_DB", "data/vintages.db")))


def _series(conn, series_id):
    row = conn.execute("SELECT source, title FROM series WHERE id = ?", (series_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"unknown series {series_id}")
    first = conn.execute("SELECT MIN(captured_at) FROM captures WHERE source = ?", (row[0],)).fetchone()[0]
    return {"id": series_id, "source": row[0], "title": row[1], "first_capture": first}


@app.get("/series")
def list_series():
    with _db() as conn:
        return [{"id": i, "title": t} for i, t in conn.execute("SELECT id, title FROM series ORDER BY id")]


@app.get("/series/{series_id}")
def read_series(series_id: str, as_of: dt.date | None = None,
                start: dt.date | None = None, end: dt.date | None = None):
    """Values as known at the end of `as_of` (UTC); latest values if omitted.

    Dates before `first_capture` return nothing: the store cannot know what was published then.
    """
    cutoff = f"{as_of.isoformat()}T23:59:59Z" if as_of else "9999"
    with _db() as conn:
        meta = _series(conn, series_id)
        data = [{"date": d, "value": v} for d, v in store.as_of(conn, series_id, cutoff)
                if (start is None or d >= start.isoformat()) and (end is None or d <= end.isoformat())]
    return {**meta, "as_of": as_of, "observations": data}


@app.get("/series/{series_id}/revisions")
def read_revisions(series_id: str):
    with _db() as conn:
        return {**_series(conn, series_id), "revisions": store.revisions(conn, series_id)}
