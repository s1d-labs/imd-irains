# imd-irains

Daily rain from the open JSON API of IMD iRAINS (`irainshydro.imd.gov.in:3000/api/v1/`). The API needs no login and no token.

One project: `imd-irains`. One queue item is one call: kind (`station`, `district`, `block`, `subdivision`) and date.
The task keeps the national answer raw (gzip) and stores one record with the Maharashtra rows.

- Station rain is served for a rolling window of about 60 days only. The daily setup run seeds the last 4 days again, so the window is never lost and later corrections are kept.
- District, block and subdivision values exist from 2025-06-01. Run setup once with `seed_past=1` for this backfill.
- Station, district and block rows: Maharashtra has `state_code` 106. Subdivision rows: codes 104, 105, 106 and 109. Code 104 (Konkan and Goa) also holds Goa.
- `-999.9` and null values stay as the API gives them. Clean them in the table load.

Tests: `pytest tests` (saved answers in `tests/pages`), then `scrape-check --items 3`.
