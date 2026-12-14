# sourced by the bin/ wrappers
set -euo pipefail
K=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
ENV=${ENV:-italy_td_live}
EB=/opt/miniforge3/envs/$ENV/bin
export PATH=$EB:$PATH
stamp() { date -u +%Y%m%dT%H%M%S; }

# a path inside K (relative to K or absolute), no ..
inside() {
  local p=$1
  [[ $p != *..* ]] || { echo "no .. in paths: $p" >&2; exit 2; }
  [[ $p == /* ]] || p=$K/$p
  [[ $p == "$K"/* || $p == "$K" ]] || { echo "outside $K: $p" >&2; exit 2; }
  echo "$p"
}
