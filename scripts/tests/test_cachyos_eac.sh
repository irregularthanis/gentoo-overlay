#!/usr/bin/env bash
# CMDLINE, KERNEL_DIR, CA and MODULES_DIR are read by the tool's functions,
# and the stubs in sync_in_fake are called by them
# shellcheck disable=SC2034,SC2317,SC2329
# Tests for app-admin/cachyos-eac-tools/files/cachyos-eac.
#
# Loads the tool's functions without running a command, then checks the
# command line filtering, KERNEL_DIR validation and the signature check.
# The signature tests use CachyOS's real signed systemd-boot and CA from the
# mirror, plus throwaway test certificates for the cases that must fail.
#
# Needs: bash, openssl, sbsigntools (sbsign, sbverify, sbattach), curl, tar
# with zstd, python3. Run: scripts/tests/test_cachyos_eac.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOL=$ROOT/app-admin/cachyos-eac-tools/files/cachyos-eac
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

passed=0 failed=0
ok()   { echo "ok   $*"; passed=$((passed + 1)); }
nok()  { echo "FAIL $*"; failed=$((failed + 1)); }
expect_eq() { # name expected actual
	if [[ $2 == "$3" ]]; then ok "$1"; else nok "$1"; echo "     expected: $2"; echo "     actual:   $3"; fi
}
expect_fail() { # name command...: any non-zero exit
	local name=$1; shift
	( "$@" ) >/dev/null 2>&1; local rc=$?
	if [[ $rc -ne 0 ]]; then ok "$name"; else nok "$name (exit 0, wanted a failure)"; fi
}
expect_rc() { # name expected-rc command...
	local name=$1 want=$2; shift 2
	( "$@" ) >/dev/null 2>&1; local rc=$?   # subshell: the tool's die() exits
	if [[ $rc -eq $want ]]; then ok "$name"; else nok "$name (exit $rc, wanted $want)"; fi
}

# Load the functions: drop the command dispatch at the end, and never read
# the host's /etc/cachyos-eac.conf.
# shellcheck source=/dev/null
source <(sed -e 's#^CONF=.*#CONF=/nonexistent#' -e '/^case \${1:-} in/,$d' "$TOOL")
set +e  # the tool sets -e; the tests check exit codes themselves

# Never let the tool under test power off the machine running the tests, even
# a version that ignores REBOOT (0.10 called "systemctl reboot" directly, and
# a desktop session may reboot without a password). Functions take precedence
# over commands, so these catch every call by name. efibootmgr is replaced
# with the stand-in wherever a test needs it.
REBOOT_LOG=$WORK/reboot.log
systemctl() { echo "systemctl $*" >> "$REBOOT_LOG"; echo "test: blocked systemctl $*" >&2; return 99; }
reboot() { echo "reboot $*" >> "$REBOOT_LOG"; echo "test: blocked reboot $*" >&2; return 99; }
shutdown() { echo "shutdown $*" >> "$REBOOT_LOG"; echo "test: blocked shutdown $*" >&2; return 99; }
poweroff() { echo "poweroff $*" >> "$REBOOT_LOG"; echo "test: blocked poweroff $*" >&2; return 99; }
halt() { echo "halt $*" >> "$REBOOT_LOG"; echo "test: blocked halt $*" >&2; return 99; }
loginctl() { echo "loginctl $*" >> "$REBOOT_LOG"; echo "test: blocked loginctl $*" >&2; return 99; }
efibootmgr() { echo "test: blocked the real efibootmgr $*" >&2; return 99; }

# --- eac_cmdline ---------------------------------------------------------

EAC="lockdown=integrity lsm=landlock,lockdown,yama,integrity,bpf iommu.passthrough=0 intel_iommu=on module.sig_enforce=1 sysctl.kernel.kexec_load_disabled=1"

