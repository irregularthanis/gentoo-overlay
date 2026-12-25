#!/usr/bin/env bash
# Install and compile test for the overlay's sys-kernel/gentoo-sources, Gentoo's
# ebuild plus the amdgpu cursor idle fix. Runs as root on a Gentoo system
# that can be thrown away: the CI job runs it in the gentoo/stage3 container,
# one phase per step.
#
#   setup            Portage settings: the overlay, ~amd64 for it, prebuilt
#                    packages, and the tools a kernel build needs
#   drift            every overlay ebuild is still Gentoo's ebuild of that
#                    version plus the overlay's two changes (KEYWORDS and
#                    PATCHES+=), and files/ holds Gentoo's files plus one
#                    patch per version; needs only Gentoo's repository
#                    (GENTOO, default /var/db/repos/gentoo)
#   resolve          emerge picks the overlay's newest version over Gentoo's
#   install          emerge it; the patch must apply
#   check-installed  the installed tree comes from the overlay and has the fix
#   compile          configure the installed tree for amdgpu (out of tree, in
#                    BUILD_DIR) and compile the amdgpu driver, which includes
#                    the patched file; no compiler warning in that file
#
# Usage:
#   test_gentoo_sources.sh setup|drift|resolve|install|check-installed|compile
#   test_gentoo_sources.sh all    everything above, in order
#
# OVERLAY is the overlay checkout (default: the repository this script is in).
# The overlay can carry several gentoo-sources versions, each Gentoo's
# revision plus 100 (see scripts/gentoo_sources_bump.py). drift checks all of
# them; the other phases install and check the newest, which emerge picks.
set -euo pipefail

