#!/bin/bash
# build.sh [machine ...] : v4 numbers -> SolidCraft design + check against v4. Results in build/ (not tracked).
# A design edited in SolidCraft (a change in progress) is kept, not rebuilt; FORCE=1 replaces it.
# All machines when none is named; 4 at a time. CHORD (mm) sets how fine the comparison mesh is.
cd "$(dirname "$0")" || exit 1
PY=../v4/.venv/bin/python3; mkdir -p build
[ $# -eq 0 ] && set -- $("$PY" -c 'import gen; print(*gen.BUILD)')
one() {
  m=$1
  if [ -f "build/$m.sc" ] && [ -z "$FORCE" ] && ! (cd build && sha256sum --status -c "$m.sha" 2>/dev/null); then
    echo "KEPT $m: build/$m.sc was edited in SolidCraft since the last build (FORCE=1 replaces it)"; return 0; fi
  { "$PY" gen.py "$m" && solidcraft-cli run "$m.json" --chord "${CHORD:-0.004}" --save "build/$m.sc" --out "build/$m.stl"; } > "build/$m.log" 2>&1 \
    || { echo "FAILED $m: $(grep -a -m1 -E 'error|Error' "build/$m.log" | cut -c1-300)"; return 1; }
  (cd build && sha256sum "$m.sc" > "$m.sha")
  "$PY" check.py "$m" "build/$m.stl"
}
export -f one; export PY CHORD FORCE
printf '%s\n' "$@" | xargs -P 4 -I{} bash -c 'one {}'