CMDLINE="BOOT_IMAGE=/kernel-7.3.3 root=UUID=abc ro quiet"
expect_eq "cmdline: keeps root and user options, appends EAC options" \
	"root=UUID=abc ro quiet $EAC" "$(eac_cmdline)"

CMDLINE="root=/dev/nvme0n1p7 lockdown=none lsm=selinux security=selinux iommu=pt iommu.passthrough=1 amd_iommu=off intel_iommu=off module.sig_enforce=0 sysctl.kernel.kexec_load_disabled=0 initrd=/x splash"
expect_eq "cmdline: drops every option that conflicts with EAC" \
	"root=/dev/nvme0n1p7 splash $EAC" "$(eac_cmdline)"

CMDLINE="root=UUID=abc lockdown_extra=1 iommu_dma=strict"
expect_eq "cmdline: only drops exact option names" \
	"root=UUID=abc lockdown_extra=1 iommu_dma=strict $EAC" "$(eac_cmdline)"

CMDLINE="quiet ro"
expect_rc "cmdline: refuses a command line without root=" 1 eac_cmdline
CMDLINE=""

# --- entry_dir -----------------------------------------------------------

machine_id() { echo 0123456789abcdef0123456789abcdef; }
KERNEL_DIR=""
expect_eq "entry_dir: default is <machine-id>/linux-cachyos-eac" \
	"/boot/0123456789abcdef0123456789abcdef/linux-cachyos-eac" "$(entry_dir /boot)"
