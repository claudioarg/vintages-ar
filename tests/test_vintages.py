import pytest
from fastapi.testclient import TestClient

from vintages import sources, store
from vintages.api import app

JAN, FEB, MAR = "2026-01-10T12:00:00Z", "2026-02-10T12:00:00Z", "2026-03-10T12:00:00Z"


def snapshot(**values):
    return {"s": ("A series", {k.replace("_", "-"): v for k, v in values.items()})}


@pytest.fixture
def db(tmp_path):
    conn = store.connect(tmp_path / "v.db")
    store.capture(conn, "src", JAN, snapshot(d_1=10.0, d_2=20.0))
    store.capture(conn, "src", FEB, snapshot(d_1=11.0, d_2=20.0, d_3=30.0))
    yield conn
    conn.close()


def test_as_of_returns_what_was_known_then(db):
    assert store.as_of(db, "s", "2025-12-31T23:59:59Z") == []
    assert store.as_of(db, "s", JAN) == [("d-1", 10.0), ("d-2", 20.0)]
    assert store.as_of(db, "s", FEB) == [("d-1", 11.0), ("d-2", 20.0), ("d-3", 30.0)]


def test_only_changes_are_stored(db):
    assert db.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 4
    assert store.revisions(db, "s") == [
        {"obs_date": "d-1", "old_value": 10.0, "new_value": 11.0, "captured_at": FEB}]


def test_removed_value_leaves_history_intact(db):
    values = {f"d-{i}": float(i) for i in range(10)}
    store.capture(db, "other", JAN, {"o": ("Other", values)})
    del values["d-9"]
    assert store.capture(db, "other", FEB, {"o": ("Other", values)})["removed"] == 1
    assert len(store.as_of(db, "o", JAN)) == 10
    assert len(store.as_of(db, "o", FEB)) == 9


def test_truncated_download_is_rejected_and_nothing_written(db):
    with pytest.raises(ValueError, match="truncated"):
        store.capture(db, "src", MAR, snapshot(d_1=11.0))
    with pytest.raises(ValueError, match="truncated"):  # a whole series missing
        store.capture(db, "src", MAR, {})
    assert db.execute("SELECT COUNT(*) FROM captures").fetchone()[0] == 2


def test_captures_cannot_go_back_in_time(db):
    with pytest.raises(ValueError, match="not after"):
        store.capture(db, "src", JAN, snapshot(d_1=1.0, d_2=2.0, d_3=3.0))


def test_dump_and_restore(db, tmp_path):
    store.dump(db, tmp_path / "v.sql")
    copy = store.restore(tmp_path / "v.sql", tmp_path / "copy.db")
    assert store.as_of(copy, "s", JAN) == store.as_of(db, "s", JAN)
    assert store.revisions(copy, "s") == store.revisions(db, "s")
    copy.close()


def test_parse_ipc():
    content = ("Codigo;Descripcion;Clasificador;Periodo;Indice_IPC;v_m_IPC;v_i_a_IPC;Region\r\n"
               "0;NIVEL GENERAL;x;201701;101,5859;1,6;NA;GBA\r\n"
               "Núcleo;;x;201701;NA;NA;NA;GBA\r\n").encode("latin-1")
    assert sources.parse_ipc(content) == {
        "ipc.0.GBA": ("CPI NIVEL GENERAL, GBA (index, Dec 2016 = 100)", {"2017-01-01": 101.5859})}


def test_api(db, monkeypatch):
    monkeypatch.setenv("VINTAGES_DB", db.execute("PRAGMA database_list").fetchone()[2])
    client = TestClient(app)
    body = client.get("/series/s", params={"as_of": "2026-01-10"}).json()
    assert [o["value"] for o in body["observations"]] == [10.0, 20.0]
    assert body["first_capture"] == JAN
    assert client.get("/series/s", params={"as_of": "2025-01-01"}).json()["observations"] == []
    assert len(client.get("/series/s/revisions").json()["revisions"]) == 1
    assert client.get("/series/nope").status_code == 404
    assert client.get("/series/s", params={"as_of": "yesterday"}).status_code == 422
