#!/usr/bin/env bash
# Build test for the overlay's app-misc/openrgb-plugin-effects, Gentoo's ebuild
# plus the Sequence fix. Runs as root on a Gentoo system that can be thrown
# away: the CI job runs it in the gentoo/stage3 container, one phase per step.
#
#   setup            Portage settings: the overlay, ~amd64 for it, the
#                    desktop profile, prebuilt dependencies
#   drift            the ebuild is still Gentoo's ebuild plus the overlay's
#                    two changes (KEYWORDS and PATCHES+=), and files/ holds
#                    Gentoo's files plus the patch; needs only Gentoo's
#                    repository (GENTOO, default /var/db/repos/gentoo)
#   resolve          emerge picks the overlay's version over Gentoo's
#   build            emerge it; the patch must apply and the package build
#   check-installed  the installed plugin comes from the overlay, and the
#                    source it was built from has the fix
#
# Usage:
#   test_openrgb_plugin_effects.sh setup|drift|resolve|build|check-installed
#   test_openrgb_plugin_effects.sh all    everything above, in order
#
# OVERLAY is the overlay checkout (default: the repository this script is in).
# The version under test is the overlay's only openrgb-plugin-effects ebuild.
# Its revision is Gentoo's plus 100 (see scripts/openrgb_plugin_effects_bump.py).
set -euo pipefail

OVERLAY=${OVERLAY:-$(cd "$(dirname "$0")/../.." && pwd)}
GENTOO=${GENTOO:-/var/db/repos/gentoo}
CP=app-misc/openrgb-plugin-effects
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
PVR=$(basename "$OVERLAY_EB" .ebuild); PVR=${PVR#"$PN"-}   # 1.1-r100
PV=${PVR%-r*}                                             # 1.1
REV=${PVR##*-r}                                           # 100
if [[ $PVR != *-r* || $REV -lt 100 ]]; then
	echo "::error::$PN-$PVR: the overlay's revision must be Gentoo's plus 100"
	exit 1
fi
if [[ $REV -eq 100 ]]; then GENTOO_PVR=$PV; else GENTOO_PVR=$PV-r$((REV - 100)); fi
PATCH=$PN-$PV-sequence-previous-color-flash.patch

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
	mkdir -p /etc/portage/repos.conf /etc/portage/package.accept_keywords "$LOGDIR"
	cat > /etc/portage/repos.conf/irregularthanis.conf <<-EOF
	[irregularthanis]
	location = $OVERLAY
	EOF
	echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
	cat >> /etc/portage/make.conf <<-EOF
	# Containers can't use Portage's sandboxes. Dependencies come prebuilt from
	# Gentoo's binary package server. keepwork keeps the built sources for
	# check-installed.
	FEATURES="\${FEATURES} -sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox getbinpkg keepwork"
	# Every build prints its output to the job log, so a long compile shows
	# its progress instead of minutes of silence
	EMERGE_DEFAULT_OPTS="--color=n --quiet-build=n"
	PORT_LOGDIR="$LOGDIR"
	EMERGE_WARNING_DELAY=0
	MAKEOPTS="-j$(nproc)"
	EOF
	# The desktop profile's USE flags match more of the prebuilt Qt packages
	eselect profile set default/linux/amd64/23.0/desktop
	eselect profile show
}

# Gentoo's ebuild with KEYWORDS and the overlay's comment and PATCHES+= block
# taken out must be the overlay's ebuild with the same lines taken out, and
# the overlay's files/ must hold Gentoo's files unchanged plus the patch. If
# this fails, Gentoo changed its package: run the bump script.
phase_drift() {
	local gentoo_eb=$GENTOO/$CP/$PN-$GENTOO_PVR.ebuild f name
	if [[ ! -f $gentoo_eb ]]; then
		t_fail "Gentoo no longer has $PN-$GENTOO_PVR.ebuild: run scripts/openrgb_plugin_effects_bump.py"
		finish
	fi
	strip() { sed -e '/^KEYWORDS=/d' -e '/^# Overlay:/,/^)$/d' "$1" | cat -s; }
	if diff -u <(strip "$gentoo_eb") <(strip "$OVERLAY_EB"); then
		t_pass "$PN-$PVR is Gentoo's $PN-$GENTOO_PVR.ebuild plus KEYWORDS and PATCHES+="
	else
		t_fail "Gentoo's $PN-$GENTOO_PVR.ebuild changed (diff above): run scripts/openrgb_plugin_effects_bump.py"
	fi
	t_check "KEYWORDS is ~amd64" grep -qx 'KEYWORDS="~amd64"' "$OVERLAY_EB"
	# shellcheck disable=SC2016 # the ebuild's text, not expanded here
	t_check "PATCHES+= names files/$PATCH" grep -qF '"${FILESDIR}"/${P}-sequence-previous-color-flash.patch' "$OVERLAY_EB"
	t_check "files/$PATCH exists" test -s "$OVERLAY/$CP/files/$PATCH"
	for f in "$GENTOO/$CP"/files/*; do
		[[ -e $f ]] || continue
		name=$(basename "$f")
		t_check "files/$name is Gentoo's" cmp -s "$f" "$OVERLAY/$CP/files/$name"
	done
	for f in "$OVERLAY/$CP"/files/*; do
		name=$(basename "$f")
		[[ $name == "$PATCH" || -e $GENTOO/$CP/files/$name ]] || t_fail "files/$name is neither Gentoo's nor the overlay's patch"
	done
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
	log=$(find "$LOGDIR" -name "app-misc:$PN-$PVR:*.log" | sort | tail -n1)
	if [[ -z $log ]]; then
		t_fail "no build log for $CP-$PVR in $LOGDIR"
	else
		t_check "the build applied $PATCH" grep -qF "Applying $PATCH" "$log"
	fi
	finish
}

phase_check_installed() {
	local lib work src
	t_check "$CP-$PVR from ::irregularthanis is installed" \
		bash -c "[[ \$(cat /var/db/pkg/$CP-$PVR/repository 2>/dev/null) == irregularthanis ]]"
	lib=$(find /usr/lib*/openrgb/plugins -name libOpenRGBEffectsPlugin.so 2>/dev/null | head -n1)
	t_check "the plugin library is installed" test -n "$lib"
	if [[ -n $lib ]]; then
		t_check "$lib is a shared library" bash -c "file -L '$lib' | grep -q 'ELF.*shared object'"
		t_check "$lib is the installed package's" grep -qF "$lib" "/var/db/pkg/$CP-$PVR/CONTENTS"
	fi

	# The sources the plugin was built from (FEATURES=keepwork)
	work=/var/tmp/portage/$CP-$PVR/work
	src=$(find "$work" -path '*/Effects/Sequence/Sequence.cpp' 2>/dev/null | head -n1)
	t_check "the build's Sequence.cpp is kept" test -n "$src"
	if [[ -n $src ]]; then
		t_check "Sequence.cpp splits progress in double precision" grep -q '^ *double whole;' "$src"
		t_check "Sequence.cpp takes the color index from the same whole part" \
			grep -qF 'current_color_index = ((unsigned int)whole + 1) % colors_count;' "$src"
		t_check "Sequence.cpp no longer uses a float whole part" bash -c "! grep -q '^ *float whole;' '$src'"
	fi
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
