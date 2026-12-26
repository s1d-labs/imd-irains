"""imd-irains family: the open JSON API of IMD iRAINS (https://irainshydro.imd.gov.in:3000/api/v1/, POST JSON, no login, no token).

One project, `imd-irains`; one queue item = one (kind, date) call. The answer is national; the task keeps it raw (gzip) and stores
one record with the Maharashtra rows (state_code 106; for subdivisions the Maharashtra subdivisions, see MH_SUBDIVISIONS).
Kinds: station (rain per station per day: served for a rolling window of about 60 days only), district, block, subdivision
(rain, normal and departure per day: values exist from 2025-06).
Setup runs daily and seeds the last RECENT_DAYS days again with today's date in the key: later runs capture later corrections
(`is_verified`, `verified_at` in the station rows). SEED_PAST=1 seeds the backfill (district, block, subdivision from 2025-06-01;
station for the last 70 days).
"""
import datetime
import json
import os
from pathlib import Path

FAMILY = json.loads((Path(__file__).parent / "scrape.json").read_text())["family"]
API = "https://irainshydro.imd.gov.in:3000/api/v1/"
MH_STATE_CODE = 106
MH_SUBDIVISIONS = ("104", "105", "106", "109")   # Konkan & Goa, Madhya Maharashtra, Marathwada, Vidarbha (codes from the answers; checked in tests)
FIRST_DATE = datetime.date(2025, 6, 1)
STATION_WINDOW_DAYS = 70
RECENT_DAYS = 4
KINDS = {  # kind -> (endpoint, body for a date)
    "station": ("fetchStationDataNew", lambda d: {"Date": d}),
    "district": ("fetchDistrictData", lambda d: {"startDate": d, "endDate": d, "mode": "Departure"}),
    "block": ("fetchBlockData", lambda d: {"startDate": d, "endDate": d, "mode": "Departure"}),
    "subdivision": ("fetchSubDivisionData", lambda d: {"startDate": d, "endDate": d, "mode": "Departure"}),
}


def job_key(kind, date, snapshot):
    return f"{kind}|{date}|{snapshot}"


def jobs(today, backfill):
    """[(kind, date, snapshot)]."""
    out = []
    snap = today.isoformat()
    for i in range(1, RECENT_DAYS + 1):
        d = (today - datetime.timedelta(days=i)).isoformat()
        out += [(k, d, snap) for k in KINDS]
    if backfill:
        d = FIRST_DATE
        while d <= today - datetime.timedelta(days=RECENT_DAYS + 1):
            for k in KINDS:
                if k != "station" or (today - d).days <= STATION_WINDOW_DAYS:
                    out.append((k, d.isoformat(), "backfill"))
            d += datetime.timedelta(days=1)
    return out


def items(joblist, limit=None):
    out = [{"key": job_key(*j), "payload": {"kind": j[0], "date": j[1], "snapshot": j[2], "expected": 1}} for j in joblist]
    return out[:limit] if limit else out


LIMIT = int(os.environ["SEED_LIMIT"]) if os.environ.get("SEED_LIMIT") else None
BACKFILL = os.environ.get("SEED_PAST") == "1" or LIMIT is not None
TODAY = datetime.date.today()

PROJECTS = [{
    "name": FAMILY, "title": "IMD iRAINS daily rain (station, district, block, subdivision)",
    "task": "crawl", "target": "irainshydro.imd.gov.in", "env": {"API": API}, "probe": f"{FAMILY}:api",
    "unit_label": "daily answer", "record_label": "daily answer (Maharashtra rows)", "items": items(jobs(TODAY, BACKFILL), LIMIT),
}]

PROBES = [{"name": f"{FAMILY}:api", "url": "https://irainshydro.imd.gov.in/", "expect": "iRAINS"}]
