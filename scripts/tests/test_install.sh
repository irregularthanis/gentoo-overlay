#!/usr/bin/env bash
# Install test for the overlay's packages. Runs as root on a Gentoo system
# that can be thrown away: the CI job runs it in the gentoo/stage3 container,
# one phase per step. For each kernel build (x86-64-v3 and generic) whose
# files are on CachyOS's mirror:
#
#   install          install the four packages the way the guide does
#   check-installed  check what they installed
#   remove           emerge --unmerge them
#   depclean         emerge --depclean
#   check-removed    check that the system is back to what it was before
#
# It also checks how emerge resolves USE=nvidia, without installing drivers.
#
# Usage:
#   test_install.sh setup                 Portage settings, baseline snapshot,
#                                         prints which builds can be tested
#   test_install.sh install VARIANT       VARIANT: x86-64-v3 or generic
#   test_install.sh check-installed VARIANT
#   test_install.sh remove
#   test_install.sh depclean
#   test_install.sh check-removed
#   test_install.sh nvidia
#   test_install.sh all                   everything above, in order
#
# OVERLAY is the overlay checkout (default: the repository this script is in).
set -euo pipefail

OVERLAY=${OVERLAY:-$(cd "$(dirname "$0")/../.." && pwd)}
GENTOO=/var/db/repos/gentoo
STATE=/var/tmp/eac-install-test
PACKAGES=(
	app-crypt/cachyos-eac-signing-key
	sys-boot/systemd-boot-cachyos-signed-bin
	app-admin/cachyos-eac-tools
	sys-kernel/cachyos-eac-kernel-bin
)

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

