# Italy TD live deployment: design notes (draft)

Based on the rs80 trial of 2026-12-13/14: gap run 2022..today, one live `--daily` step, and a
10-day replay (2026-12-04..13) in `scratch/replay10/`. Nothing is published or scheduled yet.

## Measured cost

| step | wall | notes |
|---|---|---|
| gap run 2022..2026, 5 years | 7h52m | 1h13-1h22 per year, 2026 2h45m (272k tasks, 20 workers) |
| live daily step with nothing new | 1m47s | engine 23 s, export 26 s, rest is setup and status over 272k tasks |
| replay daily step (7 forecasts, 35 tests) | 2m28s-2m34s | 10 days, all exit 0; 7 model containers in parallel (2-5 min each), tests ~4 s each |
| local export of the replay (36 windows) | 3m00s | site 5 MB; the live incremental export (6209 windows) took 26 s |

Gap run peaks: load 30, RAM 24 GB, RSS 32 GB, 20 containers. Daily step: load 11, at most 7 containers, ~8 GB RSS above idle, catch_up itself 0.5 GB.
Disk: ~22 MB per day in the replay. rs80 `/` is at 91% (391 of 457 GB), with results_live 51 GB and
models_live 20 GB of forecasts.

## Host

- The daily step needs few resources (about 2.5 minutes, 7 model containers, ~8 GB RAM,
  load ~11). A catch-up after an outage, or a `--rerun-stale`, needs ~20 cores and ~32 GB.
- Decided (2026-12-14): rs80 or rs1 for now. The experiment must stay portable (the floating
  idea): one folder (or one database, below) plus the model images, movable to another host.
- rs80: NVMe `/` is at 92% (37 GB free), the HDD `/home` has 2.3 TB free. Put the run dir and
  forecasts of the final run on the HDD; keep conda envs and Docker on the NVMe. The daily step is
  small, so HDD speed only matters for catch-ups and exports (to be measured).
- Disk: results and forecasts grow ~22 MB a day, ~33 GB to the planned end (2031), plus the
  retrospective part (results_live today: 51 GB + 20 GB of forecasts).

## Schedule

- Once a day after midnight UTC, e.g. 01:30 UTC, so the previous day's window is complete in the
  as-given catalogue. A window is forecast once coverage reaches its start and tested 7 days after
  its end (`--test-latency 7days`).
- Use a systemd user timer (`Persistent=true` runs a missed day at boot) instead of cron: logs go
  to the journal and `OnFailure=` can trigger the alert unit. `loginctl enable-linger` so it runs
  without a login session (rs80: Linger=no today).
- Kit wrapper `bin/live-timer install [HH:MM] | status | run-now | remove | linger`: writes the
  units to `~/.config/systemd/user/italy-td-daily.{service,timer}` and `italy-td-daily-alert.service`
  (failures append the journal tail to `logs/alerts.log`); run output in `logs/daily_timer.out`.
- Note: `daily.yml` ends on 2027-01-01, so the dry run stops forecasting after 2026-12-31 unless
  `end_date` moves and the yearly fit reset of vetas/fletas/petai is done.
- Missed days need no special handling: the next run forecasts every window the catalogue newly
  covers (the replay warm-up did 8 days in 12 min).
- The reviewed (bulletin) catalogue is ~27 months behind; whether the live experiment also gets a
  periodic reviewed-release catch-up, and into which run dir, is still open.

## Chaining steps by a server script

One entry point, `daily_run.sh` (already in the kit), run by the timer:

