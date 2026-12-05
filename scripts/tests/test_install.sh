#!/usr/bin/env bash
# Install test, run inside a gentoo/stage3 container by the CI workflow. The
# overlay is mounted at /overlay and the Gentoo repository at
# /var/db/repos/gentoo. For each kernel build (x86-64-v3 and generic) whose
# files are on CachyOS's mirror:
#
#   1. install the four packages the way the guide does
#   2. check what they installed
#   3. remove them
#   4. emerge --depclean
#   5. check that the system is back to what it was before step 1
#
# It also checks how emerge resolves USE=nvidia, without installing drivers.
#
# Usage: test_install.sh
set -euo pipefail

OVERLAY=/overlay
GENTOO=/var/db/repos/gentoo
WORK=$(mktemp -d)
PACKAGES=(
	app-crypt/cachyos-eac-signing-key
	sys-boot/systemd-boot-cachyos-signed-bin
	app-admin/cachyos-eac-tools
	sys-kernel/cachyos-eac-kernel-bin
)

failures=0
pass() { echo "  ok: $*"; }
fail() { echo "::error::$*"; echo "  FAIL: $*"; failures=$((failures + 1)); }
check() {
	local what=$1; shift
	if "$@"; then pass "$what"; else fail "$what"; fi
}
group() { echo "::group::$*"; }
endgroup() { echo "::endgroup::"; }

# --- Portage setup -----------------------------------------------------------

mkdir -p /etc/portage/repos.conf /etc/portage/package.accept_keywords /etc/portage/package.use
cat > /etc/portage/repos.conf/irregularthanis.conf <<EOF
[irregularthanis]
location = $OVERLAY
EOF
echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
cat >> /etc/portage/make.conf <<'EOF'
# Containers can't use Portage's sandboxes. Dependencies come prebuilt from
# Gentoo's binary package server.
FEATURES="${FEATURES} -sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox getbinpkg"
EMERGE_DEFAULT_OPTS="--color=n --quiet-build=y"
CLEAN_DELAY=0
EMERGE_WARNING_DELAY=0
EOF
echo "MAKEOPTS=\"-j$(nproc)\"" >> /etc/portage/make.conf

