#!/usr/bin/env bash
# Runs the X11 cases of README.md against stock and patched, the builds in
# /opt (or the versions given: ./run-x11.sh patched X2 X7). Each case starts
# a fresh session. Writes results/<version>/<case>.txt and .png, and prints
# PASS/FAIL/INFO per check. ci.sh builds the versions and runs this.
set -uo pipefail
cd "$(dirname "$0")" || exit 1
RES=$PWD/results
VERSIONS=${1:-stock patched}; shift || true
CASES=${*:-X1 X2 X3 X4 X5 X6 X7 X8 X9 X10 X12 X13 X14 X15 X16 X17 X18 X19 X20 X21 X23}

ex() { docker exec xfce4-settings-ui-x11 sh -c ". /tmp/env; cd /t; $*"; }
ui() { ex python3 ui.py "$@"; }
# geom <output>: its geometry as WxH+x+y. An output layout.py doesn't list
# (xrandr failed, the session is gone, or the output has no CRTC) gives
# missing:<output>, so it never equals another output's geometry, not even
# another missing one; cut -d+ leaves it whole.
geom() { ex python3 layout.py | awk -v o="$1" '$1 == o {print $2; f=1} END {if (!f) print "missing:" o}'; }
# overlaps: layout.py's overlap lines; when it fails or lists no output, a
# line saying so, so that "no overlap" doesn't pass in a dead session
overlaps() { local l; l=$(ex python3 layout.py) || { echo "layout.py failed"; return; }
	[[ -n $l ]] || { echo "no outputs"; return; }; grep '^overlap' <<< "$l" || true; }
