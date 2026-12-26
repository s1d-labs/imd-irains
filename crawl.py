"""The family's `crawl` task: one queue item = one (kind, date) call of the IMD iRAINS open API.

Per item: POST JSON, keep the national answer raw (gzip) in the family's bucket through the hub, and store one record with the
Maharashtra rows. Try one call without the hub:
    python crawl.py --local station 2026-12-24
The pool worker sets SCRAPE_POOL_PROJECT, SCRAPE_JOB_INDEX / SCRAPE_TOTAL_JOBS, SCRAPE_MAX_HOURS and API.
"""
import datetime
import gzip
import hashlib
import json
import os
import sys
import time

import requests
from scrape_hub_client import HubClient, LocalHub, stop_flag, timed_post

from family import KINDS, MH_STATE_CODE, MH_SUBDIVISIONS

PROJECT = os.environ.get("SCRAPE_POOL_PROJECT", "")
API = os.environ.get("API", "https://irainshydro.imd.gov.in:3000/api/v1/")
DEADLINE = time.time() + float(os.environ.get("SCRAPE_MAX_HOURS", "1")) * 3600 - 120
UA = "s1d-labs scraper (https://github.com/s1d-labs)"


def fetch(hub, session, kind, date):
    endpoint, body = KINDS[kind]
    r = timed_post(hub, session, API + endpoint, json=body(date), timeout=120, headers={"User-Agent": UA})
    if r is None or r.status_code != 200:
        return None
    return r.content


def is_mh(kind, row):
    if kind == "subdivision":
        return str(row.get("s_code")) in MH_SUBDIVISIONS
    return str(row.get("state_code")) == str(MH_STATE_CODE)


def usable(kind, answer):
    """The answer is usable when it has a data list. A station answer with an empty list means: outside the served window."""
    return isinstance(answer, dict) and isinstance(answer.get("data"), list)


def result(item, body):
    """(record_id, data, upload files), or None when the answer is not usable."""
    try:
        answer = json.loads(body)
    except ValueError:
        return None
    pl = item["payload"]
    kind = pl["kind"]
    if not usable(kind, answer):
        return None
    rows = [r for r in answer["data"] if is_mh(kind, r)]
    path = f"raw/{kind}/{pl['date']}_{pl['snapshot']}.json.gz"
    data = {"kind": kind, "date": pl["date"], "snapshot": pl["snapshot"],
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "national_rows": len(answer["data"]), "n_rows": len(rows), "rows": rows,
            "message": answer.get("message"), "raw_sha256": hashlib.sha256(body).hexdigest(), "raw_path": path}
    return item["key"], data, [(path, gzip.compress(body), "application/gzip")]


def local(argv):
    hub = LocalHub()
    kind, date = argv[0], argv[1]
    s = requests.Session()
    body = fetch(hub, s, kind, date)
    res = result({"key": "local", "payload": {"kind": kind, "date": date, "snapshot": "local"}}, body) if body else None
    if res:
        d = res[1]
        print(json.dumps({k: d[k] for k in ("kind", "date", "national_rows", "n_rows")}))
        print(json.dumps(d["rows"][:2], ensure_ascii=False)[:800])
    print("counters", hub.counts, "ok" if res else "NOT USABLE", file=sys.stderr)


def main():
    hub = HubClient(PROJECT, job_index=int(os.environ.get("SCRAPE_JOB_INDEX", "0")), total_jobs=int(os.environ.get("SCRAPE_TOTAL_JOBS", "1")))
    stop = stop_flag()
    session = requests.Session()
    try:
        while time.time() < DEADLINE and not stop.is_set():
            if hub.settings.get("paused"):
                time.sleep(30)
                continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                break
            item = items[0]
            body = fetch(hub, session, item["payload"]["kind"], item["payload"]["date"])
            res = result(item, body) if body else None
            if res is None:
                hub.failure("answer", item["key"], "no usable answer", what=item["payload"]["kind"])
                hub.complete([item["key"]], "failed", error="no usable answer")
                continue
            rid, data, files = res
            try:
                hub.upload_many(files)
            except RuntimeError as e:      # bucket throttling (HTTP 503): fail this item only, the hub retries it
                hub.failure("upload", item["key"], str(e)[:150])
                hub.complete([item["key"]], "failed", error="upload failed")
                time.sleep(5)
                continue
            hub.record(rid, data)
            hub.complete([item["key"]], "done", fetched=1)
            time.sleep(max(1.5, hub.settings.get("delay_ms", 0) / 1000))
        hub.close("failed", "stopped by signal") if stop.is_set() else hub.close()
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200])
        raise


if __name__ == "__main__":
    if sys.argv[1:2] == ["--local"]:
        local(sys.argv[2:])
    else:
        main()
