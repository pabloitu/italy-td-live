#!/usr/bin/env bash
# Catch-up run of the Italy TD experiment on a new reviewed INGV catalogue release.
#
# usage: ./catch_up.sh CATALOG [--until YYYY-MM-DD] [--push] [--rerun-stale] [--no-export] [--force]
#        ./catch_up.sh --daily [--test-latency 7days] [--push] [--no-export]
#
#   CATALOG        new release, CSEP ascii (lon,lat,mag,time_string,depth,catalog_id,event_id)
#   --until DATE   date (or date and time, UTC) up to which the release is complete
#                  (default: day of its last event)
#   --daily        download the catalogue as given now (scripts/fetch_catalog.py --as-given),
#                  forecast up to now and test the windows that ended --test-latency ago
#   --test-latency time a window waits after its end before it is tested (default 0; --daily: 7days)
#   --push         copy the dashboard to the gh-pages worktree ($PAGES, default ./pages), commit, push
#   --rerun-stale  rerun tasks whose inputs changed since they ran
#   --no-export    skip the dashboard export
#   --force        run even if CATALOG is identical to the current one
#   env CONFIG     experiment config (default config.yml), e.g. CONFIG=retro.yml
#   env DEST       catalogue file the config reads (default data/catalog.csv)
set -euo pipefail

FLOATCSEP=${FLOATCSEP:-floatcsep}
PYTHON=${PYTHON:-python}
PAGES=${PAGES:-pages}
SITE=${SITE:-site}
CONFIG=${CONFIG:-config.yml}
DEST=${DEST:-data/catalog.csv}

cat_new=""; until=""; push=0; stale=""; export=1; force=0; daily=0; tlat=""
while [ $# -gt 0 ]; do
  case $1 in
    --until) until=$2; shift ;;
    --daily) daily=1 ;;
    --test-latency) tlat=$2; shift ;;
    --push) push=1 ;;
    --rerun-stale) stale=--rerun-stale ;;
    --no-export) export=0 ;;
    --force) force=1 ;;
    -h|--help) sed -n 2,18p "$0"; exit 0 ;;
    *) cat_new=$1 ;;
  esac
  shift
done
if [ $daily -eq 1 ]; then
  cd "$(dirname "$(readlink -f "$0")")"
  mkdir -p data/releases
  cat_new=data/releases/iside_$(date -u +%Y%m%dT%H%M%S).csv
  "$PYTHON" scripts/fetch_catalog.py "$cat_new" --as-given
  until=$("$PYTHON" -c "import json, sys; print(json.load(open(sys.argv[1]))['coverage'])" "$cat_new.json")
  tlat=${tlat:-7days}
fi
[ -n "$cat_new" ] && [ -f "$cat_new" ] || { echo "catalogue file not found: '$cat_new'" >&2; exit 2; }
cat_new=$(readlink -f "$cat_new")
cd "$(dirname "$(readlink -f "$0")")"

# one catch-up at a time (floatCSEP's own results/.lock only covers `run`, not export/push)
mkdir -p results logs
exec 9>results/.catch_up.lock
flock -n 9 || { echo "another catch-up is running" >&2; exit 3; }

stamp=$(date -u +%Y%m%dT%H%M%S)
log=logs/catch_up_$stamp.log
exec > >(tee -a "$log") 2>&1
echo "== $stamp catch-up with $cat_new"

head -1 "$cat_new" | grep -q '^lon,lat,mag,time_string' || { echo "not CSEP ascii: $cat_new" >&2; exit 2; }
if [ -z "$until" ]; then
  until=$(tail -n +2 "$cat_new" | cut -d, -f4 | sort | tail -1 | cut -c1-10)
fi
echo "release complete until $until"

# a release with the same events but a later --until (quiet period) still moves coverage
if [ -f "$DEST" ] && cmp -s "$cat_new" "$DEST" && [ "$(cat "$DEST.until" 2>/dev/null)" = "$until" ] \
   && [ $force -eq 0 ] && [ -z "$stale" ]; then
  echo "same catalogue and coverage as the last run, nothing to do (use --force)"
  exit 0
fi
mkdir -p data/releases
cp "$cat_new" "data/releases/catalog_$stamp.csv"
cp "$cat_new" "$DEST"

# coverage of the release: floatCSEP >= 0.7.1 takes it as --coverage; older ones take the
# snapshot time as "now", so coverage = snapshot time - latency ~= until
run=.run_$(basename "$CONFIG")
cov=""
[[ $until == *T* ]] && ut=$until || ut=${until}T00:00:00
"$FLOATCSEP" run -h 2>/dev/null | grep -q -- "--coverage" && cov="--coverage $ut"
[ -n "$tlat" ] && cov="$cov --test-latency $tlat"
"$PYTHON" - "$until" "$CONFIG" "$run" "$cov" <<'EOF'
import sys, yaml, datetime as dt
until = dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=dt.timezone.utc)
lat = 0 if sys.argv[4] else int((dt.datetime.now(dt.timezone.utc) - until).total_seconds())
cfg = yaml.safe_load(open(sys.argv[2]))
cfg["latency"] = f"{max(lat, 0)}s"
yaml.safe_dump(cfg, open(sys.argv[3], "w"), sort_keys=False)
print(f"latency {cfg['latency']} {sys.argv[4]}")
EOF

"$FLOATCSEP" run "$run" $stale $cov
"$FLOATCSEP" status "$run"
echo "$until" > "$DEST.until"

if [ $export -eq 1 ]; then
  "$FLOATCSEP" export "$run" -o "$SITE"
fi

if [ $push -eq 1 ]; then
  [ -d "$PAGES/.git" ] || [ -f "$PAGES/.git" ] || { echo "no gh-pages worktree at $PAGES (see README)" >&2; exit 4; }
  rsync -a --delete --exclude .git --exclude .nojekyll "$SITE"/ "$PAGES"/
  touch "$PAGES/.nojekyll"
  git -C "$PAGES" add -A
  if git -C "$PAGES" diff --cached --quiet; then
    echo "dashboard unchanged"
  else
    git -C "$PAGES" commit -q -m "data: catalogue until $until"
    for i in 1 2 3 4; do git -C "$PAGES" push -q origin gh-pages && break; sleep $((2 ** i)); done
  fi
fi
echo "== done $(date -u +%Y%m%dT%H%M%S)"