newest_pv() { # newest_pv CATEGORY/PACKAGE
	local pn=${1#*/}
	find "$OVERLAY/$1" -maxdepth 1 -name "$pn-*.ebuild" -printf '%f\n' |
		sed -e "s/^$pn-//" -e 's/\.ebuild$//' | sort -V | tail -n1
}

KPV=$(newest_pv sys-kernel/cachyos-eac-kernel-bin)
KV="${KPV%_p*}-${KPV##*_p}-cachyos-eac"
CA_FPR=$(sed -n 's/^CA_FPR="\(.*\)"$/\1/p' "$OVERLAY"/app-crypt/cachyos-eac-signing-key/*.ebuild | tail -n1)
echo "Testing kernel $KPV ($KV)"

# on_mirror VARIANT: true when every file of the newest kernel for VARIANT
# (x86-64-v3 or generic) is on the mirror. CachyOS deletes old files, so an
# older version may only exist in one variant.
on_mirror() {
	python3 -I - "$OVERLAY/scripts/bump.py" "$KPV" "$1" <<'EOF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("bump", sys.argv[1])
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)
urls = bump.upstream_urls("sys-kernel/cachyos-eac-kernel-bin", sys.argv[2])
want = [u for u in urls if ("/x86_64_v3/" in u) == (sys.argv[3] == "x86-64-v3")]
sys.exit(0 if want and all(bump.mirror_has(u) for u in want) else 1)
EOF
}

# --- Snapshots ---------------------------------------------------------------

# Every path on the root filesystem, except places that change on their own
# (caches, logs, temporary files, the Portage configuration this script wrote,
# the repositories and distfiles). /var/db/pkg is included, so an installed
# package that wasn't removed shows up too.
snapshot() {
	find / -xdev \( \
		-path /proc -o -path /sys -o -path /dev -o -path /run -o \
		-path /tmp -o -path /var/tmp -o -path /var/cache -o -path /var/log -o \
		-path /var/db/repos -o -path /etc/portage -o -path /root -o \
		-path "$OVERLAY" -o -path "$WORK" \
	\) -prune -o -printf '%y %p\n' | LC_ALL=C sort
}

# The boot setup, which the packages must never touch
boot_state() {
	{
		sha256sum /etc/fstab 2>/dev/null || true
		find /boot /efi -printf '%y %p %s\n' 2>/dev/null || true
	} | LC_ALL=C sort
}

# Contents that must be the same after the packages are removed
state() {
	boot_state
	sha256sum /var/lib/portage/world 2>/dev/null || true
}

group "Baseline"
emerge --depclean
snapshot > "$WORK/before.paths"
state > "$WORK/before.state"
boot_state > "$WORK/before.boot"
echo "$(wc -l < "$WORK/before.paths") paths"
endgroup

# --- Checks after installing -------------------------------------------------

# The tool's own signature check, loaded without running a command
load_tool() {
	# shellcheck disable=SC1090
	source <(sed -e 's#^CONF=.*#CONF=/nonexistent#' -e '/^case \${1:-} in/,$d' /usr/sbin/cachyos-eac)
}

distfile() { # distfile NAME-GLOB: the downloaded package file
	local f
	f=$(find /var/cache/distfiles -maxdepth 1 -name "$1" | head -n1)
	[[ -n $f ]] || { echo "no distfile $1" >&2; return 1; }
	echo "$f"
}

same_tree() { # same_tree DIR1 DIR2 [diff options]: byte-identical trees
	local a=$1 b=$2; shift 2
	diff -r --no-dereference "$@" "$a" "$b" >&2
}

check_installed() {
	local variant=$1 log=$2 p d rc

	for p in "${PACKAGES[@]}"; do
		check "$p is installed" portageq has_version / "$p"
	done

	# cachyos-eac-tools
	check "cachyos-eac is installed and executable" test -x /usr/sbin/cachyos-eac
	check "/etc/cachyos-eac.conf has only comments" \
		bash -c '! grep -vE "^[[:space:]]*(#|$)" /etc/cachyos-eac.conf'
	rc=0; cachyos-eac is-set-up || rc=$?
	check "cachyos-eac is-set-up says not set up (1) without an ESP" test "$rc" -eq 1

	# cachyos-eac-signing-key
	local crt=/usr/share/cachyos-eac/cachyos-eac-ca.crt der=/usr/share/cachyos-eac/cachyos-eac-ca.der
	check "CA certificate fingerprint is the pinned one" \
		test "$(openssl x509 -in "$crt" -noout -fingerprint -sha256 | cut -d= -f2)" = "$CA_FPR"
	check "DER copy is the same certificate" \
		cmp -s <(openssl x509 -in "$crt" -outform DER) "$der"
	check "sbctl custom db copy is identical" \
		cmp -s "$der" /var/lib/sbctl/keys/custom/db/cachyos-eac-ca.der

	load_tool

	# systemd-boot-cachyos-signed-bin
	local efi=/usr/lib/cachyos-eac/systemd-bootx64.efi.signed
	d=$(distfile 'systemd-boot-cachyos-signed-bin-*.tar.zst')
	check "systemd-boot is byte-identical to CachyOS's file" \
		cmp -s <(tar --zstd -xOf "$d" usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed) "$efi"
	check "systemd-boot carries only the CachyOS EAC CA signature" signed_by_ca "$efi"

	# cachyos-eac-kernel-bin
	if [[ $variant == x86-64-v3 ]]; then
		d=$(distfile "cachyos-eac-kernel-bin-$KPV-x86-64-v3.tar.zst")
	else
		d=$(distfile "cachyos-eac-kernel-bin-$KPV-x86-64.tar.zst")
	fi
	mkdir -p "$WORK/kernel"
	tar --zstd -xf "$d" -C "$WORK/kernel" "usr/lib/modules/$KV"
	check "kernel tree is byte-identical to CachyOS's package (except depmod output)" \
		same_tree "$WORK/kernel/usr/lib/modules/$KV" "/lib/modules/$KV" \
		-x 'modules.alias' -x 'modules.alias.bin' -x 'modules.builtin.alias.bin' \
		-x 'modules.builtin.bin' -x 'modules.dep' -x 'modules.dep.bin' -x 'modules.devname' \
		-x 'modules.softdep' -x 'modules.symbols' -x 'modules.symbols.bin' -x 'modules.weakdep'
	rm -rf "$WORK/kernel"
	check "kernel carries only the CachyOS EAC CA signature" signed_by_ca "/lib/modules/$KV/vmlinuz"
	check "depmod ran (modules.dep.bin exists)" test -s "/lib/modules/$KV/modules.dep.bin"
	local ko
	ko=$(find "/lib/modules/$KV/kernel" -name '*.ko.zst' -print -quit)
	check "kmod reads the zstd modules ($(basename "$ko"))" \
		modinfo -k "$KV" -F vermagic "$(basename "$ko" .ko.zst)"
	check "the kernel's postinst pointed to the guide (no ESP here)" \
		grep -q 'To set up the EAC boot entry' "$log"

	# Nothing touches the boot setup
	check "/etc/fstab, /boot and /efi are unchanged" cmp -s "$WORK/before.boot" <(boot_state)
}

# --- Checks after removing ---------------------------------------------------

check_removed() {
	local p
	for p in "${PACKAGES[@]}"; do
		check "$p is no longer installed" bash -c "! portageq has_version / $p"
	done
	check "/lib/modules/$KV is gone" test ! -e "/lib/modules/$KV"

	snapshot > "$WORK/after.paths"
	local added removed
	added=$(LC_ALL=C comm -13 "$WORK/before.paths" "$WORK/after.paths")
	removed=$(LC_ALL=C comm -23 "$WORK/before.paths" "$WORK/after.paths")
	if [[ -z $added ]]; then pass "no leftover files"; else
		fail "leftover files after removal and depclean:"; printf "    %s\n" "${added//$'\n'/$'\n    '}"
	fi
	if [[ -z $removed ]]; then pass "no files of the base system went missing"; else
		fail "files of the base system went missing:"; printf "    %s\n" "${removed//$'\n'/$'\n    '}"
	fi
	check "world file, /etc/fstab, /boot and /efi are as before" cmp -s "$WORK/before.state" <(state)
}

# --- Install / check / remove / depclean / check, per variant ----------------

cycle() {
	local variant=$1 use log="$WORK/emerge-$1.log"
	[[ $variant == x86-64-v3 ]] && use=x86-64-v3 || use=-x86-64-v3
	echo "sys-kernel/cachyos-eac-kernel-bin $use" > /etc/portage/package.use/eac

	group "[$variant] Install"
	emerge --verbose "${PACKAGES[@]}" 2>&1 | tee "$log"
	endgroup

	group "[$variant] Check the installed packages"
	check_installed "$variant" "$log"
	endgroup

	group "[$variant] Remove"
	emerge --unmerge "${PACKAGES[@]}"
	endgroup

	group "[$variant] Depclean"
	emerge --depclean
	endgroup

	group "[$variant] Check for leftovers"
	check_removed
	endgroup
	rm -f /etc/portage/package.use/eac
}

tested=0
for variant in x86-64-v3 generic; do
	if on_mirror "$variant"; then
		cycle "$variant"
		tested=$((tested + 1))
	else
		echo "::notice::Kernel $KPV ($variant) is no longer on CachyOS's mirror; not testing that build"
	fi
done
[[ $tested -gt 0 ]] || fail "no build of kernel $KPV is on the mirror"

# --- USE=nvidia, resolved only -----------------------------------------------

# Installing NVIDIA drivers in CI isn't worth it; what matters is that emerge
# pulls in the right drivers and modules, or refuses when they're missing.
nvidia_case() {
	local driver=$1 open=$2 v3=$3 nv rc=0 out
	nv=$(sed -n "s/^NV_${driver}_VER=\"\(.*\)\"$/\1/p" "$OVERLAY"/x11-drivers/cachyos-eac-nvidia-bin/*"$KPV".ebuild)
	printf '%s\n' \
		"sys-kernel/cachyos-eac-kernel-bin nvidia $v3" \
		"x11-drivers/cachyos-eac-nvidia-bin $open $v3" > /etc/portage/package.use/eac
	echo "x11-drivers/nvidia-drivers ~amd64" > /etc/portage/package.accept_keywords/nvidia
	out=$(ACCEPT_LICENSE='*' emerge --pretend --verbose sys-kernel/cachyos-eac-kernel-bin 2>&1) || rc=$?
	echo "$out"
	rm -f /etc/portage/package.use/eac /etc/portage/package.accept_keywords/nvidia

	if compgen -G "$GENTOO/x11-drivers/nvidia-drivers/nvidia-drivers-$nv.ebuild*" >/dev/null; then
		check "USE=nvidia ($open): emerge resolves" test "$rc" -eq 0
		check "USE=nvidia ($open): pulls in nvidia-drivers-$nv" grep -q "x11-drivers/nvidia-drivers-$nv" <<<"$out"
		check "USE=nvidia ($open): pulls in cachyos-eac-nvidia-bin-$KPV" grep -q "x11-drivers/cachyos-eac-nvidia-bin-$KPV" <<<"$out"
		check "USE=nvidia ($open): the kernel is merged before its NVIDIA modules" \
			bash -c "grep -n -e 'sys-kernel/cachyos-eac-kernel-bin-' -e 'x11-drivers/cachyos-eac-nvidia-bin-' <<<\"\$1\" | head -n1 | grep -q cachyos-eac-kernel-bin" _ "$out"
	else
		check "USE=nvidia ($open): emerge refuses, Gentoo has no nvidia-drivers-$nv" test "$rc" -ne 0
		check "USE=nvidia ($open): the error names nvidia-drivers-$nv" grep -q "nvidia-drivers-$nv" <<<"$out"
	fi
}

group "USE=nvidia"
if on_mirror x86-64-v3; then v3=x86-64-v3; else v3=-x86-64-v3; fi
nvidia_case 580 -kernel-open "$v3"
nvidia_case OPEN kernel-open "$v3"
endgroup

rm -rf "$WORK"
if [[ $failures -gt 0 ]]; then
	echo "$failures check(s) failed"
	exit 1
fi
echo "All checks passed"
