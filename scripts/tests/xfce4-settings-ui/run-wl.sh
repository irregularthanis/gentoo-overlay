#!/usr/bin/env bash
# Wayland cases of README.md (W0-W12) against a build in /opt (patched by
# default), in labwc's headless backend. Stock has no "Mirror of": it gets W0,
# the dialog with the three outputs, as the baseline, and the cases that don't
# need "Mirror of" (W11, W12).
# Writes results/wl-<version>/<case>.txt and prints PASS/FAIL/INFO per check.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
V=${1:-patched}; RES=$PWD/results/wl-$V; mkdir -p "$RES"
ex() { docker exec xfce4-settings-ui-wl sh -c ". /tmp/env; cd /t; $*"; }
ui() { ex python3 ui.py "$@"; }
# pos <output>: its position as x,y. An output wlr-randr doesn't list, or
# lists without a position (disabled), gives missing:<output>, so it never
# equals another output's position, not even another missing one.
pos() { ex wlr-randr | awk -v o="$1" '$1 == o {f=1; next} f && /^[^ ]/ {exit} f && /Position/ {print $2; found=1; exit} END {if (!found) print "missing:" o}'; }
layout() { ex wlr-randr | grep -E '^[A-Z]|Position' | paste - - | awk '{print $1, $NF}' | tr '\n' ' '; }
log() { echo "$*" | tee -a "$OUT.txt"; }
check() { local d=$1; shift; if "$@" >/dev/null 2>&1; then log "  PASS $d"; else log "  FAIL $d"; fi; }
info() { log "  INFO $*"; }
eq() { [[ "$1" == "$2" ]]; }
# ne <a> <b>: they differ (a case checks that its change took effect before it
# checks that the change was undone, so an ignored change never passes)
ne() { [[ "$1" != "$2" ]]; }
apply() { ui click Apply; sleep 1.5; ui click "'Keep this configuration'"; sleep 1; }
no_mirror_of() { ! ui tree | grep -q "label: 'Mirror of:'"; }
# geom <output>: its current mode and position, as WxH+x+y; missing:<output>
# as for pos when either is missing (wlr-randr failed, or the output is off)
geom() { ex wlr-randr | awk -v o="$1" '$1 == o {f=1; next} f && /^[^ ]/ {exit} f && /current/ {m=$1} f && /Position/ {p=$2} END {if (m == "" || p == "") {print "missing:" o; exit} sub(",", "+", p); print m "+" p}'; }
has_checkbox() { ui state "'Mirror displays'" >/dev/null 2>&1; }
no_checkbox() { ! has_checkbox; }
mirror_of() { ui output "'$1'"; sleep .5; ui tree | awk "/label: 'Mirror of:'/{getline; print; exit}" | sed "s/.*combo box: '\(.*\)'/\1/"; }
mirror_of_apply() { ui output "'$1'"; sleep .5; ui combo "'Mirror of'" "'$2'"; sleep .5; apply; }
start() { LAYOUT=${LAYOUT:-} ./restart-wl.sh "$V"; info "start: $(layout)"; }
# Close the dialog and open it again (dialog) or the quick-setup popup in its place (popup)
reopen() { docker exec -d xfce4-settings-ui-wl sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings $* >/tmp/dialog.log 2>&1"; sleep 4; }
# press <text>: press the popup's radio button above <text>, then wait up to 15 s
# for the layout to change (the popup saves, xfsettingsd applies) and 1 s more
press() { local before; before=$(layout); ui radio "$1"
	for _ in $(seq 30); do sleep .5; [[ "$(layout)" != "$before" ]] && break; done; sleep 1; }
# apart <output> <output>: both listed with a mode and position, and not the same
apart() { local a b; a=$(geom "$1"); b=$(geom "$2"); [[ $a != missing:* && $b != missing:* && $a != "$b" ]]; }
same_origin_and_size() { eq "$(geom HEADLESS-1) $(geom HEADLESS-3)" "$(geom HEADLESS-2) $(geom HEADLESS-2)"; }

# W11: mirror all from the quick-setup popup, then extend (X21, X23). Both builds.
W11() { OUT=$RES/W11; : > "$OUT.txt"; log "== wl-$V W11"; LAYOUT=three start
	reopen -m; info "popup: Mirror $(ui radio Mirror state), Extend $(ui radio Extend state)"
	press Mirror; info "after Mirror: $(layout)"
	check "all three at one origin with one size" same_origin_and_size
	press Extend; info "after Extend: $(layout)"
	check "A and B apart" apart HEADLESS-1 HEADLESS-2
	docker rm -f xfce4-settings-ui-wl >/dev/null; }

if [[ $V == stock ]]; then
	OUT=$RES/W0; : > "$OUT.txt"; log "== wl-$V W0"; ./restart-wl.sh "$V"; info "start: $(layout)"
	for o in 1 2 3; do check "output $o in the dialog" ui output "'Headless output $o'"; done
	check "no Mirror of" no_mirror_of
	docker rm -f xfce4-settings-ui-wl >/dev/null
	# W12: "Mirror displays", then extend (X1), if stock has the checkbox on Wayland
	OUT=$RES/W12; : > "$OUT.txt"; log "== wl-$V W12"; LAYOUT=three start
	if has_checkbox; then
		ui click "'Mirror displays'"; sleep .5; apply; info "mirrored: $(layout)"
		check "all three at one origin with one size" same_origin_and_size
		ui click "'Mirror displays'"; sleep .5; apply; info "extended: $(layout)"
		check "A and B apart" apart HEADLESS-1 HEADLESS-2
	else info "no Mirror displays checkbox"; fi
	docker rm -f xfce4-settings-ui-wl >/dev/null
	W11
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

# Outputs: B = HEADLESS-1 (dialog "1 - Headless output 1"), A = HEADLESS-2, C = HEADLESS-3
A="2 - Headless output 2"; B="1 - Headless output 1"

OUT=$RES/W4; : > "$OUT.txt"; log "== wl-$V W4"; LAYOUT=origin start
mirror_of_apply "Headless output 1" "$A"; info "after: $(layout)"
check "A and B at 0,0 with A's mode" eq "$(geom HEADLESS-1) $(geom HEADLESS-2)" "1920x1080+0+0 1920x1080+0+0"
check "C unchanged" eq "$(geom HEADLESS-3)" "1680x1200+3840+0"

OUT=$RES/W5; : > "$OUT.txt"; log "== wl-$V W5"; LAYOUT=three start
mirror_of_apply "Headless output 1" "$A"; mirror_of_apply "Headless output 3" "$A"; info "after: $(layout)"
check "all three at A's position" eq "$(geom HEADLESS-1) $(geom HEADLESS-3)" "$(geom HEADLESS-2) $(geom HEADLESS-2)"
# Mirror of shows the first output, in the dialog's order, that the selected
# one mirrors: with all three at one origin, C mirrors B (output 1) too, and B
# comes first here (on X11, X14's A is DUMMY0 and comes first)
c=$(mirror_of "Headless output 3"); info "output 3's Mirror of: $c"
check "C's Mirror of shows the first output it mirrors (B)" eq "$c" "$B"

OUT=$RES/W6; : > "$OUT.txt"; log "== wl-$V W6"; LAYOUT=three start
mirror_of_apply "Headless output 1" "$A"; mirror_of_apply "Headless output 3" "$B"; info "after: $(layout)"
check "C mirroring B joins A and B" eq "$(geom HEADLESS-3)" "$(geom HEADLESS-2)"
check "B still mirrors A" eq "$(geom HEADLESS-1)" "$(geom HEADLESS-2)"

OUT=$RES/W7; : > "$OUT.txt"; log "== wl-$V W7"; LAYOUT=three start
mirror_of_apply "Headless output 1" "$A"; mirror_of_apply "Headless output 3" "$A"
mirror_of_apply "Headless output 1" None; info "after: $(layout)"
check "A and C still mirrored" eq "$(geom HEADLESS-3)" "$(geom HEADLESS-2)"
check "B right of them" eq "$(geom HEADLESS-1)" "1920x1080+1920+0"

# Restore needs a kept configuration: a session's first Apply has none
OUT=$RES/W8; : > "$OUT.txt"; log "== wl-$V W8"; start
pair; s=$(layout); info "kept: $s"
ui output "'Headless output 1'"; sleep .5; ui combo "'Mirror of'" None; sleep .5
ui click Apply; sleep 1.5; c=$(layout); info "changed: $c"
check "Apply changed the layout" ne "$c" "$s"
ui click "'Restore the previous configuration'"; sleep 3; info "restored: $(layout)"
check "kept mirror back after Restore" eq "$(layout)" "$s"

OUT=$RES/W9; : > "$OUT.txt"; log "== wl-$V W9"; start; pair; info "after: $(layout)"
check "A's Mirror of shows B" eq "$(mirror_of "Headless output 2")" "$B"
check "no Mirror displays checkbox" no_checkbox

OUT=$RES/W10; : > "$OUT.txt"; log "== wl-$V W10"; start; pair; s=$(layout)
ex wlr-randr --output HEADLESS-1 --pos 3600,0; sleep 1; c=$(layout); info "moved B by wlr-randr: $c"
check "wlr-randr moved B" ne "$c" "$s"
ex "pkill -x xfsettingsd; sleep 1; (XFSETTINGSD_DEBUG=displays xfsettingsd --no-daemon >/tmp/xfsettingsd2.log 2>&1 &)"; sleep 4
info "after restarting xfsettingsd: $(layout)"
check "xfsettingsd restores the mirror" eq "$(layout)" "$s"
reopen
check "reopened dialog: B's Mirror of shows A" eq "$(mirror_of "Headless output 1")" "$A"
docker rm -f xfce4-settings-ui-wl >/dev/null

W11
