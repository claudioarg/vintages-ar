"""Command line: capture, status, dump, restore.  See `python -m vintages -h`."""
import argparse
import datetime as dt
import sys

from . import sources, store

SOURCES = {"bcra": sources.bcra, "indec": sources.indec}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m vintages")
    parser.add_argument("command", choices=["capture", "status", "dump", "restore"])
    parser.add_argument("--db", default="data/vintages.db")
    parser.add_argument("--sql", default="store/vintages.sql", help="text copy of the store")
    parser.add_argument("--force", action="store_true", help="accept a source that shrank by over 10%%")
    args = parser.parse_args(argv)

    if args.command == "restore":
        store.restore(args.sql, args.db).close()
        return 0
    conn = store.connect(args.db)
    failed = 0
    if args.command == "capture":
        for name, fetch in SOURCES.items():
            try:  # one source being down must not lose the other one's vintage
                series = fetch()
                now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                counts = store.capture(conn, name, now, series, force=args.force)
                print(f"{name} {now}: {len(series)} series, {counts}")
            except Exception as error:
                failed = 1
                print(f"{name}: FAILED, nothing recorded: {error}", file=sys.stderr)
    elif args.command == "dump":
        store.dump(conn, args.sql)
    else:
        for row in conn.execute("SELECT source, captured_at, new, revised, removed FROM captures ORDER BY 2, 1"):
            print("{} {}  new={} revised={} removed={}".format(*row))
        n_series, n_rows = conn.execute("SELECT COUNT(DISTINCT series_id), COUNT(*) FROM observations").fetchone()
        print(f"{n_series} series, {n_rows} stored versions")
    conn.close()
    return failed


if __name__ == "__main__":
    sys.exit(main())
