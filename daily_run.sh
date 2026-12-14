#!/usr/bin/env bash
# One daily OEF step of the live trial: fetch the as-given catalogue, forecast up to now, test the
# windows that are 7 days old, export the dashboard incrementally to site_live/. Timed (logs/daily_*.time).
#
# usage: setsid nohup ./daily_run.sh > logs/daily.out 2>&1 < /dev/null &
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
E=${ENVBIN:-/opt/miniforge3/envs/italy_td_live/bin}
export FLOATCSEP=$E/floatcsep PYTHON=$E/python CONFIG=daily.yml DEST=data/live_catalog.csv SITE=site_live
/usr/bin/time -v -o "logs/daily_$(date -u +%Y%m%dT%H%M%S).time" ./catch_up.sh --daily --test-latency 7days "$@"