# active <output>: layout.py lists it with a geometry
active() { [[ $(geom "$1") != missing:* ]]; }
# apart <output> <output>: both active, and not the same geometry
apart() { local a b; a=$(geom "$1"); b=$(geom "$2"); [[ $a != missing:* && $b != missing:* && $a != "$b" ]]; }
apply() { ui click Apply; sleep 1.5; ui click "'Keep this configuration'"; sleep 1; }
shot() { ex "import -window root /tmp/s.png" && docker cp -q xfce4-settings-ui-x11:/tmp/s.png "$OUT.png" 2>/dev/null || docker cp xfce4-settings-ui-x11:/tmp/s.png "$OUT.png" >/dev/null; }
log() { echo "$*" | tee -a "$OUT.txt"; }
check() { # check <description> <command...>
	local d=$1; shift
	if "$@" >/dev/null 2>&1; then log "  PASS $d"; else log "  FAIL $d"; fi
}
info() { log "  INFO $*"; }
eq() { [[ "$1" == "$2" ]]; }
# ne <a> <b>: they differ (a case checks that its change took effect before it
# checks that the change was undone, so an ignored change never passes)
ne() { [[ "$1" != "$2" ]]; }
# Stock has no "Mirror of"
has_mirror_of() { [[ $V != stock ]]; }
# The rework (v2, v3: mirror-all through the per-output mirror): no "Mirror displays" checkbox, mirrored outputs drag
# together, xfsettingsd mirrors new outputs onto a mirror or the primary output
is_rework() { [[ $V == patched ]]; }
has_checkbox() { ! is_rework; }
start() { LAYOUT=${LAYOUT:-} ./restart.sh "$V"; }
# B mirrors A: through "Mirror of" when patched, through xrandr on stock
make_pair() {
	if has_mirror_of; then
		ui output DUMMY1; sleep .5; ui combo "'Mirror of'" "'1 - DUMMY0'"; sleep .5; apply
	else
		local a; a=$(geom DUMMY0)
		ex "xrandr --output DUMMY1 --pos $(echo "${a#*+}" | tr + x)"; sleep 2
		docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings >/tmp/dialog.log 2>&1"; sleep 3
	fi
}
value() { ui tree | grep -A1 "label: '$1:'" | sed -n "s/.*combo box: '\(.*\)'/\1/p" | head -1; }
mirror_of() { ui output "$1"; sleep .5; ui tree | awk "/label: 'Mirror of:'/{getline; print; exit}" | sed "s/.*combo box: '\(.*\)'/\1/"; }
start_layout() { ex python3 layout.py | grep -v overlap | tr '\n' ' '; }

X1() { has_checkbox || { info "no Mirror displays checkbox: see X14"; return; }; start; local s; s=$(start_layout)
	ui click "'Mirror displays'"; sleep .5; apply
	info "mirrored: $(start_layout)"
	check "all three at one origin" eq "$(geom DUMMY0 | cut -d+ -f2-)$(geom DUMMY1 | cut -d+ -f2-)" "$(geom DUMMY2 | cut -d+ -f2-)$(geom DUMMY2 | cut -d+ -f2-)"
	check "all three with one size" eq "$(geom DUMMY0 | cut -d+ -f1) $(geom DUMMY1 | cut -d+ -f1)" "$(geom DUMMY2 | cut -d+ -f1) $(geom DUMMY2 | cut -d+ -f1)"
	ui click "'Mirror displays'"; sleep .5; apply
	info "extended: $(start_layout)"; shot
	check "no overlap after unmirroring" eq "$(overlaps)" ""; }
X2() { has_mirror_of || { info "needs Mirror of"; return; }; start; make_pair; shot
	check "B has A's geometry" eq "$(geom DUMMY1)" "$(geom DUMMY0)"
	check "pair stays at 1680,0" eq "$(geom DUMMY0)" "1920x1080+1680+0"
	check "C unchanged" eq "$(geom DUMMY2)" "1680x1200+0+0"
	check "no overlap" eq "$(overlaps)" ""
	if has_checkbox; then
		check "Mirror displays unchecked" eq "$(ui state "'Mirror displays'")" unchecked
	else
		check "no Mirror displays checkbox" bash -c "! docker exec xfce4-settings-ui-x11 sh -c '. /tmp/env; cd /t; python3 ui.py tree' | grep -q \"check box: 'Mirror displays'\""
	fi
	check "B's Mirror of shows A" eq "$(mirror_of DUMMY1)" "1 - DUMMY0"
	check "A's Mirror of shows B" eq "$(mirror_of DUMMY0)" "2 - DUMMY1"; }
X3() { has_mirror_of || { info "needs Mirror of"; return; }; LAYOUT=origin start; make_pair; shot
	check "B at 0,0 with A's mode" eq "$(geom DUMMY1)" "1920x1080+0+0"
	check "A at 0,0" eq "$(geom DUMMY0)" "1920x1080+0+0"
	info "C: $(geom DUMMY2)"
	check "no overlap" eq "$(overlaps)" ""; }
X4() { has_mirror_of || { info "needs Mirror of"; return; }; start; make_pair
	ui output DUMMY1; sleep .5; ui combo "'Mirror of'" None; sleep .5; apply; shot
	info "after: $(start_layout)"
	check "B right of the rest" eq "$(geom DUMMY1)" "1920x1080+3600+0"
	check "no overlap" eq "$(overlaps)" ""; }
X5() { has_mirror_of || { info "needs Mirror of"; return; }; start; ui output DUMMY1; sleep .5
	local items; items=$(ui combo-items "'Mirror of'"); info "B's Mirror of items: $(echo "$items" | cut -d"'" -f2 | tr '\n' ',')"
	check "C not offered" bash -c "! grep -q DUMMY2 <<< \"$items\""
	check "A offered" grep -q DUMMY0 <<< "$items"; }
X6() { start; make_pair; info "before: $(start_layout)"
	ui drag 840 600 3600 0; sleep .5; apply; shot; info "after: $(start_layout)"
	check "B still mirrors A" eq "$(geom DUMMY1)" "$(geom DUMMY0)"
	check "C right of the pair" bash -c "(( $(geom DUMMY2 | cut -d+ -f2) >= $(geom DUMMY0 | cut -d+ -f2) + 1920 ))"
	check "no overlap" eq "$(overlaps)" ""; }
X7() { start; make_pair; info "before: $(start_layout)"
	ui drag 2640 540 0 600; sleep .5; apply; shot; info "after: $(start_layout)"
	# Both of the pair are under the pointer; the drag takes the one drawn on top
	if eq "$(geom DUMMY1)" "$(geom DUMMY0)"; then info "the pair moved together: still mirrored"
	elif eq "$(geom DUMMY0)" "1920x1080+1680+0"; then info "B (drawn on top) moved alone: mirror ended"
	else info "A (drawn on top) moved alone: mirror ended"; fi
	check "no overlap" eq "$(overlaps)" ""
	if is_rework; then
		check "the pair moved together, 600 down" eq "$(geom DUMMY0) $(geom DUMMY1)" "1920x1080+1680+600 1920x1080+1680+600"
	fi; }
X8() { start; make_pair; info "before: $(start_layout)"
	ui drag 840 600 1800 0; sleep .5; apply; shot; info "after: $(start_layout)"
	check "B still mirrors A" eq "$(geom DUMMY1)" "$(geom DUMMY0)"
	check "no overlap" eq "$(overlaps)" ""; }
X9() { # Restore needs a kept configuration: a session's first Apply has none (base too)
	start
	if has_mirror_of; then
		make_pair; local s; s=$(start_layout)
		ui output DUMMY1; sleep .5; ui combo "'Mirror of'" None; sleep .5
	else
		ui click "'Mirror displays'"; sleep .5; apply; local s; s=$(start_layout)
		ui click "'Mirror displays'"; sleep .5
	fi
	ui click Apply; sleep 1.5; local c; c=$(start_layout); info "changed: $c"
	check "Apply changed the layout" ne "$c" "$s"
	ui click "'Restore the previous configuration'"; sleep 3; shot
	info "restored: $(start_layout)"
	check "kept mirror back after Restore" eq "$(start_layout)" "$s"; }
X10() { has_mirror_of || { info "needs Mirror of"; return; }; start; make_pair; local s; s=$(start_layout)
	ex "xrandr --output DUMMY1 --pos 3600x0"; sleep 1; local c; c=$(start_layout); info "moved B by xrandr: $c"
	check "xrandr moved B" ne "$c" "$s"
	ex "pkill -x xfsettingsd; sleep 1; (XFSETTINGSD_DEBUG=displays xfsettingsd --no-daemon >/tmp/xfsettingsd2.log 2>&1 &)"; sleep 4
	check "xfsettingsd restores the mirror" eq "$(start_layout)" "$s"
	docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings >/tmp/dialog.log 2>&1"; sleep 4; shot
	check "reopened dialog: B's Mirror of shows A" eq "$(mirror_of DUMMY1)" "1 - DUMMY0"; }
hotplug() { # hotplug <Notify value>
	start; make_pair; ex "xfconf-query -c displays -p /Notify -n -t int -s $1"; info "before: $(start_layout)"
	# A dummy output connects at its first mode set; switched off at once, it is a
	# connected output without a CRTC, like a monitor just plugged in. xfsettingsd
	# reloads without polling the driver, so poll once and send one more screen
	# change (a larger screen) for it to see the new output.
	ex "xrandr --addmode DUMMY3 1920x1080 && xrandr --output DUMMY3 --mode 1920x1080 --pos 0x1200 && xrandr --output DUMMY3 --off"
	sleep 3; ex "xrandr -q >/dev/null; xrandr --fb 8000x4000"
	sleep 5; shot; info "after: $(start_layout)"
	ex "grep -iE 'new output|enabling crtc' /tmp/xfsettingsd.log" | while read -r l; do info "xfsettingsd: $l"; done
	check "pair still mirrored" eq "$(geom DUMMY1)" "$(geom DUMMY0)"
	check "new output is active" active DUMMY3
}
X12() { hotplug 2; local n; n=$(geom DUMMY3)
	if eq "${n#*+}" "${geom0:=$(geom DUMMY0 | cut -d+ -f2-)}"; then info "new output joined the pair"; else info "new output at ${n#*+}, pair at $geom0"; fi
	unset geom0; check "no overlap" eq "$(overlaps)" ""
	if is_rework; then check "new output joined the pair" eq "$(geom DUMMY3)" "$(geom DUMMY0)"; fi; }
X13() { hotplug 3; check "no overlap" eq "$(overlaps)" ""; }

# --- Cases added with the rework (v2) ------------------------------------
# Mirror of: choose <target> for <output> and apply
mirror_of_apply() { ui output "$1"; sleep .5; ui combo "'Mirror of'" "'$2'"; sleep .5; apply; }
X14() { has_mirror_of || { info "needs Mirror of"; return; }; LAYOUT=three start
	mirror_of_apply DUMMY1 "1 - DUMMY0"; mirror_of_apply DUMMY2 "1 - DUMMY0"; shot
	info "after: $(start_layout)"
	check "all three at A's position" eq "$(geom DUMMY1) $(geom DUMMY2)" "$(geom DUMMY0) $(geom DUMMY0)"
	check "C's Mirror of shows A" eq "$(mirror_of DUMMY2)" "1 - DUMMY0"; }
X15() { has_mirror_of || { info "needs Mirror of"; return; }; LAYOUT=three start
	mirror_of_apply DUMMY1 "1 - DUMMY0"; mirror_of_apply DUMMY2 "2 - DUMMY1"; shot
	info "after: $(start_layout)"
	check "C mirroring B joins A and B" eq "$(geom DUMMY2)" "$(geom DUMMY0)"
	check "B still mirrors A" eq "$(geom DUMMY1)" "$(geom DUMMY0)"; }
X16() { has_mirror_of || { info "needs Mirror of"; return; }; LAYOUT=three start
	mirror_of_apply DUMMY1 "1 - DUMMY0"; mirror_of_apply DUMMY2 "1 - DUMMY0"
	ui output DUMMY1; sleep .5; ui combo "'Mirror of'" None; sleep .5; apply; shot
	info "after: $(start_layout)"
	check "A and C still mirrored" eq "$(geom DUMMY2)" "$(geom DUMMY0)"
	check "B right of them" eq "$(geom DUMMY1)" "1920x1080+1920+0"
	check "no overlap" eq "$(overlaps)" ""; }
X17() { LAYOUT=three start
	if has_mirror_of; then mirror_of_apply DUMMY1 "1 - DUMMY0"; mirror_of_apply DUMMY2 "1 - DUMMY0"
	else ex "xrandr --output DUMMY1 --pos 0x0 --output DUMMY2 --pos 0x0"; sleep 2
		docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings >/tmp/dialog.log 2>&1"; sleep 3; fi
	# a fourth output to drag the group around
	ex "xrandr --addmode DUMMY3 1920x1080 && xrandr --output DUMMY3 --mode 1920x1080 --pos 1920x0"; sleep 2
	docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings >/tmp/dialog.log 2>&1"; sleep 3
	info "before: $(start_layout)"
	ui drag 960 540 3840 0; sleep .5; apply; shot; info "after: $(start_layout)"
	check "the three stay mirrored" eq "$(geom DUMMY1) $(geom DUMMY2)" "$(geom DUMMY0) $(geom DUMMY0)"
	check "the group moved right of D" bash -c "(( $(geom DUMMY0 | cut -d+ -f2) >= $(geom DUMMY3 | cut -d+ -f2) + 1920 ))"
	check "no overlap" eq "$(overlaps)" ""; }
# New output with "mirror" and no mirror in the layout
hotplug_plain() { # hotplug_plain <primary output or "none">
	LAYOUT=three start; ex "xfconf-query -c displays -p /Notify -n -t int -s 2"
	if [[ $1 == none ]]; then ex "xrandr --output DUMMY0 --noprimary"; else ex "xrandr --output $1 --primary"; fi
	info "before: $(start_layout)"
	ex "xrandr --addmode DUMMY3 1920x1080 && xrandr --output DUMMY3 --mode 1920x1080 --pos 0x1080 && xrandr --output DUMMY3 --off"
	sleep 3; ex "xrandr -q >/dev/null; xrandr --fb 9000x4000"; sleep 5; shot
	info "after: $(start_layout)"
	ex "grep -E 'mirrors CRTC|can.t mirror' /tmp/xfsettingsd.log" | while read -r l; do info "xfsettingsd: $l"; done
	check "new output is active" active DUMMY3; }
X18() { hotplug_plain DUMMY1
	if is_rework; then check "new output mirrors the primary (B)" eq "$(geom DUMMY3)" "$(geom DUMMY1)"
	else info "new output at $(geom DUMMY3)"; fi; }
X19() { hotplug_plain none
	check "new output at the origin, on A" eq "$(geom DUMMY3)" "$(geom DUMMY0)"; }
X20() { # the primary has a mode the new output lacks: it falls back to the origin
	start; ex "xfconf-query -c displays -p /Notify -n -t int -s 2"; ex "xrandr --output DUMMY2 --primary"
	info "before: $(start_layout)"
	ex "xrandr --addmode DUMMY3 1920x1080 && xrandr --output DUMMY3 --mode 1920x1080 --pos 0x1200 && xrandr --output DUMMY3 --off"
	sleep 3; ex "xrandr -q >/dev/null; xrandr --fb 9000x4000"; sleep 5; shot
	info "after: $(start_layout)"
	ex "grep -E 'mirrors CRTC|can.t mirror' /tmp/xfsettingsd.log" | while read -r l; do info "xfsettingsd: $l"; done
	check "new output is active" active DUMMY3
	check "new output at the origin" bash -c "[[ $(geom DUMMY3) == *+0+0 ]]"; }

mkdir -p "$RES"
# The quick-setup popup (xfce4-display-settings -m) in place of the dialog
popup() { docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings -m >/tmp/dialog.log 2>&1"; sleep 3; }
dialog() { docker exec -d xfce4-settings-ui-x11 sh -c ". /tmp/env; pkill -x xfce4-display-s; while pgrep -x xfce4-display-s >/dev/null; do sleep 0.1; done; exec xfce4-display-settings >/tmp/dialog.log 2>&1"; sleep 3; }
# The popup opens with Extend selected (outputs side by side)
# press <text>: press the popup's radio button above <text>, then wait up to 15 s for the
# layout to change (the popup saves, xfsettingsd applies) and 1 s more
press() { local before; before=$(start_layout); ui radio "$1"
	for _ in $(seq 30); do sleep .5; [[ "$(start_layout)" != "$before" ]] && break; done; sleep 1; }
popup_mirror() { popup; info "popup: Mirror $(ui radio Mirror state), Extend $(ui radio Extend state)"; press Mirror; }
same_origin_and_size() { eq "$(geom DUMMY0 | cut -d+ -f2-) $(geom DUMMY1) $(geom DUMMY2)" "0+0 $(geom DUMMY0) $(geom DUMMY0)"; }
X21() { LAYOUT=three start; popup_mirror; shot
	info "after: $(start_layout)"
	check "all three at 0,0 with one size" same_origin_and_size
	if has_mirror_of; then dialog
		check "B's and C's Mirror of show A" eq "$(mirror_of DUMMY1)|$(mirror_of DUMMY2)" "1 - DUMMY0|1 - DUMMY0"
	fi; }
X23() { LAYOUT=three start; popup_mirror
	check "mirrored first" same_origin_and_size
	press Extend; shot
	info "after extend: $(start_layout)"
	check "A and B apart" apart DUMMY0 DUMMY1; }

for V in $VERSIONS; do
	mkdir -p "$RES/$V"
	for c in $CASES; do
		OUT=$RES/$V/$c; : > "$OUT.txt"
		log "== $V $c"
		$c
	done
done
docker rm -f xfce4-settings-ui-x11 >/dev/null
grep -h "FAIL\|INFO\|==" "$RES"/*/*.txt >/dev/null || true