1. `fetch_catalog.py --as-given`: download, write the release and its coverage. Retry 3 times with
   backoff on FDSN errors; if it still fails, alert and stop (yesterday's state stays valid).
2. `floatcsep run --coverage <until> --test-latency 7days`: forecasts and tests via the ledger.
   Nonzero exit or any `Fail` in the ledger stops the chain before export.
3. `floatcsep status`: count pending and stale tasks; alert if pending forecasts are older than 2
   days or the stale count grows.
4. `floatcsep export` (incremental) into `site_live/`.
5. Publish (below), only if 1-4 succeeded, so the public dashboard is always the last good state.
6. Write a one-line summary (date, coverage, new forecasts/tests, wall time, disk) to
   `logs/daily_summary.tsv` and ping the heartbeat.

`catch_up.sh` already takes a lock (a second run exits), is idempotent (same catalogue and coverage
does nothing) and resumes a killed run with `--force`.

## Publishing

- Decided: both. The slim export (summary, selected days, last N days of maps) to gh-pages with
  `--push` (GitHub Pages: 1 GB site, 100 MB per file), and the full `site_live/` to a GFZ web
  server or object storage. Same step 5, two targets; a failure of one does not block the other.
- Publish atomically: export into a new folder, then rsync or switch a symlink, so readers never see
  half an export.
- Keep the forecasts themselves out of the site; offer them via a separate data archive if needed.

## Repository

- This repo, `pabloitu/italy-td-live`: configs (`daily.yml`, `models_daily.yml`, `tests.yml`),
  `catch_up.sh`, `daily_run.sh`, scripts, `bin/` wrappers (systemd units via `bin/live-timer`),
  `environment.yml`. No data, results or forecasts in git. `pabloitu/italy_td` stays the
  research and StatSei repository.
- Pins: floatCSEP 0.7.x with the live fixes (release 0.7.1 instead of branch `live/0.7.x`),
  pyCSEP 0.8.2, model tags `italy_v1`. A model change gets a new model name.
- Tag the repo at the start of the live period; record the commit in each daily summary.

## Alerts and monitoring

- `OnFailure=` unit that sends an email (or Mattermost/Slack webhook) with the last 50 log lines.
- Heartbeat: the last step pings an external check (e.g. a healthchecks-style URL); no ping in 26 h
  raises an alert, which also covers a dead host or timer.
- Checks in step 3 and 6: disk above 85%, pending forecasts older than 2 days, failed tasks in the
  ledger, catalogue coverage not moving for 3 days, stale count growing.

## Backups

- Nightly rsync of `results_live/ledger.db`, `results_live/catalogs/`, `data/releases/` and model
  forecasts to a second host (rs1). The ledger and catalogue snapshots are what makes a rerun
  reproducible.

## Plan (decided 2026-12-14)

Two tracks in parallel, then the final run:

1. Live dry run, now: the current `results_live` on rs80, daily, to test the live machinery
   (fetch, run, test latency, export, both publish targets, alerts). The 34,320 stale forecasts
   are accepted here: this run is not the experiment of record.
2. Model review, in parallel: quality of forecasts (retrospective scores, count PIT, IG vs vetas),
   speed (per-window wall time from the ledger), reproducibility (same window run twice gives the
   same forecast; inlabru_td has no seed today). Models that change get new names or a new tag.
3. Final run, after the review: a fresh experiment with the reviewed models and fit windows,
   everything rerun from 2010. Decided: the prospective experiment counts from the go-live date;
   only forecasts issued in real time are prospective, 2010 to go-live is pseudo-prospective.

Models: the 7 of `italy_td/models.yml` (vetas, fletas, petai, simpletas2_hom, simpletas2_nonhom,
etes, inlabru_td). Not included: the reference models `mock` and `mock_nb` (pymock), and the 4
placeholders in `italy_td/models_todo.yml` (simpleetas_hom, simpleetas_inh, two_alphas,
simpletas_matlab) that have no code yet.

## Fit windows

Wanted: a long fit window, so the models capture the background rate and parameters well.
- Today: vetas/fletas/petai fit from absolute dates set per year by `gap_run.sh` (4 years, 2
  auxiliary); simpletas2 fits 2 years before each day; inlabru_td 1 year; etes has fixed
  parameters. These are not comparable and mostly short.
- Options: (a) fixed start for everyone (e.g. 2005-04-16, start of ISIDe), growing window; (b) a
  long rolling window (e.g. 10 or 15 years); (c) parameters fit once on a long window and kept,
  with only the background updated. Cost: fit time grows with the window and fit frequency; measure
  per model in the review before choosing.
- Each model needs a relative or fixed-start fit option through `func_kwargs`, so that the yearly
  reset in `gap_run.sh` disappears from the live chain.

## One database

A single file with every artifact and result of the experiment, so the experiment can be moved,
archived and reproduced from it (plus the model images).
- Container: SQLite (one file, no server, already used for `ledger.db`, readable everywhere).
- Content, one table each: experiment config and its history (yml text, floatCSEP/pyCSEP versions,
  model image digests and repo hashes); catalogue releases and snapshots (blob, coverage);
  per-window input and test catalogues; forecasts (model, window, blob); evaluation results (JSON);
  the task ledger as today; daily run summaries.
- Forecasts dominate: 20.7 GB of CSV in models_live for all 6191 windows x 7 models (2010-2026).
  Only simulated events are stored (100k catalogues, most empty; ~3-8k rows on a quiet day, up to
  81k on 2026-10-24), so `n_sims` must be kept as metadata.
- Measured 2026-12-14 (`scratch/pq_bench/`, 13 files per model from 2026, incl. the busiest day):
  Parquet zstd, lossless (float64, time as timestamp) 2.4x smaller (level 3) / 2.5x (level 9);
  compact (lon/lat/depth float32, magnitude in tenths int16, time in s, catalog_id int32) 4.1x.
  Compact is lossless in magnitude for all models but inlabru_td, whose magnitudes are
  continuous (keep float32 there). Read time is ~1-2 ms per file for CSV and Parquet alike.
  All forecasts in one file: ~8.5 GB lossless, ~5 GB compact.
- floatCSEP writes files as today and a `pack` step adds new artifacts to the database after each
  run (and `unpack` restores the folders on another host). Later floatCSEP can read and write the
  database directly.
- Alternatives if one file grows too large: DuckDB (same single-file idea, faster scans), or
  SQLite for metadata and results with forecasts in a sibling Zarr/HDF5 file.

## Open

- Fit window per model (above), after the review.
- inlabru_td seed (int32 limit): fix in floatCSEP (seeds in [0, 2**31)) for the final run.
- Who receives the alerts.
- One more item Pablo will add.
