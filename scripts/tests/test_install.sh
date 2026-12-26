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
# It also checks how emerge resolves USE=nvidia, without installing drivers,
# and runs every cachyos-eac command against a real FAT ESP (esp-* phases).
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
#   test_install.sh esp-prepare           the cachyos-eac commands against a
#   test_install.sh install VARIANT         FAT image mounted at /efi and a
#   test_install.sh esp-setup               stand-in efibootmgr (needs a
#   test_install.sh esp-commands            privileged container for the
#   test_install.sh esp-ebuilds             loop device)
#   test_install.sh esp-remove
#   test_install.sh remove; depclean; check-removed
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
# exist in one build. The x86-64-v3 file comes from the ebuild's V3_REPO:
# for a release CachyOS's x86-64-v3 repository skipped, that is the generic
# repository, USE=x86-64-v3 installs the generic build, and that gets tested.
# False only when the mirror answers that the file is gone (404/410). When it
# can't be checked (a timeout, a 5xx, any other error), the snippet exits 2 and
# the test stops with an error instead of skipping that build as gone.
on_mirror() {
	local rc=0
	python3 -I - "$OVERLAY/scripts/bump.py" "$KPV" "$1" \
		"$OVERLAY/sys-kernel/cachyos-eac-kernel-bin/cachyos-eac-kernel-bin-$KPV.ebuild" <<'EOF' || rc=$?
import importlib.util, sys
from pathlib import Path
try:
    spec = importlib.util.spec_from_file_location("bump", sys.argv[1])
    bump = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bump)
    v3_repo = bump.ebuild_v3_repo(Path(sys.argv[4]))
    urls = bump.upstream_urls("sys-kernel/cachyos-eac-kernel-bin", sys.argv[2], v3_repo)
    # [generic, x86-64-v3], or only [generic] when V3_REPO is the generic repository
    want = urls[-1] if sys.argv[3] == "x86-64-v3" else urls[0]
    has = bump.mirror_has(want)
except Exception as e:  # bump.MirrorError, or anything else that isn't an answer
    print(f"{type(e).__name__}: {e}", file=sys.stderr)
    sys.exit(2)
sys.exit(0 if has else 1)
EOF
	case $rc in
		0|1) return "$rc" ;;
		*)
			echo "::error::Could not check CachyOS's mirror for kernel $KPV ($1), exit status $rc; not treating that build as gone"
			exit 1
			;;
	esac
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

