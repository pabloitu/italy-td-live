"""Download a release of the INGV catalogue for the live experiment, reviewed or as given.

Queries the INGV FDSN event service (text format, one query per year) from --start to now,
keeps earthquakes in the Italy CSEP testing region with depth < --depth-max and M >= --mag-min,
and writes them as CSEP ascii (the kit's catalog format), with the coverage date of the release:
the date up to which the catalogue is taken as reviewed.

The service has no parameter to ask for reviewed events only. Each event has an `Author`:
BULLETIN-INGV (and BULLETIN-OV) for events revised in the INGV bulletin, SURVEY-INGV* for the
automatic/surveillance locations, replaced by the bulletin ones when revised. Some past sequences
keep many SURVEY events (e.g. Emilia, May-June 2012), so the coverage date is the first day after
the last month in which at least --min-reviewed of the events are bulletin events (months with
fewer than 5 events do not decide). Events from that day on are left out of the release. Give
--coverage to set it by hand.

With --as-given, every event is kept as the service gives it today (bulletin and survey
locations) and the coverage is the query time (--end), for daily forecasts from the real-time
catalogue; the tests then wait a few days for the important events to be revised (test_latency).

Writes DST (CSEP ascii) and DST.json (coverage, counts per month and author, queries, md5), and
prints the catch_up.sh line to run.

usage: python scripts/fetch_catalog.py data/releases/iside_<date>.csv [--start 2005-04-16]
       [--coverage YYYY-MM-DD] [--min-reviewed 0.9] [--as-given]
"""
import argparse
import hashlib
import io
import json
import time
import urllib.request
from datetime import datetime, timezone

import pandas as pd
from csep.core import regions
from csep.utils.calc import bin1d_vec

URL = "https://webservices.ingv.it/fdsnws/event/1/query"
p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("dst")
p.add_argument("--start", default="2005-04-16")
p.add_argument("--end", default=f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%S}")
p.add_argument("--mag-min", type=float, default=2.5)
p.add_argument("--depth-max", type=float, default=30.0)
p.add_argument("--min-reviewed", type=float, default=0.9)
p.add_argument("--coverage", help="coverage date (YYYY-MM-DD), instead of the bulletin rule")
p.add_argument("--as-given", action="store_true", help="all events, coverage = query time (--end)")
a = p.parse_args()

r = regions.italy_csep_region()
bb = r.get_bbox()


def get(q):
    for i in range(4):
        try:
            with urllib.request.urlopen(q, timeout=300) as f:
                return f.read().decode()
        except Exception as e:
            print(f"  retry {i + 1}: {e}")
            time.sleep(10 * 2**i)
    raise SystemExit(f"query failed: {q}")


# download
parts, queries, s, t1 = [], [], pd.Timestamp(a.start), pd.Timestamp(a.end)
while s < t1:
    e = min(pd.Timestamp(f"{s.year + 1}-01-01"), t1)
    q = (f"{URL}?starttime={s:%Y-%m-%dT%H:%M:%S}&endtime={e:%Y-%m-%dT%H:%M:%S}&minmag={a.mag_min}"
         f"&minlon={bb[0]}&maxlon={bb[1]}&minlat={bb[2]}&maxlat={bb[3]}&maxdepth={a.depth_max}&format=text")
    txt = get(q)
    queries.append(q)
    if txt.strip():
        d = pd.read_csv(io.StringIO(txt), sep="|", dtype={"#EventID": str})
        d.columns = [c.strip("#").strip() for c in d.columns]
        parts.append(d)
    print(f"  {s:%Y-%m-%d} .. {e:%Y-%m-%d}: {len(parts[-1]) if txt.strip() else 0} events")
    s = e
raw = pd.concat(parts, ignore_index=True).drop_duplicates("EventID")

# filter like the kit catalogue (scripts/rs1 extend_catalog.py / prep_catalog.py)
t = pd.to_datetime(raw["Time"], format="ISO8601")
ix = bin1d_vec(raw["Longitude"].to_numpy(), r.xs)
iy = bin1d_vec(raw["Latitude"].to_numpy(), r.ys)
ok = (ix >= 0) & (iy >= 0)
ok[ok] = r.bbox_mask[iy[ok], ix[ok]] == 0
eq = raw["EventType"].astype(str).str.contains("earthquake").to_numpy()
keep = ok & eq & (raw["Depth/Km"] < a.depth_max).to_numpy() & (raw["Magnitude"] >= a.mag_min).to_numpy()
d, t = raw[keep].copy(), t[keep]
d["month"] = t.dt.strftime("%Y-%m").to_numpy()
d["reviewed"] = d["Author"].astype(str).str.startswith("BULLETIN")

# coverage: end of the last month that is mostly bulletin events
by = d.groupby("month").agg(n=("reviewed", "size"), rev=("reviewed", "mean"))
if a.coverage:
    cov = pd.Timestamp(a.coverage)
elif a.as_given:
    cov = t1
else:
    good = by[(by.n >= 5) & (by.rev >= a.min_reviewed)]
    cov = pd.Timestamp(f"{good.index[-1]}-01") + pd.offsets.MonthBegin(1)
cov = min(cov, t1 if a.as_given else pd.Timestamp(t1.date()))

rel = d[(t < cov).to_numpy()]
tr = pd.to_datetime(rel["Time"], format="ISO8601")
out = pd.DataFrame({"lon": rel["Longitude"], "lat": rel["Latitude"], "mag": rel["Magnitude"],
                    "time_string": tr.dt.strftime("%Y-%m-%dT%H:%M:%S.%f"), "depth": rel["Depth/Km"],
                    "catalog_id": -1, "event_id": rel["EventID"]}).sort_values("time_string")
out.to_csv(a.dst, index=False)
md5 = hashlib.md5(open(a.dst, "rb").read()).hexdigest()

authors = pd.crosstab(d["month"], d["Author"]).loc[lambda x: x.index >= f"{cov.year - 1}-{cov.month:02d}"]
meta = {
    "coverage": f"{cov:%Y-%m-%dT%H:%M:%S}" if a.as_given else f"{cov:%Y-%m-%d}",
    "rule": "--coverage" if a.coverage else "as given, query time" if a.as_given
    else f"after the last month with >= {a.min_reviewed:.0%} BULLETIN events",
    "downloaded": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
    "events": int(len(out)),
    "left_out_after_coverage": int(len(d) - len(rel)),
    "unreviewed_before_coverage": int((~rel["reviewed"]).sum()),
    "mag_types": rel["MagType"].value_counts().to_dict(),
    "reviewed_share_by_month": by.rev.round(3).loc[lambda x: x.index >= f"{cov.year - 1}-{cov.month:02d}"].to_dict(),
    "authors_by_month": {m: {k: int(v) for k, v in row.items() if v} for m, row in authors.iterrows()},
    "queries": queries,
    "md5": md5,
}
json.dump(meta, open(a.dst + ".json", "w"), indent=1)
print(f"{len(out)} events until {meta['coverage']} ({meta['rule']}), {meta['left_out_after_coverage']} later events left out, "
      f"{meta['unreviewed_before_coverage']} unreviewed before it -> {a.dst}")
print(f"next: ./catch_up.sh {a.dst} --until {meta['coverage']}")
