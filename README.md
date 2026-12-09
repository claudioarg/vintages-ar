# vintages-ar: what did Argentina's official series say at the time?

Official statistics change after publication, and the download link only gives today's version.
This project keeps every version it sees, so you can ask what a series looked like **as of** a date
and list what was revised.

> **The revision history starts at the first capture: 2026-12-09 (UTC).** Nothing published or
> revised before that can be recovered, and as of today there are **no revisions recorded yet**.
> The store becomes useful as captures accumulate.

## What is in it

| Source | Series | Observations at first capture |
|---|---:|---:|
| BCRA statistics API v4.0 | 8 | 43,093 |
| INDEC CPI by division and region | 126 | 14,994 |

The BCRA series are international reserves (id 1), wholesale exchange rate (5), BADLAR rate (7),
monetary base (15), monthly and year-on-year inflation (27, 28), CER (30) and UVA (31). A second
capture 17 seconds after the first added no rows, as expected.

## Use

```bash
pip install -r requirements.txt
python -m vintages restore           # build data/vintages.db from store/vintages.sql
python -m vintages capture           # download both sources, store only what changed
python -m vintages status
uvicorn vintages.api:app             # then open http://127.0.0.1:8000/docs
pytest
```

```
GET /series
GET /series/ipc.0.Nacional?as_of=2026-12-09&start=2026-08-01
GET /series/bcra.5/revisions
```

Asking for `as_of=2026-12-08` returns an empty list: the store had seen nothing yet.

## How it works

- One append-only table: `(series_id, obs_date, captured_at, value)`. `obs_date` is the period the
  number describes; `captured_at` is when the store first saw it. A new row is written only when a
  value appears, changes or disappears (`NULL`).
- Each capture downloads the **full** history of every series, so late corrections of old dates
  are noticed.
- A capture is one transaction. It is rejected if a series shrank by more than 10%, so a truncated
  download is not recorded as a mass deletion.
- [`.github/workflows/capture.yml`](.github/workflows/capture.yml) runs daily and commits
  `store/vintages.sql`, a text copy of the database that git can diff and compress. It only runs
  once the repository is on GitHub with Actions enabled; it has not been run there yet.

## Limitations

- `captured_at` is when this store saw a value, **not** when the agency published it. With a daily
  schedule it can be a day late, and changes made and undone within a day are missed.
- Dates in `as_of` are UTC days.
- A value that changes is recorded as a revision whatever the reason: a real correction, a change
  of base or rounding, or an error that was later fixed.
- If the workflow stops (GitHub disables schedules in inactive public repositories), the gap cannot
  be filled later.
- Only the CPI index level is kept, not the published percentage changes. Eight BCRA series out of
  the whole catalogue.
- The text copy grows with every capture; a long-running deployment would need a better home.

## Sources and inspiration

- [BCRA statistics API](https://api.bcra.gob.ar/estadisticas/v4.0/monetarias).
- [INDEC CPI series](https://www.indec.gob.ar/ftp/cuadros/economia/serie_ipc_divisiones.csv).
- [simonw/git-history](https://github.com/simonw/git-history): the idea of turning repeated
  snapshots into a queryable change history.
- [datosgobar/series-tiempo-ar-api](https://github.com/datosgobar/series-tiempo-ar-api): the
  official API for Argentine time series.

No code was copied from either.

Built with AI assistance.