# base_upgrades: the installed packages that emerge would upgrade or downgrade
# while installing ours, e.g. the stage3's glibc after Gentoo masked it. The
# pretend run resolves like the install, with Gentoo's binary packages;
# --columns puts each package's name in its own field, without its version.
base_upgrades() {
	{ emerge --pretend --columns "${PACKAGES[@]}" 2>/dev/null || true; } |
		awk 'match($0, /^\[[^]]*\]/) { f = substr($0, 2, RLENGTH - 2)
			split(substr($0, RLENGTH + 1), rest, " ")
			if (f ~ /[UD]/ && f !~ /N/) print rest[1] }' | sed 's/:.*//' | sort -u | tr '\n' ' '
}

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
	# Every build prints its output to the job log, so a long compile shows
	# its progress instead of minutes of silence
	EMERGE_DEFAULT_OPTS="--color=n --quiet-build=n"
	CLEAN_DELAY=0
	EMERGE_WARNING_DELAY=0
	EOF
	echo "MAKEOPTS=\"-j$(nproc)\"" >> /etc/portage/make.conf

	# Fixtures for the esp-* phases, part of the baseline so they don't count
	# as leftovers: mkfs.vfat, a machine id, /efi, and stand-ins for
	# efibootmgr, systemctl and reboot (a container has no EFI variables and
	# no init). /usr/local/sbin comes before /sbin in PATH.
	emerge --noreplace sys-fs/dosfstools
	[[ -s /etc/machine-id ]] || od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > /etc/machine-id
	mkdir -p /efi /usr/local/sbin /usr/local/bin
	install -m755 "$OVERLAY/scripts/tests/fake-efibootmgr" /usr/local/sbin/efibootmgr
	printf '#!/bin/sh\necho "$*" >> %s/systemctl.log\n' "$STATE" > /usr/local/bin/systemctl
	chmod 755 /usr/local/bin/systemctl
	# shellcheck disable=SC2016 # $* belongs to the stand-in, not this script
	printf '#!/bin/sh\necho "reboot${*:+ $*}" >> %s/reboot.log\n' "$STATE" > /usr/local/sbin/reboot
	chmod 755 /usr/local/sbin/reboot

	# Upgrades of installed packages that installing ours would bring are part
	# of the baseline: removal and depclean don't undo them
	local upgrades
	upgrades=$(base_upgrades)
	if [[ -n ${upgrades// /} ]]; then
		echo "Upgrading before the baseline: $upgrades"
		# shellcheck disable=SC2086 # one argument per package
		emerge --oneshot --update $upgrades
	fi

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

# --- The cachyos-eac commands on a real FAT ESP ----------------------------

# The firmware's boot entries live in this file (scripts/tests/fake-efibootmgr)
export FAKE_EFI=$STATE/efivars
ESP=/efi
LOADER_ENTRY=$ESP/loader/entries/cachyos-eac.conf
SDBOOT_ESP=$ESP/EFI/cachyos-eac/systemd-bootx64.efi

esp_dir() { echo "$ESP/$(cat /etc/machine-id)/linux-cachyos-eac"; }
esp_listing() { (cd "$ESP" && find . -printf '%y %p\n' | LC_ALL=C sort); }
fw_entry() { efibootmgr | grep -F 'Easy Anti-Cheat (CachyOS kernel)' | sed -n 's/^Boot\([0-9A-F]\{4\}\).*/\1/p'; }

# A 256 MiB disk image with one EFI system partition, attached to a loop
# device so that findmnt, lsblk and /sys/class/block look like a real disk
phase_esp_prepare() {
	local img=$STATE/esp.img loop part
	truncate -s 256M "$img"
	echo 'label: gpt
type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B' | sfdisk --quiet "$img"
	loop=$(losetup --find --show --partscan "$img")
	part=${loop}p1
	# Without udev, the partition's device node may be missing
	if [[ ! -b $part ]]; then
		local dev
		dev=$(cat "/sys/class/block/${part##*/}/dev")
		mknod "$part" b "${dev%%:*}" "${dev##*:}"
	fi
	mkfs.vfat -F 32 -n ESP "$part" >/dev/null
	mount "$part" "$ESP"
	mkdir -p "$ESP/EFI/BOOT" "$ESP/EFI/gentoo"
	: > "$ESP/EFI/gentoo/grubx64.efi"
	echo "$loop" > "$STATE/esp.loop"
	esp_listing > "$STATE/esp.before"
	# The normal boot entry that is already there
	printf 'BootCurrent: 0000\nBootOrder: 0000\nBoot0000* Gentoo\tHD(1)/File(\\EFI\\gentoo\\grubx64.efi)\n' > "$FAKE_EFI"
	cp "$FAKE_EFI" "$STATE/efivars.before"
	findmnt "$ESP"
	efibootmgr
}

check_entry() { # check_entry KV: the loader entry and ESP files for KV
	local kv=$1 dir rel opts o
	dir=$(esp_dir); rel=${dir#"$ESP"}
	t_check "loader entry boots $kv" grep -qx "version $kv" "$LOADER_ENTRY"
	t_check "loader entry points to $rel/vmlinuz and $rel/initramfs" \
		bash -c "grep -qx 'linux   $rel/vmlinuz' '$LOADER_ENTRY' && grep -qx 'initrd  $rel/initramfs' '$LOADER_ENTRY'"
	opts=$(sed -n 's/^options //p' "$LOADER_ENTRY")
	t_check "loader entry keeps root=" grep -q '\broot=' <<<"$opts"
	t_check "loader entry drops BOOT_IMAGE and initrd" bash -c "! grep -qE '(^| )(BOOT_IMAGE|initrd)=' <<<\"\$1\"" _ "$opts"
	for o in lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 module.sig_enforce=1; do
		t_check "loader entry has $o" grep -qw -- "$o" <<<"$opts"
	done
	t_check "kernel on the ESP is identical to /lib/modules/$kv/vmlinuz" cmp -s "/lib/modules/$kv/vmlinuz" "$dir/vmlinuz"
	t_check "initramfs on the ESP is not empty" test -s "$dir/initramfs"
	# A unified kernel image (an EFI program, starting with "MZ") in its place
	# made the EAC kernel panic (issue #1)
	t_check "initramfs on the ESP is not an EFI program (unified kernel image)" \
		test "$(head -c2 "$dir/initramfs")" != MZ
	t_check "initramfs on the ESP has the modules of $kv" \
		bash -c "lsinitrd '$dir/initramfs' 2>/dev/null | grep -q '/modules/$kv/'"
	t_check "systemd-boot on the ESP is identical to the signed one" cmp -s /usr/lib/cachyos-eac/systemd-bootx64.efi.signed "$SDBOOT_ESP"
	t_check "entry-version prints $kv" test "$(cachyos-eac entry-version)" = "$kv"
}

phase_esp_setup() {
	local rc num out
	rc=0; cachyos-eac is-set-up || rc=$?
	t_check "is-set-up says not set up (1) before setup" test "$rc" -eq 1

	cachyos-eac setup
	check_entry "$KV"
	num=$(fw_entry)
	t_check "setup created one firmware boot entry" test "$(wc -w <<<"$num")" -eq 1
	t_check "the firmware entry starts \\EFI\\cachyos-eac\\systemd-bootx64.efi on the ESP partition" \
		grep -qF "Boot$num* Easy Anti-Cheat (CachyOS kernel)	HD($(cat "$STATE/esp.loop"),1)/File(\\EFI\\cachyos-eac\\systemd-bootx64.efi)" "$FAKE_EFI"
	t_check "the firmware entry is last in BootOrder, after the normal entry" \
		grep -qx "BootOrder: 0000,$num" "$FAKE_EFI"
	t_check "the normal boot entry is kept" grep -q '^Boot0000\* Gentoo' "$FAKE_EFI"
	rc=0; cachyos-eac is-set-up || rc=$?
	t_check "is-set-up says set up (0)" test "$rc" -eq 0

	cachyos-eac setup >/dev/null
	t_check "running setup again creates no second firmware entry" test "$(fw_entry)" = "$num"
	t_check "running setup again keeps BootOrder" grep -qx "BootOrder: 0000,$num" "$FAKE_EFI"

	# status, as far as it goes without firmware: the ESP part must pass, and
	# it must stop at "not running the EAC kernel"
	rc=0; out=$(cachyos-eac status 2>&1) || rc=$?
	echo "$out"
	t_check "status: systemd-boot on the ESP has the CachyOS signature only" \
		grep -qF "[ OK ] $SDBOOT_ESP: CachyOS signature only" <<<"$out"
	t_check "status: the kernel on the ESP has the CachyOS signature only" \
		grep -qF "[ OK ] $(esp_dir)/vmlinuz: CachyOS signature only" <<<"$out"
	t_check "status: the EAC entry boots $KV" grep -qF "[ OK ] The EAC entry boots $KV" <<<"$out"
	t_check "status: reports that the EAC kernel isn't running" grep -qF 'Not running the EAC kernel' <<<"$out"
	t_check "status: fails without Secure Boot (exit 1)" test "$rc" -eq 1
	finish
}

phase_esp_commands() {
	local num rc out
	num=$(fw_entry)

	# boot: sets BootNext and reboots (systemctl is a stand-in)
	: > "$STATE/systemctl.log"
	cachyos-eac boot
	t_check "boot sets BootNext to the EAC entry" grep -qx "BootNext: $num" "$FAKE_EFI"
	t_check "boot reboots" grep -qx reboot "$STATE/systemctl.log"
	sed -i '/^BootNext:/d' "$FAKE_EFI"

	# USE=-systemd (OpenRC, like this container): boot reboots with reboot(8)
	echo 'app-admin/cachyos-eac-tools -systemd' > /etc/portage/package.use/eac-tools
	emerge --oneshot app-admin/cachyos-eac-tools
	: > "$STATE/systemctl.log"; : > "$STATE/reboot.log"
	# The container is privileged: never let it reach the real reboot
	if [[ $(command -v reboot) != /usr/local/sbin/reboot ]]; then
		t_fail "USE=-systemd: reboot is $(command -v reboot), not the stand-in; not running boot"
		return
	fi
	cachyos-eac boot
	t_check "USE=-systemd: boot sets BootNext to the EAC entry" grep -qx "BootNext: $num" "$FAKE_EFI"
	t_check "USE=-systemd: boot reboots with reboot(8)" grep -qx reboot "$STATE/reboot.log"
	t_check "USE=-systemd: boot doesn't call systemctl" test ! -s "$STATE/systemctl.log"
	sed -i '/^BootNext:/d' "$FAKE_EFI"
	# Back to the default USE for the remaining steps
	rm -f /etc/portage/package.use/eac-tools
	emerge --oneshot app-admin/cachyos-eac-tools
	t_check "USE=systemd again: the tool reboots with systemctl" grep -qx 'REBOOT=(systemctl reboot)' /usr/sbin/cachyos-eac

	# sync-loader replaces a changed copy
	echo x >> "$SDBOOT_ESP"
	cachyos-eac sync-loader
	t_check "sync-loader restores the signed systemd-boot" cmp -s /usr/lib/cachyos-eac/systemd-bootx64.efi.signed "$SDBOOT_ESP"

	# sync without a version uses the newest installed kernel
	echo x >> "$(esp_dir)/vmlinuz"
	cachyos-eac sync
	check_entry "$KV"

	# uefi="yes" in dracut's settings (issue #1): sync still writes a plain
	# initramfs. The drop-in and, if this created it, its folder are removed
	# again, so nothing is left for the leftover check.
	local confd=/etc/dracut.conf.d made_confd=0
	[[ -d $confd ]] || { mkdir -p "$confd"; made_confd=1; }
	echo 'uefi="yes"' > "$confd/99-eac-install-test-uefi.conf"
	rc=0; cachyos-eac sync || rc=$?
	rm -f "$confd/99-eac-install-test-uefi.conf"
	[[ $made_confd -eq 0 ]] || rmdir "$confd"
	t_check "sync with uefi=\"yes\" in dracut.conf.d succeeds" test "$rc" -eq 0
	check_entry "$KV"

	# sync refuses a kernel that isn't installed and changes nothing
	cp "$LOADER_ENTRY" "$STATE/entry.saved"
	rc=0; out=$(cachyos-eac sync 1.0.0-1-cachyos-eac 2>&1) || rc=$?
	t_check "sync refuses a kernel that isn't installed" test "$rc" -ne 0
	t_check "sync says why: $out" grep -q 'is not installed' <<<"$out"
	t_check "the loader entry is unchanged" cmp -s "$STATE/entry.saved" "$LOADER_ENTRY"

	# sync and sync-loader refuse files without the CachyOS signature
	# cp -p keeps the mtime Portage recorded, so the file is still removed on unmerge
	cp -p /usr/lib/cachyos-eac/systemd-bootx64.efi.signed "$STATE/sdboot.saved"
	sbattach --remove /usr/lib/cachyos-eac/systemd-bootx64.efi.signed >/dev/null
	cp "$SDBOOT_ESP" "$STATE/sdboot-esp.saved"
	rc=0; out=$(cachyos-eac sync-loader 2>&1) || rc=$?
	cp -p "$STATE/sdboot.saved" /usr/lib/cachyos-eac/systemd-bootx64.efi.signed
	t_check "sync-loader refuses an unsigned systemd-boot" test "$rc" -ne 0
	t_check "the systemd-boot on the ESP is unchanged" cmp -s "$STATE/sdboot-esp.saved" "$SDBOOT_ESP"
	t_check "the installed systemd-boot is restored" \
		cmp -s <(tar --zstd -xOf "$(distfile "systemd-boot-cachyos-signed-bin-$(newest_pv sys-boot/systemd-boot-cachyos-signed-bin).tar.zst")" usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed) \
		/usr/lib/cachyos-eac/systemd-bootx64.efi.signed
	finish
}

# What the ebuilds do on their own once the entry exists
phase_esp_ebuilds() {
	local log=$STATE/ebuilds.log rc out

	# Reinstalling the kernel re-syncs the entry, and neither warns nor
	# deletes the kernel's files. The copies on the ESP are changed first, so
	# check_entry passing shows the package's own postinst re-synced them,
	# whatever emerge prints.
	echo x >> "$(esp_dir)/vmlinuz"
	emerge --oneshot sys-kernel/cachyos-eac-kernel-bin 2>&1 | tee "$log"
	check_entry "$KV"
	t_check "kernel reinstall: no removal warning" bash -c "! grep -q 'which is being removed' '$log'"
	t_check "kernel reinstall: /lib/modules/$KV is kept" test -f "/lib/modules/$KV/vmlinuz"

	# Reinstalling systemd-boot updates its copy on the ESP
	echo x >> "$SDBOOT_ESP"
	emerge --oneshot sys-boot/systemd-boot-cachyos-signed-bin 2>&1 | tee "$log"
	t_check "systemd-boot reinstall: the ESP copy is the signed one" cmp -s /usr/lib/cachyos-eac/systemd-bootx64.efi.signed "$SDBOOT_ESP"

	# With the ESP not mounted, everything warns instead of failing
	umount "$ESP"
	rc=0; cachyos-eac is-set-up || rc=$?
	t_check "ESP not mounted: is-set-up says 2" test "$rc" -eq 2
	emerge --oneshot sys-kernel/cachyos-eac-kernel-bin 2>&1 | tee "$log"
	t_check "ESP not mounted: kernel reinstall warns that the entry wasn't updated" grep -q 'its ESP is not mounted' "$log"
	emerge --oneshot sys-boot/systemd-boot-cachyos-signed-bin 2>&1 | tee "$log"
	t_check "ESP not mounted: systemd-boot reinstall warns" grep -q 'systemd-boot on it was not updated' "$log"
	t_check "ESP not mounted: nothing was written to the empty /efi" test -z "$(ls -A "$ESP")"
	mount "$(cat "$STATE/esp.loop")p1" "$ESP"

	# Removing the kernel the entry boots warns, and status then reports it
	emerge --unmerge sys-kernel/cachyos-eac-kernel-bin 2>&1 | tee "$log"
	t_check "kernel removal: prerm warns that the entry boots it" grep -q "The EAC boot entry boots $KV, which is being removed" "$log"
	t_check "kernel removal: /lib/modules/$KV is deleted" test ! -e "/lib/modules/$KV"
	rc=0; out=$(cachyos-eac status 2>&1) || rc=$?
	t_check "status: the entry boots a kernel that is no longer installed" grep -qF "[FAIL] The EAC entry boots $KV, which is no longer installed" <<<"$out"

	# Installing it again repairs the entry
	emerge sys-kernel/cachyos-eac-kernel-bin 2>&1 | tee "$log"
	check_entry "$KV"
	finish
}

phase_esp_remove() {
	cachyos-eac remove
	t_check "remove: the ESP is back to what it was before setup" cmp -s "$STATE/esp.before" <(esp_listing)
	diff "$STATE/esp.before" <(esp_listing) || true
	t_check "remove: the firmware entries are back to what they were" cmp -s "$STATE/efivars.before" "$FAKE_EFI"
	local rc=0; cachyos-eac is-set-up || rc=$?
	t_check "remove: is-set-up says not set up (1)" test "$rc" -eq 1
	umount "$ESP"
	losetup --detach "$(cat "$STATE/esp.loop")"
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

	echo "=== cachyos-eac commands"
	variant=x86-64-v3
	on_mirror "$variant" || variant=generic
	phase_esp_prepare
	phase_install "$variant"
	( phase_esp_setup ) || failures=$((failures + 1))
	( phase_esp_commands ) || failures=$((failures + 1))
	( phase_esp_ebuilds ) || failures=$((failures + 1))
	( phase_esp_remove ) || failures=$((failures + 1))
	phase_remove
	phase_depclean
	( phase_check_removed ) || failures=$((failures + 1))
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
	esp-prepare) phase_esp_prepare ;;
	esp-setup) phase_esp_setup ;;
	esp-commands) phase_esp_commands ;;
	esp-ebuilds) phase_esp_ebuilds ;;
	esp-remove) phase_esp_remove ;;
	all) phase_all ;;
	*) sed -n '2,/^set -e/p' "$0" | sed '$d'; exit 2 ;;
esac
