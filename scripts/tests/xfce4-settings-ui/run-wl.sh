#!/usr/bin/env bash
# Wayland cases of README.md (W1-W3) against a build in /opt (patched by
# default), in labwc's headless backend. Stock has no "Mirror of": it gets W0,
# the dialog with the three outputs, as the baseline.
# Writes results/wl-<version>/<case>.txt and prints PASS/FAIL/INFO per check.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
V=${1:-patched}; RES=$PWD/results/wl-$V; mkdir -p "$RES"
ex() { docker exec xfce4-settings-ui-wl sh -c ". /tmp/env; cd /t; $*"; }
ui() { ex python3 ui.py "$@"; }
pos() { ex wlr-randr | awk -v o="$1" '$1 == o {f=1} f && /Position/ {print $2; exit}'; }
layout() { ex wlr-randr | grep -E '^[A-Z]|Position' | paste - - | awk '{print $1, $NF}' | tr '\n' ' '; }
log() { echo "$*" | tee -a "$OUT.txt"; }
check() { local d=$1; shift; if "$@" >/dev/null 2>&1; then log "  PASS $d"; else log "  FAIL $d"; fi; }
info() { log "  INFO $*"; }
eq() { [[ "$1" == "$2" ]]; }
apply() { ui click Apply; sleep 1.5; ui click "'Keep this configuration'"; sleep 1; }
no_mirror_of() { ! ui tree | grep -q "label: 'Mirror of:'"; }

if [[ $V == stock ]]; then
	OUT=$RES/W0; : > "$OUT.txt"; log "== wl-$V W0"; ./restart-wl.sh "$V"; info "start: $(layout)"
	for o in 1 2 3; do check "output $o in the dialog" ui output "'Headless output $o'"; done
	check "no Mirror of" no_mirror_of
	docker rm -f xfce4-settings-ui-wl >/dev/null
	exit 0
fi
pair() { ui output "'Headless output 1'"; sleep .5; ui combo "'Mirror of'" "'2 - Headless output 2'"; sleep .5; apply; }

OUT=$RES/W1; : > "$OUT.txt"; log "== wl-$V W1"; ./restart-wl.sh "$V"; info "start: $(layout)"
items=$(ui combo-items "'Mirror of'"); info "output 1's Mirror of items: $(echo "$items" | cut -d"'" -f2 | tr '\n' ',')"
check "output 2 (same mode) offered" grep -q "Headless output 2" <<< "$items"
check "output 3 (1680x1200 only) not offered" bash -c "! grep -q 'Headless output 3' <<< \"$items\""

OUT=$RES/W2; : > "$OUT.txt"; log "== wl-$V W2"; ./restart-wl.sh "$V"; pair; info "after: $(layout)"
check "output 1 at output 2's position" eq "$(pos HEADLESS-1)" "$(pos HEADLESS-2)"
check "pair stays at 1680,0" eq "$(pos HEADLESS-2)" "1680,0"
check "output 3 unchanged" eq "$(pos HEADLESS-3)" "0,0"
check "output 1's Mirror of shows output 2" eq "$(ui tree | awk "/label: 'Mirror of:'/{getline; print; exit}" | sed "s/.*combo box: '\(.*\)'/\1/")" "2 - Headless output 2"

OUT=$RES/W3; : > "$OUT.txt"; log "== wl-$V W3"; ui combo "'Mirror of'" None; sleep .5; apply; info "after: $(layout)"
check "output 1 right of the rest (3600,0)" eq "$(pos HEADLESS-1)" "3600,0"
check "outputs 2 and 3 unchanged" eq "$(pos HEADLESS-2) $(pos HEADLESS-3)" "1680,0 0,0"
docker rm -f xfce4-settings-ui-wl >/dev/null
