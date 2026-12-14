# Italy time-dependent experiment, live

Daily catalogue-based earthquake forecasts for Italy (ML >= 4.0, CSEP Italy testing region,
depth < 30 km, 1-day windows UTC), run with [floatCSEP](https://github.com/cseptesting/floatcsep)
and tested with the catalogue N, S, M, L and MLL tests.

Each day the INGV catalogue is downloaded as given, every window the catalogue newly covers is
forecast by 7 models, and windows that ended 7 days ago are tested. Only forecasts issued in real
time count as prospective; 2010 to the go-live date is pseudo-prospective.

Dashboard: https://pabloitu.github.io/italy-td-live/

## Models

`models_daily.yml`: vetas, fletas, petai, simpletas2_hom, simpletas2_nonhom, etes, inlabru_td, from
the `italy_v1` tags of git.gfz-potsdam.de/csep/it_experiment/models, cloned into `models_live/`
and run in Docker (100k simulated catalogues per day).

## Layout

```
daily.yml          experiment: region, windows 2010-01-01 to end_date, incremental catalogue
models_daily.yml   the 7 models
tests.yml          N, S, M, L, MLL catalogue tests
catch_up.sh        run on a catalogue release (or --daily): fetch -> run -> status -> export
daily_run.sh       one daily step, timed (logs/daily_*.time)
build_images.py    builds the missing model images with the host network
export_slim.py     small dashboard for GitHub Pages
scripts/           catalogue download (INGV FDSN), usage sampler
bin/               wrappers: live-timer, run-detached, check-status, images, publish
docs/              deployment notes and measurements
```

Run state, catalogues, forecasts and dashboards (`results_live/`, `data/`, `models_live/*/forecasts`,
`site_live/`) are not in git.

## Setup

Linux with Docker usable without sudo, conda/mamba, ssh access to git.gfz-potsdam.de.

```bash
mamba env create -f environment.yml -n italy_td_live
bin/images models_daily.yml
```

The live run needs floatCSEP 0.7.x with the release-coverage and test-latency fixes (branch
`live/0.7.x`, to be released as 0.7.1); install it into the env with `pip install -e`.

## Daily operation

```bash
bin/live-timer install 01:30     # systemd user timer, daily at 01:30 UTC, Persistent=true
bin/live-timer status            # next run, last runs, alerts (logs/alerts.log)
bin/live-timer run-now           # one step now
bin/live-timer remove
```

The timer runs `daily_run.sh` and exports `site_live/` locally; it does not publish. A missed day
needs nothing: the next run forecasts every window the catalogue newly covers.

## Publishing

```bash
git worktree add --orphan -b gh-pages pages      # once
python export_slim.py .run_daily.yml -o site_slim --days 2026-12-15
bin/publish site_slim "data: 2026-12-15"
```
