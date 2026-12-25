#!/usr/bin/env bash
# Build test for the overlay's xfce-base/xfce4-settings, Gentoo's ebuild plus
# the "Mirror of" patch. Runs as root on a Gentoo system that can be thrown
# away: the CI job runs it in the gentoo/stage3 container, one phase per step.
#
#   setup            Portage settings: the overlay, ~amd64 for it, the
#                    desktop profile, prebuilt dependencies
#   drift            the ebuild is still Gentoo's ebuild plus the overlay's
#                    two changes (KEYWORDS and PATCHES); needs only Gentoo's
#                    repository (GENTOO, default /var/db/repos/gentoo)
#   resolve          emerge picks the overlay's version over Gentoo's
#   build            emerge it; the patch must apply and the package build
#   check-installed  the installed dialog has the "Mirror of" row, in its
#                    own row of the settings grid, and no "Mirror displays"
#                    checkbox; xfsettingsd has the new-output mirroring
#
# Usage:
#   test_xfce4_settings.sh setup|drift|resolve|build|check-installed
#   test_xfce4_settings.sh all            everything above, in order
#
# OVERLAY is the overlay checkout (default: the repository this script is in).
# The version under test is the overlay's only xfce4-settings ebuild. Its
# revision is Gentoo's plus 100 (see scripts/xfce4_settings_bump.py).
set -euo pipefail

