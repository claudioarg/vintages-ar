"""Download and parse the two sources. Each returns {series_id: (title, {obs_date: value})}."""
import csv
import io
import time
import unicodedata

import requests

BCRA_URL = "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"
INDEC_URL = "https://www.indec.gob.ar/ftp/cuadros/economia/serie_ipc_divisiones.csv"
HEADERS = {"User-Agent": "vintages-ar/0.1"}
PAGE = 3000  # largest page the BCRA API accepts

# id in the BCRA catalogue
BCRA_SERIES = (1, 5, 7, 15, 27, 28, 30, 31)


def _get(url, **params):
    for attempt in range(3):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=60)
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def bcra(ids=BCRA_SERIES):
    catalogue = {r["idVariable"]: r for r in _get(BCRA_URL, limit=PAGE).json()["results"]}
    series = {}
    for variable in ids:
        rows, offset = [], 0
        while True:
            payload = _get(f"{BCRA_URL}/{variable}", limit=PAGE, offset=offset).json()
            page = payload["results"][0]["detalle"]
            rows += page
            offset += PAGE
            if offset >= payload["metadata"]["resultset"]["count"] or not page:
                break
        expected = payload["metadata"]["resultset"]["count"]
        values = {r["fecha"]: float(r["valor"]) for r in rows}
        if len(values) != expected:
            raise ValueError(f"BCRA {variable}: got {len(values)} dates, API reports {expected}")
        meta = catalogue[variable]
        title = f"{meta['descripcion'].strip()} ({meta['unidadExpresion']})"
        series[f"bcra.{variable}"] = (title, values)
    return series


def _slug(text):
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return ascii_text.strip().replace(" ", "_")


def parse_ipc(content):
    """Index level (base December 2016 = 100) by item and region."""
    series = {}
    for row in csv.DictReader(io.StringIO(content.decode("latin-1")), delimiter=";"):
        raw = row["Indice_IPC"].strip()
        if raw in ("", "NA"):
            continue
        period = row["Periodo"]
        series_id = f"ipc.{_slug(row['Codigo'])}.{_slug(row['Region'])}"
        title = f"CPI {row['Descripcion'] or row['Codigo']}, {row['Region']} (index, Dec 2016 = 100)"
        values = series.setdefault(series_id, (title, {}))[1]
        date = f"{period[:4]}-{period[4:6]}-01"
        if date in values:
            raise ValueError(f"duplicate row for {series_id} {date}")
        values[date] = float(raw.replace(",", "."))
    if not series:
        raise ValueError("no CPI rows parsed")
    return series


def indec():
    return parse_ipc(_get(INDEC_URL).content)
