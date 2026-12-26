import datetime
import gzip
import json
from pathlib import Path

import pytest

import crawl
import family

PAGES = Path(__file__).parent / "pages"


def load(kind):
    return gzip.open(PAGES / f"{kind}_2026-12-24.json.gz").read()


def item(kind, snap="2026-12-26"):
    return {"key": family.job_key(kind, "2026-12-24", snap), "payload": {"kind": kind, "date": "2026-12-24", "snapshot": snap}}


@pytest.mark.parametrize("kind", list(family.KINDS))
def test_each_kind_parses(kind):
    key, data, files = crawl.result(item(kind), load(kind))
    assert key == family.job_key(kind, "2026-12-24", "2026-12-26")
    assert data["n_rows"] == len(data["rows"]) > 0
    assert data["national_rows"] >= data["n_rows"]
    assert files[0][0] == data["raw_path"] and files[0][0].startswith("raw/" + kind + "/")
    assert json.loads(gzip.decompress(files[0][1])) == json.loads(load(kind))   # raw kept whole


def test_station_filter_keeps_only_maharashtra():
    _, d, _ = crawl.result(item("station"), load("station"))
    assert {r["state_name"] for r in d["rows"]} == {"MAHARASHTRA"}
    assert d["n_rows"] == 414 and d["national_rows"] == 414 + 60


def test_district_has_36_maharashtra_districts():
    _, d, _ = crawl.result(item("district"), load("district"))
    assert d["n_rows"] == 36


def test_block_rows_are_all_maharashtra_state_code():
    _, d, _ = crawl.result(item("block"), load("block"))
    assert {str(r["state_code"]) for r in d["rows"]} == {"106"}
    assert {r["state_name"] for r in d["rows"]} == {"MAHARASHTRA"}


def test_subdivision_keeps_the_four_maharashtra_subdivisions():
    _, d, _ = crawl.result(item("subdivision"), load("subdivision"))
    assert {r["s_code"] for r in d["rows"]} == set(family.MH_SUBDIVISIONS)
    assert {r["subdiv_name"] for r in d["rows"]} == {"KONKAN & GOA", "MADHYA MAHARASHTRA", "MARATHWADA", "VIDARBHA"}


def test_empty_data_list_is_usable_but_empty():
    res = crawl.result(item("station"), (PAGES / "empty_station.json").read_bytes())
    assert res and res[1]["n_rows"] == 0


def test_non_json_answer_is_not_usable():
    assert crawl.result(item("station"), (PAGES / "bad.json").read_bytes()) is None


def test_keys_unique_and_short():
    today = datetime.date(2026, 12, 26)
    js = family.jobs(today, backfill=True)
    keys = [family.job_key(*j) for j in js]
    assert len(keys) == len(set(keys)) and max(map(len, keys)) < 60


def test_daily_seed_is_recent_days_only():
    js = family.jobs(datetime.date(2026, 12, 26), backfill=False)
    assert len(js) == family.RECENT_DAYS * len(family.KINDS)
    assert {j[2] for j in js} == {"2026-12-26"}
    assert max(j[1] for j in js) == "2026-12-25"          # today itself is not complete


def test_backfill_counts():
    today = datetime.date(2026, 12, 26)
    js = [j for j in family.jobs(today, backfill=True) if j[2] == "backfill"]
    days = (today - datetime.timedelta(days=family.RECENT_DAYS + 1) - family.FIRST_DATE).days + 1
    station = sum(1 for j in js if j[0] == "station")
    assert sum(1 for j in js if j[0] == "district") == days
    assert 0 < station <= family.STATION_WINDOW_DAYS + 1
    assert min(j[1] for j in js) == "2025-06-01"


def test_failure_call_matches_the_client_signature():
    """A bad answer calls hub.failure; a keyword clash there once crashed a worker."""
    from scrape_hub_client import LocalHub
    LocalHub().failure("answer", "station|2026-12-24|x", "no usable answer", what="station")
