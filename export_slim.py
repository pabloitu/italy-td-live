"""Minimum dashboard of a long experiment, small enough for GitHub Pages.

Same viewer and manifest as `floatcsep export` (0.6.2), except:
- forecast maps only for the event days (an observed M >= mag_min in the testing region) and the
  days given with --days;
- each test distribution is stored as --nq quantiles instead of every simulated value (the
  viewer histograms them the same way);
- no figures.

usage: python export_slim.py retro.yml -o site_retro [--days 2016-08-24 ...] [--nq 200] [-j 8]
"""
import argparse
import json
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from floatcsep.experiment import Experiment
from floatcsep.postprocess.web import export as ex
from floatcsep.postprocess.web.manifest import build_manifest

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("config")
p.add_argument("-o", "--out", required=True)
p.add_argument("--days", nargs="*", default=[], help="extra days with a forecast map (YYYY-MM-DD)")
p.add_argument("--nq", type=int, default=200, help="quantiles kept per test distribution")
p.add_argument("-j", "--jobs", type=int, default=8)
a = p.parse_args()


def load():
    exp = Experiment.from_yml(a.config, logging=False)
    exp.stage_models(build=False)
    exp.set_tree()
    return exp


def maps(args):
    wins, mi = args
    exp = load()
    model = exp.models[mi]
    man = {"time_windows": wins, "models": [{"id": f"m{mi}", "forecasts": {}, "totals": {}}]}
    sub = type("E", (), {"region": exp.region, "models": [model]})()
    ex.export_forecasts(sub, man, Path(a.out))
    m = man["models"][0]
    return mi, m["forecasts"], m["totals"], m.get("mags")


if __name__ == "__main__":
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    exp = load()
    man = build_manifest(exp)
    opts = (exp.postprocess or {}).get("dashboard") or {}
    path = lambda k: Path(exp.registry.abs(opts[k])) if opts.get(k) else None
    e = man["experiment"]
    e["citation"] = ex.citation(e, ex.read_record(path("citation"), e.get("doi")))
    e["fair"] = ex.fair_scores(ex.read_record(path("fair"), e.get("doi")))
    man["grid"] = ex.export_grid(exp.region, out)
    man["catalog"] = ex.export_catalog(exp, man, out)

    # event days of the testing catalog + chosen days
    days = set(a.days)
    for w in man["time_windows"]:
        try:
            cat = exp.catalog_repo.get_test_cat(w["key"])
        except FileNotFoundError:
            continue
        if cat.get_number_of_events() > 0:
            days.add(w["key"][:10])
    wins = [w for w in man["time_windows"] if w["key"][:10] in days]
    print(f"forecast maps: {len(wins)} windows x {len(exp.models)} models")
    with ProcessPoolExecutor(a.jobs) as pool:
        jobs = [(wins[i::a.jobs], mi) for mi in range(len(exp.models)) for i in range(a.jobs)]
        for mi, fcs, tots, mags in pool.map(maps, jobs):
            mrec = man["models"][mi]
            mrec["forecasts"].update(fcs)
            mrec["totals"].update(tots)
            if mags:
                mrec.setdefault("mags", mags)

    # results with thinned distributions
    reg = exp.registry
    wid = {w["key"]: w["id"] for w in man["time_windows"]}
    tid = {t["name"]: t for t in man["tests"]}
    mid = {m["name"]: m["id"] for m in man["models"]}
    q = np.linspace(0, 100, a.nq)
    index = []
    for wkey, tests in (reg.results or {}).items():
        for tname, models in tests.items():
            for mname, rel in models.items():
                fn = reg.abs(reg.run_dir, rel)
                if not fn.exists() or tname not in tid or mname not in mid:
                    continue
                rec = json.load(open(fn))
                if rec.get("status") == "not_applicable":
                    continue
                t = tid[tname]
                entry = {"window": wid.get(wkey, wkey), "test": t["id"], "model": mid[mname]}
                entry.update(ex._summary(rec, t.get("type")))
                if "dist_q" in entry:
                    arr = np.asarray(rec["test_distribution"], dtype=float)
                    arr = arr[np.isfinite(arr)]
                    frel = f"results/{entry['window']}_{t['id']}_{entry['model']}.json"
                    ex._dump({"test_distribution": ex._round(np.percentile(arr, q), 4)}, out / frel)
                    entry["dist_file"] = frel
                index.append(ex._finite(entry))
    ex._dump(index, out / "results" / "index.json")
    man["results"] = {"index": "results/index.json", "n": len(index)}
    man["figures"] = None
    ex.export_static(out)
    # viewer patch: summary block (summary_scores.py) above the per-window results
    patch = Path(__file__).parent / "dashboard_patch"
    if patch.is_dir():
        shutil.copytree(patch, out, dirs_exist_ok=True)
    if (out / "summary.json").exists():
        man["summary"] = "summary.json"
    man["branding"] = {"logos": ex.export_logos(reg, opts.get("logos"), out)}
    ex._dump(man, out / "manifest.json")
    print(f"exported {len(index)} results to {out}")
