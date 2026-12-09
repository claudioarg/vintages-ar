"""Append-only bitemporal store.

Two time axes per value: `obs_date` (the period the number describes) and `captured_at`
(when this store first saw it). Rows are never updated or deleted, so any past state can be
rebuilt. A NULL value means the source stopped publishing that observation.
"""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS series (id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS captures (
    source TEXT NOT NULL, captured_at TEXT NOT NULL, new INTEGER, revised INTEGER, removed INTEGER,
    PRIMARY KEY (source, captured_at));
CREATE TABLE IF NOT EXISTS observations (
    series_id TEXT NOT NULL, obs_date TEXT NOT NULL, captured_at TEXT NOT NULL, value REAL,
    PRIMARY KEY (series_id, obs_date, captured_at));
"""

# Latest version of every observation known at :cutoff. SQLite takes the bare column `value`
# from the row that holds MAX(captured_at).
_AS_OF = """
SELECT obs_date, value, MAX(captured_at) AS captured_at FROM observations
WHERE series_id = :series AND captured_at <= :cutoff
GROUP BY obs_date ORDER BY obs_date
"""


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def capture(conn, source, captured_at, series, force=False):
    """Record one full download of a source.

    `series` maps series id to (title, {obs_date: value}). It must be the complete history,
    because anything missing from it is recorded as removed.
    """
    last = conn.execute("SELECT MAX(captured_at) FROM captures WHERE source = ?", (source,)).fetchone()[0]
    if last is not None and captured_at <= last:
        raise ValueError(f"captured_at {captured_at} is not after the last capture {last}")

    known = [r[0] for r in conn.execute("SELECT id FROM series WHERE source = ?", (source,))]
    counts = {"new": 0, "revised": 0, "removed": 0}
    rows = []
    for series_id in sorted(set(known) | set(series)):
        values = series.get(series_id, (None, {}))[1]
        before = {d: v for d, v in as_of(conn, series_id, captured_at) if v is not None}
        # A truncated download must not be recorded as a mass deletion.
        if not force and len(values) < 0.9 * len(before):
            raise ValueError(f"{series_id}: {len(values)} values, store has {len(before)}. "
                             "Looks truncated; use --force if the source really shrank.")
        for date, value in values.items():
            if date not in before:
                counts["new"] += 1
            elif before[date] != value:
                counts["revised"] += 1
            else:
                continue
            rows.append((series_id, date, captured_at, value))
        for date in before.keys() - values.keys():
            counts["removed"] += 1
            rows.append((series_id, date, captured_at, None))

    with conn:  # one transaction: a capture is all or nothing
        conn.executemany("INSERT OR IGNORE INTO series VALUES (?, ?, ?)",
                         [(i, source, title) for i, (title, _) in series.items()])
        conn.executemany("INSERT INTO observations VALUES (?, ?, ?, ?)", sorted(rows, key=lambda r: r[:2]))
        conn.execute("INSERT INTO captures VALUES (?, ?, ?, ?, ?)",
                     (source, captured_at, counts["new"], counts["revised"], counts["removed"]))
    return counts


def as_of(conn, series_id, cutoff):
    """[(obs_date, value)] as known at `cutoff` (an ISO timestamp, UTC)."""
    cursor = conn.execute(_AS_OF, {"series": series_id, "cutoff": cutoff})
    return [(date, value) for date, value, _ in cursor if value is not None]


def revisions(conn, series_id):
    """Every change after the first version of an observation, oldest first."""
    cursor = conn.execute("""
        SELECT obs_date, old_value, value, captured_at FROM (
            SELECT obs_date, value, captured_at,
                   LAG(value) OVER w AS old_value, ROW_NUMBER() OVER w AS version
            FROM observations WHERE series_id = ?
            WINDOW w AS (PARTITION BY obs_date ORDER BY captured_at))
        WHERE version > 1 ORDER BY captured_at, obs_date""", (series_id,))
    return [dict(zip(("obs_date", "old_value", "new_value", "captured_at"), r)) for r in cursor]


def dump(conn, path):
    """Write the store as SQL text, which git can diff and compress well."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as out:
        out.writelines(line + "\n" for line in conn.iterdump())


def restore(sql_path, db_path):
    if Path(db_path).exists():
        raise FileExistsError(f"{db_path} already exists; remove it before restoring")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(Path(sql_path).read_text(encoding="utf-8"))
    return conn
