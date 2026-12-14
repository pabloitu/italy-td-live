#!/usr/bin/env bash
# Samples machine load every N seconds into a tsv: time, load1, used RAM GB, floatcsep+docker RSS GB,
# running containers, disk used on /data GB.
#
# usage: scripts/usage.sh OUT.tsv [SECONDS]
out=$1; dt=${2:-60}
echo -e "time\tload1\tram_gb\trss_gb\tcontainers\tdisk_gb" > "$out"
while true; do
  t=$(date -u +%FT%T)
  l=$(cut -d" " -f1 /proc/loadavg)
  r=$(free -g | awk '/Mem:/{print $3}')
  s=$(ps -u "$USER" -o rss=,comm= | awk '{s+=$1} END{printf "%.1f", s/1048576}')
  c=$(docker ps -q 2>/dev/null | wc -l)
  d=$(df -BG --output=used /data | tail -1 | tr -dc 0-9)
  echo -e "$t\t$l\t$r\t$s\t$c\t$d" >> "$out"
  sleep "$dt"
done