newest_pv() { # newest_pv CATEGORY/PACKAGE
	local pn=${1#*/}
	find "$OVERLAY/$1" -maxdepth 1 -name "$pn-*.ebuild" -printf '%f\n' |
		sed -e "s/^$pn-//" -e 's/\.ebuild$//' | sort -V | tail -n1
}

KPV=$(newest_pv sys-kernel/cachyos-eac-kernel-bin)
KV="${KPV%_p*}-${KPV##*_p}-cachyos-eac"

# on_mirror VARIANT: true when every file of the newest kernel for VARIANT is
# on CachyOS's mirror. CachyOS deletes old files, so an older version may only
# exist in one build.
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

# Every path on the root filesystem, except places that change on their own:
# caches, logs, temporary files, the Portage settings and repositories, and
# the news and set files emerge keeps. /var/db/pkg is included, so a package
# that wasn't removed shows up too. Mounts (the checkout, the runner's tools)
# are other filesystems and skipped by -xdev.
snapshot() {
	find / -xdev \( \
		-path /proc -o -path /sys -o -path /dev -o -path /run -o \
		-path /tmp -o -path /var/tmp -o -path /var/cache -o -path /var/log -o \
		-path /var/db/repos -o -path /etc/portage -o -path /root -o \
		-path /var/lib/gentoo/news -o -path /var/lib/portage/world_sets \
	\) -prune -o -printf '%y %p\n' | LC_ALL=C sort
}

# Differences that come from Gentoo's own packages, not this overlay's
#   /etc/{group,gshadow,passwd,shadow}-  backups written when a dependency
#                                        (acct-user/tss) adds its user
#   /usr/src                             empty in stage3; removed with the
#                                        dependency that also lists it
KNOWN_ADDED='^f /etc/(group|gshadow|passwd|shadow)-$'
KNOWN_REMOVED='^d /usr/src$'

# The boot setup, which the packages must never touch
boot_state() {
	{
		sha256sum /etc/fstab 2>/dev/null || true
		find /boot /efi -printf '%y %p %s\n' 2>/dev/null || true
	} | LC_ALL=C sort
}

# --- Phases ------------------------------------------------------------------

phase_setup() {
	mkdir -p /etc/portage/repos.conf /etc/portage/package.accept_keywords /etc/portage/package.use "$STATE"
	cat > /etc/portage/repos.conf/irregularthanis.conf <<-EOF
	[irregularthanis]
	location = $OVERLAY
	EOF
	echo '*/*::irregularthanis ~amd64' > /etc/portage/package.accept_keywords/irregularthanis
	cat >> /etc/portage/make.conf <<-'EOF'
	# Containers can't use Portage's sandboxes. Dependencies come prebuilt from
	# Gentoo's binary package server.
	FEATURES="${FEATURES} -sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox getbinpkg"
	EMERGE_DEFAULT_OPTS="--color=n --quiet-build=y"
	CLEAN_DELAY=0
	EMERGE_WARNING_DELAY=0
	EOF
	echo "MAKEOPTS=\"-j$(nproc)\"" >> /etc/portage/make.conf

	# Anything depclean would remove anyway isn't part of the baseline
	emerge --depclean
	snapshot > "$STATE/before.paths"
	boot_state > "$STATE/before.boot"
	sha256sum /var/lib/portage/world > "$STATE/before.world" 2>/dev/null || : > "$STATE/before.world"
	echo "Baseline: $(wc -l < "$STATE/before.paths") paths"

	echo "Kernel under test: $KPV ($KV)"
	local variant ok
	for variant in x86-64-v3 generic; do
		ok=false
		if on_mirror "$variant"; then ok=true; else
			echo "::notice::Kernel $KPV ($variant) is no longer on CachyOS's mirror; not testing that build"
		fi
		echo "$variant: $ok"
		if [[ -n ${GITHUB_OUTPUT:-} ]]; then echo "${variant//-/_}=$ok" >> "$GITHUB_OUTPUT"; fi
	done
}

phase_install() {
	local variant=$1 use
	[[ $variant == x86-64-v3 ]] && use=x86-64-v3 || use=-x86-64-v3
	echo "sys-kernel/cachyos-eac-kernel-bin $use" > /etc/portage/package.use/eac
	emerge --verbose "${PACKAGES[@]}" 2>&1 | tee "$STATE/install.log"
}

distfile() { # distfile NAME: path of a downloaded package file
	[[ -f /var/cache/distfiles/$1 ]] || { echo "no distfile $1" >&2; return 1; }
	echo "/var/cache/distfiles/$1"
}

# The tool's own signature check, in a subshell so that the tool's functions
# don't replace this script's
tool_signed() {
	(
		# shellcheck disable=SC1090
		source <(sed -e 's#^CONF=.*#CONF=/nonexistent#' -e '/^case \${1:-} in/,$d' /usr/sbin/cachyos-eac)
		signed_by_ca "$1"
	)
}

depmod_output=(modules.alias modules.alias.bin modules.builtin.alias.bin modules.builtin.bin
	modules.dep modules.dep.bin modules.devname modules.softdep modules.symbols
	modules.symbols.bin modules.weakdep)

phase_check_installed() {
	local variant=$1 p d rc ko

	for p in "${PACKAGES[@]}"; do
		t_check "$p is installed" portageq has_version / "$p"
	done

	# cachyos-eac-tools
	t_check "cachyos-eac is installed and executable" test -x /usr/sbin/cachyos-eac
	t_check "/etc/cachyos-eac.conf has only comments" \
		bash -c '! grep -vE "^[[:space:]]*(#|$)" /etc/cachyos-eac.conf'
	rc=0; cachyos-eac is-set-up || rc=$?
	t_check "cachyos-eac is-set-up says not set up (1) without an ESP" test "$rc" -eq 1

	# cachyos-eac-signing-key
	local crt=/usr/share/cachyos-eac/cachyos-eac-ca.crt der=/usr/share/cachyos-eac/cachyos-eac-ca.der fpr
	fpr=$(sed -n 's/^CA_FPR="\(.*\)"$/\1/p' "$OVERLAY"/app-crypt/cachyos-eac-signing-key/*.ebuild | tail -n1)
	t_check "CA certificate fingerprint is the pinned one" \
		test "$(openssl x509 -in "$crt" -noout -fingerprint -sha256 | cut -d= -f2)" = "$fpr"
	t_check "DER copy is the same certificate" cmp -s <(openssl x509 -in "$crt" -outform DER) "$der"
	t_check "sbctl custom db copy is identical" cmp -s "$der" /var/lib/sbctl/keys/custom/db/cachyos-eac-ca.der

	# systemd-boot-cachyos-signed-bin
	local efi=/usr/lib/cachyos-eac/systemd-bootx64.efi.signed
	d=$(distfile "systemd-boot-cachyos-signed-bin-$(newest_pv sys-boot/systemd-boot-cachyos-signed-bin).tar.zst")
	t_check "systemd-boot is byte-identical to CachyOS's file" \
		cmp -s <(tar --zstd -xOf "$d" usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed) "$efi"
	t_check "systemd-boot carries only the CachyOS EAC CA signature" tool_signed "$efi"

	# cachyos-eac-kernel-bin
	if [[ $variant == x86-64-v3 ]]; then
		d=$(distfile "cachyos-eac-kernel-bin-$KPV-x86-64-v3.tar.zst")
	else
		d=$(distfile "cachyos-eac-kernel-bin-$KPV-x86-64.tar.zst")
	fi
	rm -rf "$STATE/kernel"; mkdir -p "$STATE/kernel"
	tar --zstd -xf "$d" -C "$STATE/kernel" "usr/lib/modules/$KV"
	local excludes=() f
	for f in "${depmod_output[@]}"; do excludes+=(-x "$f"); done
	t_check "kernel files are byte-identical to CachyOS's package (except depmod output)" \
		diff -r --no-dereference "${excludes[@]}" "$STATE/kernel/usr/lib/modules/$KV" "/lib/modules/$KV"
	rm -rf "$STATE/kernel"
	t_check "kernel carries only the CachyOS EAC CA signature" tool_signed "/lib/modules/$KV/vmlinuz"
	t_check "depmod ran (modules.dep.bin exists)" test -s "/lib/modules/$KV/modules.dep.bin"
	ko=$(find "/lib/modules/$KV/kernel" -name '*.ko.zst' -print -quit)
	t_check "kmod reads the zstd modules ($(basename "$ko"))" \
		modinfo -k "$KV" -F vermagic "$(basename "$ko" .ko.zst)"
	t_check "the kernel's postinst pointed to the guide (no ESP here)" \
		grep -q 'To set up the EAC boot entry' "$STATE/install.log"

	# Nothing touches the boot setup
	t_check "/etc/fstab, /boot and /efi are unchanged" cmp -s "$STATE/before.boot" <(boot_state)
	finish
}

phase_remove() {
	emerge --unmerge "${PACKAGES[@]}"
	rm -f /etc/portage/package.use/eac
}

phase_depclean() {
	emerge --depclean
}

phase_check_removed() {
	local p added removed
	for p in "${PACKAGES[@]}"; do
		t_check "$p is no longer installed" bash -c "! portageq has_version / $p"
	done
	t_check "/lib/modules/$KV is gone" test ! -e "/lib/modules/$KV"

	snapshot > "$STATE/after.paths"
	added=$(LC_ALL=C comm -13 "$STATE/before.paths" "$STATE/after.paths" | grep -vE "$KNOWN_ADDED" || true)
	removed=$(LC_ALL=C comm -23 "$STATE/before.paths" "$STATE/after.paths" | grep -vE "$KNOWN_REMOVED" || true)
	if [[ -z $added ]]; then t_pass "no leftover files"; else
		t_fail "leftover files after removal and depclean ($(wc -l <<<"$added")):"
		printf '    %s\n' "${added//$'\n'/$'\n    '}" | head -n 50
	fi
	if [[ -z $removed ]]; then t_pass "no files of the base system went missing"; else
		t_fail "files of the base system went missing ($(wc -l <<<"$removed")):"
		printf '    %s\n' "${removed//$'\n'/$'\n    '}" | head -n 50
	fi
	t_check "world file is as before" \
		cmp -s "$STATE/before.world" <(sha256sum /var/lib/portage/world 2>/dev/null || true)
	t_check "/etc/fstab, /boot and /efi are as before" cmp -s "$STATE/before.boot" <(boot_state)
	finish
}

# Installing NVIDIA drivers in CI isn't worth it; what matters is that emerge
# pulls in the right drivers and modules, or refuses when they're missing.
nvidia_case() {
	local driver=$1 open=$2 v3=$3 nv rc=0 out
	nv=$(sed -n "s/^NV_${driver}_VER=\"\(.*\)\"$/\1/p" "$OVERLAY"/x11-drivers/cachyos-eac-nvidia-bin/*"-$KPV.ebuild")
	printf '%s\n' \
		"sys-kernel/cachyos-eac-kernel-bin nvidia $v3" \
		"x11-drivers/cachyos-eac-nvidia-bin $open $v3" > /etc/portage/package.use/eac
	echo "x11-drivers/nvidia-drivers ~amd64" > /etc/portage/package.accept_keywords/nvidia
	out=$(ACCEPT_LICENSE='*' emerge --pretend --verbose sys-kernel/cachyos-eac-kernel-bin 2>&1) || rc=$?
	echo "$out"
	rm -f /etc/portage/package.use/eac /etc/portage/package.accept_keywords/nvidia

	if compgen -G "$GENTOO/x11-drivers/nvidia-drivers/nvidia-drivers-$nv.ebuild" >/dev/null; then
		t_check "USE=nvidia ($open): emerge resolves" test "$rc" -eq 0
		t_check "USE=nvidia ($open): pulls in nvidia-drivers-$nv" grep -q "x11-drivers/nvidia-drivers-$nv" <<<"$out"
		t_check "USE=nvidia ($open): pulls in cachyos-eac-nvidia-bin-$KPV" grep -q "x11-drivers/cachyos-eac-nvidia-bin-$KPV" <<<"$out"
		t_check "USE=nvidia ($open): the kernel is merged before its NVIDIA modules" \
			bash -c "grep -e 'sys-kernel/cachyos-eac-kernel-bin-' -e 'x11-drivers/cachyos-eac-nvidia-bin-' <<<\"\$1\" | head -n1 | grep -q cachyos-eac-kernel-bin" _ "$out"
	else
		t_check "USE=nvidia ($open): emerge refuses, Gentoo has no nvidia-drivers-$nv" test "$rc" -ne 0
		t_check "USE=nvidia ($open): the error names nvidia-drivers-$nv" grep -q "nvidia-drivers-$nv" <<<"$out"
	fi
}

phase_nvidia() {
	local v3=-x86-64-v3
	if on_mirror x86-64-v3; then v3=x86-64-v3; fi
	nvidia_case 580 -kernel-open "$v3"
	nvidia_case OPEN kernel-open "$v3"
	finish
}

phase_all() {
	phase_setup
	local variant
	for variant in x86-64-v3 generic; do
		on_mirror "$variant" || continue
		echo "=== $variant"
		phase_install "$variant"
		( phase_check_installed "$variant" ) || failures=$((failures + 1))
		phase_remove
		phase_depclean
		( phase_check_removed ) || failures=$((failures + 1))
	done
	( phase_nvidia ) || failures=$((failures + 1))
	finish
}

case ${1:-} in
	setup) phase_setup ;;
	install) phase_install "${2:?variant}" ;;
	check-installed) phase_check_installed "${2:?variant}" ;;
	remove) phase_remove ;;
	depclean) phase_depclean ;;
	check-removed) phase_check_removed ;;
	nvidia) phase_nvidia ;;
	all) phase_all ;;
	*) sed -n '2,/^set -e/p' "$0" | sed '$d'; exit 2 ;;
esac