OVERLAY=${OVERLAY:-$(cd "$(dirname "$0")/../.." && pwd)}
GENTOO=${GENTOO:-/var/db/repos/gentoo}
BUILD_DIR=${BUILD_DIR:-/var/tmp/kbuild}
CP=sys-kernel/gentoo-sources
PN=${CP#*/}
LOGDIR=/var/log/portage
ISM=drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_ism.c

shopt -s nullglob
ebuilds=("$OVERLAY/$CP/$PN"-*.ebuild)
shopt -u nullglob
if [[ ${#ebuilds[@]} -eq 0 ]]; then
	echo "::error::no $PN ebuild in $OVERLAY/$CP"
	exit 1
fi
# Oldest first, newest last
mapfile -t ebuilds < <(printf '%s\n' "${ebuilds[@]}" | sort -V)

# Sets PVR, PV, REV, GENTOO_PVR, PATCH and TREE for an overlay ebuild
version_of() {
	PVR=$(basename "$1" .ebuild); PVR=${PVR#"$PN"-}   # 7.3.8-r100
	PV=${PVR%-r*}                                     # 7.3.8
	REV=${PVR##*-r}                                   # 100
	if [[ $PVR != *-r* || $REV -lt 100 ]]; then
		echo "::error::$PN-$PVR: the overlay's revision must be Gentoo's plus 100"
		exit 1
	fi
	if [[ $REV -eq 100 ]]; then GENTOO_PVR=$PV; else GENTOO_PVR=$PV-r$((REV - 100)); fi
	PATCH=$PN-$PV-amdgpu-cursor-idle.patch
	# kernel-2.eclass puts the revision into the kernel's name
	TREE=/usr/src/linux-$PV-gentoo-r$REV
}
for eb in "${ebuilds[@]}"; do version_of "$eb"; done   # checks every name
OVERLAY_EB=${ebuilds[-1]}
version_of "$OVERLAY_EB"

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
	# Containers can't use Portage's sandboxes. Packages come prebuilt from
	# Gentoo's binary package server.
	FEATURES="\${FEATURES} -sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox getbinpkg"
	# Every build prints its output to the job log, so a long compile shows
	# its progress instead of minutes of silence
	EMERGE_DEFAULT_OPTS="--color=n --quiet-build=n"
	PORT_LOGDIR="$LOGDIR"
	EMERGE_WARNING_DELAY=0
	MAKEOPTS="-j$(nproc)"
	EOF
	# What building a kernel needs beyond stage3: bc, flex and bison for
	# Kconfig and the build, libelf for objtool
	emerge --oneshot --noreplace sys-devel/bc sys-devel/flex sys-devel/bison dev-libs/elfutils
}

# Gentoo's ebuild with KEYWORDS and the overlay's comment and PATCHES+= block
# taken out must be the overlay's ebuild with the same lines taken out, and
# the overlay's files/ must hold Gentoo's files unchanged plus the patch. If
# this fails, Gentoo changed its package: run the bump script.
phase_drift() {
	local eb gentoo_eb f name patches=()
	strip() { sed -e '/^KEYWORDS=/d' -e '/^# Overlay:/,/^)$/d' "$1" | cat -s; }
	for eb in "${ebuilds[@]}"; do
		version_of "$eb"
		patches+=("$PATCH")
		gentoo_eb=$GENTOO/$CP/$PN-$GENTOO_PVR.ebuild
		if [[ ! -f $gentoo_eb ]]; then
			t_fail "Gentoo no longer has $PN-$GENTOO_PVR.ebuild: run scripts/gentoo_sources_bump.py"
			continue
		fi
		if diff -u <(strip "$gentoo_eb") <(strip "$eb"); then
			t_pass "$PN-$PVR is Gentoo's $PN-$GENTOO_PVR.ebuild plus KEYWORDS and PATCHES+="
		else
			t_fail "Gentoo's $PN-$GENTOO_PVR.ebuild changed (diff above): run scripts/gentoo_sources_bump.py"
		fi
		t_check "$PN-$PVR: KEYWORDS is ~amd64" grep -qx 'KEYWORDS="~amd64"' "$eb"
		# shellcheck disable=SC2016 # the ebuild's text, not expanded here
		t_check "$PN-$PVR: PATCHES+= names files/$PATCH" grep -qF '"${FILESDIR}"/${P}-amdgpu-cursor-idle.patch' "$eb"
		t_check "files/$PATCH exists" test -s "$OVERLAY/$CP/files/$PATCH"
	done
	for f in "$GENTOO/$CP"/files/*; do
		[[ -e $f ]] || continue
		name=$(basename "$f")
		t_check "files/$name is Gentoo's" cmp -s "$f" "$OVERLAY/$CP/files/$name"
	done
	for f in "$OVERLAY/$CP"/files/*; do
		name=$(basename "$f")
		[[ " ${patches[*]} " == *" $name "* || -e $GENTOO/$CP/files/$name ]] \
			|| t_fail "files/$name is neither Gentoo's nor the patch of an overlay version"
	done
	finish
}

phase_resolve() {
	local out
	out=$(emerge --pretend --verbose --oneshot "$CP" 2>&1) || { echo "$out"; t_fail "emerge --pretend $CP failed"; finish; }
	echo "$out" | grep -F "$CP-" || true
	# Each gentoo-sources version is its own slot, which emerge prints between
	# the version and the repository: gentoo-sources-7.3.8-r100:7.3.8-r100::irregularthanis
	t_check "emerge picks $CP-$PVR::irregularthanis" \
		grep -qE "${CP//./\\.}-${PVR//./\\.}(:[^: ]+)?::irregularthanis( |$)" <<< "$out"
	finish
}

phase_install() {
	emerge --oneshot "$CP"
	local log
	log=$(find "$LOGDIR" -name "sys-kernel:$PN-$PVR:*.log" | sort | tail -n1)
	if [[ -z $log ]]; then
		t_fail "no install log for $CP-$PVR in $LOGDIR"
	else
		t_check "the install applied $PATCH" grep -qF "Applying $PATCH" "$log"
	fi
	finish
}

phase_check_installed() {
	t_check "$CP-$PVR from ::irregularthanis is installed" \
		bash -c "[[ \$(cat /var/db/pkg/$CP-$PVR/repository 2>/dev/null) == irregularthanis ]]"
	t_check "the tree is $TREE" test -f "$TREE/Makefile"
	t_check "the kernel's name carries the revision (-gentoo-r$REV)" \
		grep -qx "EXTRAVERSION = -gentoo-r$REV" "$TREE/Makefile"
	t_check "$ISM is the installed package's" grep -qF "$TREE/$ISM" "/var/db/pkg/$CP-$PVR/CONTENTS"
	if [[ -f $TREE/$ISM ]]; then
		# The fix: a HYSTERESIS_BUSY case that disallows idle when a cursor
		# update starts during HYSTERESIS_WAITING
		local body
		body=$(sed -n '/^\tcase DM_ISM_STATE_HYSTERESIS_BUSY:$/,/^\t\tbreak;$/p' "$TREE/$ISM")
		t_check "$ISM has the HYSTERESIS_BUSY case" test -n "$body"
		t_check "it acts when the update starts in HYSTERESIS_WAITING" \
			grep -qF 'if (ism->previous_state == DM_ISM_STATE_HYSTERESIS_WAITING) {' <<< "$body"
		t_check "it disallows idle optimizations" grep -qF 'dc_allow_idle_optimizations(dc, false);' <<< "$body"
	else
		t_fail "$TREE/$ISM is missing"
	fi
	finish
}

phase_compile() {
	local log=$BUILD_DIR.log obj
	mkdir -p "$BUILD_DIR"
	make -C "$TREE" O="$BUILD_DIR" defconfig >/dev/null
	"$TREE/scripts/config" --file "$BUILD_DIR/.config" --module DRM_AMDGPU --enable DRM_AMD_DC
	make -C "$TREE" O="$BUILD_DIR" olddefconfig >/dev/null
	t_check "the config builds amdgpu as a module" grep -qx 'CONFIG_DRM_AMDGPU=m' "$BUILD_DIR/.config"
	t_check "the config has the display driver (DRM_AMD_DC)" grep -qx 'CONFIG_DRM_AMD_DC=y' "$BUILD_DIR/.config"
	# The ISM is built as part of the amdgpu module's directory
	if make -C "$TREE" O="$BUILD_DIR" -j"$(nproc)" drivers/gpu/drm/amd/amdgpu/ > "$log" 2>&1; then
		t_pass "the amdgpu driver compiles"
	else
		tail -n 60 "$log"
		t_fail "the amdgpu driver doesn't compile (log above)"
	fi
	obj=$BUILD_DIR/${ISM%.c}.o
	t_check "${ISM%.c}.o was built" test -s "$obj"
	if grep -E "amdgpu_dm_ism\.c:[0-9]+:[0-9]+: (warning|error):" "$log"; then
		t_fail "the compiler warned about amdgpu_dm_ism.c (above)"
	else
		t_pass "no compiler warning in amdgpu_dm_ism.c"
	fi
	finish
}

phase_all() {
	phase_setup
	( phase_drift ) || failures=$((failures + 1))
	( phase_resolve ) || failures=$((failures + 1))
	( phase_install ) || failures=$((failures + 1))
	( phase_check_installed ) || failures=$((failures + 1))
	( phase_compile ) || failures=$((failures + 1))
	finish
}

case ${1:-} in
	setup) phase_setup ;;
	drift) phase_drift ;;
	resolve) phase_resolve ;;
	install) phase_install ;;
	check-installed) phase_check_installed ;;
	compile) phase_compile ;;
	all) phase_all ;;
	*) sed -n '2,/^set -e/p' "$0" | sed '$d'; exit 2 ;;
esac