for d in cachyos-eac /cachyos-eac cachyos-eac/ EFI/eac; do
	KERNEL_DIR=$d
	want=${d#/}; want=${want%/}
	expect_eq "entry_dir: accepts KERNEL_DIR=$d" "/efi/$want" "$(entry_dir /efi)"
done
for d in . / .. ../x a/../b a/./b ./a; do
	KERNEL_DIR=$d
	expect_rc "entry_dir: rejects KERNEL_DIR=$d" 1 entry_dir /efi
done
KERNEL_DIR=""

# --- entry_kv, has_nvidia, nvidia_guard ----------------------------------

FAKE=$WORK/fake
mkdir -p "$FAKE/esp/loader/entries" "$FAKE/modules"
MODULES_DIR=$FAKE/modules
mkkernel() { # version [nvidia]
	mkdir -p "$MODULES_DIR/$1"; : > "$MODULES_DIR/$1/vmlinuz"
	if [[ ${2:-} == nvidia ]]; then mkdir -p "$MODULES_DIR/$1/extramodules"; : > "$MODULES_DIR/$1/extramodules/nvidia.ko.zst"; fi
}
mkkernel 7.3.7-2-cachyos-eac nvidia
mkkernel 7.3.7-3-cachyos-eac
mkkernel 7.3.8-1-cachyos-eac nvidia

printf 'title   x\nversion 7.3.7-2-cachyos-eac\nlinux   /a/vmlinuz\n' > "$FAKE/esp/loader/entries/cachyos-eac.conf"
expect_eq "entry_kv: reads the version line of the loader entry" "7.3.7-2-cachyos-eac" "$(entry_kv "$FAKE/esp")"
printf 'title   x\nversion\t 7.3.7-3-cachyos-eac\n' > "$FAKE/esp/loader/entries/cachyos-eac.conf"
expect_eq "entry_kv: accepts tabs and several spaces" "7.3.7-3-cachyos-eac" "$(entry_kv "$FAKE/esp")"
printf 'title   x\n' > "$FAKE/esp/loader/entries/cachyos-eac.conf"
expect_fail "entry_kv: fails without a version line" entry_kv "$FAKE/esp"
rm "$FAKE/esp/loader/entries/cachyos-eac.conf"
expect_fail "entry_kv: fails without a loader entry" entry_kv "$FAKE/esp"

expect_rc "has_nvidia: kernel with extramodules/nvidia.ko.zst" 0 has_nvidia 7.3.7-2-cachyos-eac
expect_fail "has_nvidia: kernel without NVIDIA modules" has_nvidia 7.3.7-3-cachyos-eac
expect_eq "newest_kv: picks the newest installed EAC kernel" "7.3.8-1-cachyos-eac" "$(newest_kv)"

expect_fail "nvidia_guard: refuses NVIDIA kernel -> kernel without NVIDIA" nvidia_guard 7.3.7-2-cachyos-eac 7.3.7-3-cachyos-eac
expect_rc "nvidia_guard: allows NVIDIA kernel -> NVIDIA kernel" 0 nvidia_guard 7.3.7-2-cachyos-eac 7.3.8-1-cachyos-eac
expect_rc "nvidia_guard: allows kernel without NVIDIA -> any kernel" 0 nvidia_guard 7.3.7-3-cachyos-eac 7.3.8-1-cachyos-eac
expect_rc "nvidia_guard: allows re-syncing the same kernel" 0 nvidia_guard 7.3.7-2-cachyos-eac 7.3.7-2-cachyos-eac
expect_rc "nvidia_guard: allows the first sync (no entry yet)" 0 nvidia_guard "" 7.3.7-3-cachyos-eac

# cmd_sync against the fake ESP: root, the signature check and dracut stubbed
sync_in_fake() ( # args for cmd_sync; prints the entry's version afterwards
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	dracut() { : > "${*: -1}"; }
	CMDLINE="root=UUID=abc ro" KERNEL_DIR=""
	cmd_sync "$@" >/dev/null 2>&1 || exit 1
	entry_kv "$FAKE/esp"
)
printf 'title   x\nversion 7.3.7-2-cachyos-eac\n' > "$FAKE/esp/loader/entries/cachyos-eac.conf"
expect_fail "sync: refuses to leave a kernel with NVIDIA modules for one without" sync_in_fake 7.3.7-3-cachyos-eac
expect_eq "sync: the refused sync left the entry unchanged" "7.3.7-2-cachyos-eac" "$(entry_kv "$FAKE/esp")"
if [[ -e $FAKE/esp/0123456789abcdef0123456789abcdef/linux-cachyos-eac/vmlinuz ]]; then
	nok "sync: the refused sync copied nothing"
else
	ok "sync: the refused sync copied nothing"
fi
expect_eq "sync: --force switches anyway" "7.3.7-3-cachyos-eac" "$(sync_in_fake 7.3.7-3-cachyos-eac --force)"
expect_eq "sync: without a version, picks the newest kernel" "7.3.8-1-cachyos-eac" "$(sync_in_fake)"
expect_fail "sync: rejects unknown options" sync_in_fake --frce
# setup calls sync from inside a function. sync's cleanup must not run again
# when that caller returns (0.9 failed there with "tmp: unbound variable").
sync_from_caller() ( # like setup: cmd_sync inside another function
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	dracut() { : > "${*: -1}"; }
	CMDLINE="root=UUID=abc ro" KERNEL_DIR=""
	caller() { cmd_sync "$@" >/dev/null; echo "after sync"; }
	caller "$@" 2>&1
)
expect_eq "sync: a caller of sync returns cleanly (as setup does)" "after sync" "$(sync_from_caller 7.3.8-1-cachyos-eac)"

# dracut must build a plain initramfs even with uefi="yes" in dracut.conf
# (issue #1: the UKI it wrote instead made the EAC kernel panic)
dracut_args_in_sync() ( # prints the arguments cmd_sync passed to dracut
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	dracut() { echo "$*" > "$WORK/dracut.args"; : > "${*: -1}"; }
	CMDLINE="root=UUID=abc ro" KERNEL_DIR="" DRACUT_ARGS=(--hostonly)
	cmd_sync 7.3.8-1-cachyos-eac >/dev/null 2>&1 || exit 1
	cat "$WORK/dracut.args"
)
args=$(dracut_args_in_sync)
if [[ " $args " == *" --no-uefi "* ]]; then ok "sync: dracut runs with --no-uefi"; else nok "sync: dracut runs with --no-uefi (got: $args)"; fi
if [[ " $args " == *" --hostonly "* ]]; then ok "sync: DRACUT_ARGS still reach dracut"; else nok "sync: DRACUT_ARGS still reach dracut (got: $args)"; fi
MODULES_DIR=/lib/modules

# --- firmware_entry, append_boot_order (fake-efibootmgr) ------------------

export FAKE_EFI=$WORK/efivars
efibootmgr() { "$ROOT/scripts/tests/fake-efibootmgr" "$@"; }
GENTOO_ENTRY='Boot0000* Gentoo	HD(1,GPT)/\EFI\gentoo\grubx64.efi'

printf 'BootOrder: 0000\n%s\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: empty when there is no EAC entry" "" "$(firmware_entry)"

printf 'BootOrder: 0000\n%s\nBoot0003* Easy Anti-Cheat (CachyOS kernel)\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: finds the entry by its label" "0003" "$(firmware_entry)"

# Left by an earlier manual setup under another name (issue #1)
printf 'BootOrder: 0000\n%s\nBoot0004* CachyOS EAC\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: finds an entry under another name by its loader" "0004" "$(firmware_entry)"
printf 'BootOrder: 0000\n%s\nBoot0005* eac\tHD(1,GPT)/\\EFI\\CACHYOS-EAC\\SYSTEMD-BOOTX64.EFI\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: compares the loader path without case" "0005" "$(firmware_entry)"
printf 'BootOrder: 0000\n%s\nBoot0004* CachyOS EAC\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\nBoot0006* Easy Anti-Cheat (CachyOS kernel)\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: prefers the entry with our label" "0006" "$(firmware_entry)"
printf 'BootOrder: 0000\n%s\nBoot0007* Other\tHD(1,GPT)/\\EFI\\cachyos-eac-old\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
expect_eq "firmware_entry: ignores other loaders" "" "$(firmware_entry)"

printf 'BootOrder: 0000\n%s\nBoot0004* CachyOS EAC\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
append_boot_order >/dev/null
expect_eq "append_boot_order: adds the entry found by its loader" "BootOrder: 0000,0004" "$(grep '^BootOrder:' "$FAKE_EFI")"

# Firmware that rejects BootOrder changes (issue #1): setup goes on, with a warning
printf 'BootOrder: 0000\n%s\nBoot0003* Easy Anti-Cheat (CachyOS kernel)\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
efibootmgr() {
	[[ " $* " == *" --bootorder "* ]] && { echo "Could not set BootOrder: Invalid argument" >&2; return 5; }
	"$ROOT/scripts/tests/fake-efibootmgr" "$@"
}
expect_rc "append_boot_order: a rejected BootOrder doesn't fail setup" 0 append_boot_order
out=$(append_boot_order 2>&1 >/dev/null)
if [[ $out == *"did not accept the new BootOrder 0000,0003"* && $out == *"firmware setup"* ]]; then
	ok "append_boot_order: warns and says what to do when the firmware rejects BootOrder"
else
	nok "append_boot_order: warns and says what to do when the firmware rejects BootOrder (got: $out)"
fi
expect_eq "append_boot_order: BootOrder unchanged after the rejection" "BootOrder: 0000" "$(grep '^BootOrder:' "$FAKE_EFI")"

# --- boot: REBOOT, and the ebuild's USE=-systemd edit ---------------------

expect_eq "boot: reboots with systemctl by default" "systemctl reboot" "${REBOOT[*]}"
efibootmgr() { "$ROOT/scripts/tests/fake-efibootmgr" "$@"; }
boot_in_fake() ( # runs cmd_boot with REBOOT replaced; prints what it ran
	need_root() { :; }
	is_set_up() { return 0; }
	REBOOT=(echo REBOOTED)
	cmd_boot 2>&1
)
out=$(boot_in_fake)
if [[ $out == *REBOOTED* ]]; then ok "boot: runs the REBOOT command"; else nok "boot: runs the REBOOT command (got: $out)"; fi
expect_eq "boot: sets BootNext before rebooting" "BootNext: 0003" "$(grep '^BootNext:' "$FAKE_EFI")"
efibootmgr() { echo "test: blocked the real efibootmgr $*" >&2; return 99; }
unset FAKE_EFI

# --- status: the CA in db ------------------------------------------------

# An EFI variable file: 4 attribute bytes, then the data
printf '\x07\x00\x00\x00' > "$WORK/db-with-ca"; printf 'xx\x01\x02\x03\x04yy' >> "$WORK/db-with-ca"
printf '\x07\x00\x00\x00' > "$WORK/db-without"; printf 'xx\x05\x06yy' >> "$WORK/db-without"
expect_eq "status: CA found in db" "[ OK ] CachyOS EAC CA is enrolled in db" "$(check_db "$WORK/db-with-ca" 01020304)"
expect_eq "status: CA missing from db" "[FAIL] CachyOS EAC CA is not enrolled in db" "$(check_db "$WORK/db-without" 01020304)"
# Keys cleared (issue #1): there is no db variable at all
expect_eq "status: no db variable says the keys look cleared" \
	"[FAIL] No Secure Boot db (keys cleared?); enroll the keys with the CachyOS EAC CA" "$(check_db "$WORK/no-such-db" 01020304)"
expect_eq "status: an unreadable CA is reported" "[FAIL] Could not read the CachyOS EAC CA ($CA)" "$(check_db "$WORK/db-with-ca" "")"

# USE=-systemd: the ebuild's sed must find the REBOOT= line and turn it into reboot(8)
EBUILD=$(find "$ROOT/app-admin/cachyos-eac-tools" -name 'cachyos-eac-tools-*.ebuild' | sort -V | tail -n1)
expr=$(grep -o "s/^REBOOT=([^']*" "$EBUILD")
if [[ -n $expr ]]; then
	expect_eq "ebuild USE=-systemd: the installed tool reboots with reboot(8)" "REBOOT=(reboot)" \
		"$(sed -e "$expr" "$TOOL" | grep '^REBOOT=')"
	expect_eq "ebuild USE=-systemd: only the REBOOT= line changes" "1" \
		"$(diff <(sed -e "$expr" "$TOOL") "$TOOL" | grep -c '^<')"
else
	nok "ebuild USE=-systemd: no REBOOT= sed expression in $EBUILD"
fi

# --- signed_by_ca --------------------------------------------------------

for t in openssl sbsign sbverify sbattach curl python3; do
	command -v "$t" >/dev/null || { echo "SKIP signature tests: $t missing"; t=; break; }
done
if [[ -n ${t:-} ]]; then
	# Current upstream files, as the overlay's newest ebuilds name them
	mapfile -t urls < <(python3 -I - "$ROOT" <<'EOF'
import importlib.util, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("bump", root / "scripts/bump.py")
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
for cp in ("sys-boot/systemd-boot-cachyos-signed-bin", "app-crypt/cachyos-eac-signing-key"):
    pn = cp.split("/")[1]
    pv = max((p.stem[len(pn) + 1:] for p in (root / cp).glob(f"{pn}-*.ebuild")), key=b.vkey)
    print(b.upstream_urls(cp, pv)[0])
EOF
)
	mkdir -p "$WORK/pkg"
	for u in "${urls[@]}"; do
		if ! curl -fsSL -A irregularthanis-overlay-tests -o "$WORK/p.tar.zst" "$u" ||
		   ! tar --zstd -xf "$WORK/p.tar.zst" -C "$WORK/pkg"; then
			nok "download $u"
		fi
	done
	REAL_CA=$WORK/pkg/usr/share/cachyos-eac/cachyos-eac-ca.crt
	REAL_BOOT=$(find "$WORK/pkg" -name 'systemd-bootx64.efi.signed' | head -n1)

	# Throwaway certificates
	cd "$WORK" || exit 1
	mkcert() { # name subject issuer-name(or "self") extensions
		local name=$1 subj=$2 issuer=$3 ext=$4
		openssl req -new -newkey rsa:2048 -nodes -keyout "$name.key" -subj "$subj" -out "$name.csr" 2>/dev/null
		if [[ $issuer == self ]]; then
			openssl x509 -req -in "$name.csr" -signkey "$name.key" -days 30 -out "$name.crt" \
				-extfile <(printf '%s\n' "$ext") 2>/dev/null
		else
			openssl x509 -req -in "$name.csr" -CA "$issuer.crt" -CAkey "$issuer.key" -CAcreateserial \
				-days 30 -out "$name.crt" -extfile <(printf '%s\n' "$ext") 2>/dev/null
		fi
	}
	CAEXT="basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign"
	LEAFEXT="basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=codeSigning"
	mkcert testca "/CN=Test EAC CA" self "$CAEXT"
	mkcert testleaf "/CN=Test EAC Signing" testca "$LEAFEXT"
	mkcert otherca "/CN=Other Root" self "$CAEXT"
	mkcert otherint "/CN=Other Intermediate" otherca "$CAEXT"
	mkcert otherleaf "/CN=Other Signing" otherint "$LEAFEXT"

	if [[ -f $REAL_CA && -f $REAL_BOOT ]]; then
		cp "$REAL_BOOT" unsigned.efi
		sbattach --remove unsigned.efi >/dev/null 2>&1

		sbsign --key testleaf.key --cert testleaf.crt --output test-signed.efi unsigned.efi >/dev/null 2>&1
		sbsign --key otherleaf.key --cert otherleaf.crt --addcert otherint.crt --output other-signed.efi unsigned.efi >/dev/null 2>&1
		sbsign --key otherleaf.key --cert otherleaf.crt --output double-signed.efi "$REAL_BOOT" >/dev/null 2>&1
		cp test-signed.efi tampered.efi
		printf 'X' | dd of=tampered.efi bs=1 seek=$(( $(stat -c %s tampered.efi) / 2 )) conv=notrunc 2>/dev/null

		CA=$REAL_CA
		expect_rc "signature: CachyOS's signed systemd-boot passes with the CachyOS CA" 0 signed_by_ca "$REAL_BOOT"
		expect_fail "signature: an unsigned file fails" signed_by_ca unsigned.efi
		expect_fail "signature: a file signed by another CA fails" signed_by_ca test-signed.efi
		expect_fail "signature: a second signature on the CachyOS file fails" signed_by_ca double-signed.efi
		expect_fail "signature: an embedded intermediate from another CA fails" signed_by_ca other-signed.efi

		CA=$WORK/testca.crt
		expect_rc "signature: the check follows CA (test file passes with the test CA)" 0 signed_by_ca test-signed.efi
		expect_fail "signature: CachyOS's file fails with the test CA" signed_by_ca "$REAL_BOOT"
		expect_fail "signature: a modified file fails" signed_by_ca tampered.efi
		CA=$WORK/otherca.crt
		expect_rc "signature: a leaf under an intermediate passes with its own root" 0 signed_by_ca other-signed.efi
	else
		nok "signature tests: CachyOS files not found in the downloaded packages"
	fi
	cd "$ROOT" || exit 1
fi

if [[ -s $REBOOT_LOG ]]; then
	nok "no test reached a reboot or power command (blocked: $(paste -sd';' "$REBOOT_LOG"))"
else
	ok "no test reached a reboot or power command"
fi

echo
echo "$passed passed, $failed failed"
[[ $failed -eq 0 ]]