OVERLAY=${OVERLAY:-$(cd "$(dirname "$0")/../.." && pwd)}
GENTOO=${GENTOO:-/var/db/repos/gentoo}
CP=xfce-base/xfce4-settings
PN=${CP#*/}
LOGDIR=/var/log/portage

shopt -s nullglob
ebuilds=("$OVERLAY/$CP/$PN"-*.ebuild)
shopt -u nullglob
if [[ ${#ebuilds[@]} -ne 1 ]]; then
	echo "::error::expected one $PN ebuild in $OVERLAY/$CP, found ${#ebuilds[@]}"
	exit 1
fi
OVERLAY_EB=${ebuilds[0]}
PVR=$(basename "$OVERLAY_EB" .ebuild); PVR=${PVR#"$PN"-}   # 4.20.5-r100
PV=${PVR%-r*}                                             # 4.20.5
REV=${PVR##*-r}                                           # 100
if [[ $PVR != *-r* || $REV -lt 100 ]]; then
	echo "::error::$PN-$PVR: the overlay's revision must be Gentoo's plus 100"
	exit 1
fi
if [[ $REV -eq 100 ]]; then GENTOO_PVR=$PV; else GENTOO_PVR=$PV-r$((REV - 100)); fi
PATCH=$PN-$PV-display-settings-mirror-of.patch

failures=0
t_pass() { echo "  ok: $*"; }
t_fail() { echo "::error::$*"; echo "  FAIL: $*"; failures=$((failures + 1)); }
t_check() {
	local what=$1; shift
	if "$@"; then t_pass "$what"; else t_fail "$what"; fi
}
finish() {
	if [[ $failures -gt 0 ]]; then
		echo "$failures check(s) failed"
		exit 1
	fi
	echo "All checks passed"
}

# --- Phases ------------------------------------------------------------------

phase_setup() {
	mkdir -p /etc/portage/repos.conf /etc/portage/package.accept_keywords /etc/portage/package.use "$LOGDIR"
	cat > /etc/portage/repos.conf/irregularthanis.conf <<-EOF
	[irregularthanis]
	location = $OVERLAY
	EOF
	echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
	cat >> /etc/portage/make.conf <<-EOF
	# Containers can't use Portage's sandboxes. Dependencies come prebuilt from
	# Gentoo's binary package server.
	FEATURES="\${FEATURES} -sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox getbinpkg"
	# Every build prints its output to the job log, so a long compile shows
	# its progress instead of minutes of silence
	EMERGE_DEFAULT_OPTS="--color=n --quiet-build=n"
	PORT_LOGDIR="$LOGDIR"
	EMERGE_WARNING_DELAY=0
	MAKEOPTS="-j$(nproc)"
	EOF
	# The desktop profile turns on X for the GTK stack, which matches more of
	# the prebuilt packages than the default profile with USE=X added
	eselect profile set default/linux/amd64/23.0/desktop
	# The USE flags of the machine the patch was tested on
	echo "$CP X -wayland -colord -upower -libcanberra libnotify xklavier input_devices_libinput" \
		> /etc/portage/package.use/xfce4-settings
	eselect profile show

	# Gentoo's ebuild doesn't list dev-util/glib-utils, but the build runs its
	# glib-mkenums: the generated enum files in the release depend on the
	# Makefile, which configure always writes again. Desktop systems have it
	# installed already; a bare stage3 doesn't. The overlay's ebuild stays
	# Gentoo's, so install it here.
	emerge --oneshot --noreplace dev-util/glib-utils
}

# Gentoo's ebuild with KEYWORDS and the overlay's comment and PATCHES block
# taken out must be the overlay's ebuild with the same lines taken out. If
# this fails, Gentoo changed its ebuild: copy the change into the overlay's.
phase_drift() {
	local gentoo_eb=$GENTOO/$CP/$PN-$GENTOO_PVR.ebuild
	local overlay_eb=$OVERLAY_EB
	if [[ ! -f $gentoo_eb ]]; then
		t_fail "Gentoo no longer has $PN-$GENTOO_PVR.ebuild: run scripts/xfce4_settings_bump.py"
		finish
	fi
	strip() { sed -e '/^KEYWORDS=/d' -e '/^# Overlay:/,/^)$/d' "$1" | cat -s; }
	if diff -u <(strip "$gentoo_eb") <(strip "$overlay_eb"); then
		t_pass "$PN-$PVR is Gentoo's $PN-$GENTOO_PVR.ebuild plus KEYWORDS and PATCHES"
	else
		t_fail "Gentoo's $PN-$GENTOO_PVR.ebuild changed (diff above): run scripts/xfce4_settings_bump.py"
	fi
	t_check "KEYWORDS is ~amd64" grep -qx 'KEYWORDS="~amd64"' "$overlay_eb"
	# shellcheck disable=SC2016 # the ebuild's text, not expanded here
	t_check "PATCHES names files/$PATCH" grep -qF '"${FILESDIR}"/${P}-display-settings-mirror-of.patch' "$overlay_eb"
	t_check "files/$PATCH exists" test -s "$OVERLAY/$CP/files/$PATCH"
	finish
}

phase_resolve() {
	local out
	out=$(emerge --pretend --verbose --oneshot "$CP" 2>&1) || { echo "$out"; t_fail "emerge --pretend $CP failed"; finish; }
	echo "$out" | grep -F "$CP-" || true
	t_check "emerge picks $CP-$PVR::irregularthanis" grep -qF "$CP-$PVR::irregularthanis" <<< "$out"
	finish
}

phase_build() {
	emerge --oneshot "$CP"
	local log
	log=$(find "$LOGDIR" -name "xfce-base:xfce4-settings-$PVR:*.log" | sort | tail -n1)
	if [[ -z $log ]]; then
		t_fail "no build log for $CP-$PVR in $LOGDIR"
	else
		t_check "the build applied $PATCH" grep -qF "Applying $PATCH" "$log"
	fi
	finish
}

phase_check_installed() {
	local bin=${DISPLAY_SETTINGS_BIN:-/usr/bin/xfce4-display-settings} glade
	t_check "$CP-$PVR from ::irregularthanis is installed" \
		bash -c "[[ \$(cat /var/db/pkg/$CP-$PVR/repository 2>/dev/null) == irregularthanis ]]"
	t_check "$bin is installed" test -x "$bin"
	[[ -x $bin ]] || finish

	# The dialog's GtkBuilder file is compiled into the binary as a resource
	glade=$(mktemp)
	if ! gresource extract "$bin" /org/xfce/settings/display-dialog.glade > "$glade"; then
		t_fail "can't extract display-dialog.glade from $bin"
		finish
	fi
	if python3 -I - "$glade" <<-'EOF'
	import sys
	import xml.etree.ElementTree as ET

	failures = 0
	def check(what, ok):
	    global failures
	    print(("  ok: " if ok else "  FAIL: ") + what)
	    if not ok:
	        print("::error::" + what)
	        failures += 1

	root = ET.parse(sys.argv[1]).getroot()
	objects = {o.get("id"): o for o in root.iter("object") if o.get("id")}
	def prop(obj, name):
	    p = obj.find(f"property[@name='{name}']")
	    return None if p is None else p.text

	combo = objects.get("randr-mirror-of")
	label = objects.get("label-mirror-of")
	check("the dialog has a randr-mirror-of combo box", combo is not None and combo.get("class") == "GtkComboBox")
	check("the dialog has a label-mirror-of label", label is not None and label.get("class") == "GtkLabel")
	if combo is None or label is None:
	    sys.exit(1)
	check('the label reads "Mirror _of:"', prop(label, "label") == "Mirror _of:")
	check("the label's mnemonic opens the combo box", prop(label, "mnemonic-widget") == "randr-mirror-of")

	# Cells of the per-output settings grid
	grid = objects["table1"]
	cells = {}
	for child in grid.findall("child"):
	    obj = child.find("object")
	    packing = child.find("packing")
	    if obj is None or packing is None:
	        continue
	    left = int(prop(packing, "left-attach") or 0)
	    top = int(prop(packing, "top-attach") or 0)
	    width = int(prop(packing, "width") or 1)
	    for x in range(left, left + width):
	        cells.setdefault((x, top), []).append(obj.get("id") or obj.get("class"))
	shared = {k: v for k, v in cells.items() if len(v) > 1}
	check(f"no two widgets share a cell of the settings grid {shared or ''}", not shared)

	def row(obj_id):
	    return next((top for (x, top), ids in cells.items() if obj_id in ids), None)
	check("the label and combo box share a row", row("label-mirror-of") == row("randr-mirror-of") is not None)
	check("the row is below Reflection", row("randr-mirror-of") > row("randr-reflection"))
	check("the Apply button's row is below it", row("hbox1") > row("randr-mirror-of"))

	# The "Mirror displays" checkbox is gone: mirroring every display is
	# choosing the same "Mirror of" for each, as the upstream review asked
	check('the "Mirror displays" checkbox is removed', objects.get("mirror-displays") is None)
	sys.exit(1 if failures else 0)
	EOF
	then :; else failures=$((failures + 1)); fi
	rm -f "$glade"

	# xfsettingsd puts a new output on an existing mirror (its debug messages
	# are compiled in whether or not debugging is on)
	local xfsd=${XFSETTINGSD_BIN:-/usr/bin/xfsettingsd}
	t_check "$xfsd mirrors new outputs onto an existing mirror" \
		grep -qaF "mirrors CRTC %lu at %d,%d" "$xfsd"
	finish
}

phase_all() {
	phase_setup
	( phase_drift ) || failures=$((failures + 1))
	( phase_resolve ) || failures=$((failures + 1))
	( phase_build ) || failures=$((failures + 1))
	( phase_check_installed ) || failures=$((failures + 1))
	finish
}

case ${1:-} in
	setup) phase_setup ;;
	drift) phase_drift ;;
	resolve) phase_resolve ;;
	build) phase_build ;;
	check-installed) phase_check_installed ;;
	all) phase_all ;;
	*) sed -n '2,/^set -e/p' "$0" | sed '$d'; exit 2 ;;
esac
