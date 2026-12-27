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

# --- find_esp, esp_source: automounted ESPs --------------------------------

# A stand-in for findmnt --mountpoint <dir>: MOUNTS_<name> lists the entries
# for $WORK/mnt/<name>, "FSTYPE SOURCE" per line, in mount order. Like the
# real findmnt it prints only the first entry with -f, only the columns -o
# asks for, and fails when nothing is mounted there.
mkdir -p "$WORK/mnt/auto/EFI" "$WORK/mnt/autofs-only/EFI" "$WORK/mnt/plain/EFI" "$WORK/mnt/twice/EFI" "$WORK/mnt/none/EFI"
MOUNTS_auto=$'autofs systemd-1\nvfat /dev/nvme0n1p1'   # x-systemd.automount, mounted
MOUNTS_autofs_only=$'autofs systemd-1'                 # its vfat mount went away
MOUNTS_plain=$'vfat /dev/sda1'
MOUNTS_twice=$'vfat /dev/sda1\nvfat /dev/sda1'
findmnt() {
	local a first=0 cols="" dir="" var
	while [[ $# -gt 0 ]]; do
		case $1 in
			--mountpoint) dir=$2; shift ;;
			-*o) [[ $1 == *f* ]] && first=1; cols=$2; shift ;;
			-*) [[ $1 == *f* ]] && first=1 ;;
		esac
		shift
	done
	var=MOUNTS_${dir##*/}; var=${var//-/_}
	[[ -n ${!var:-} ]] || return 1
	a=${!var}; [[ $first -eq 1 ]] && a=${a%%$'\n'*}
	case $cols in
		FSTYPE) awk '{print $1}' <<<"$a" ;;
		SOURCE) awk '{print $2}' <<<"$a" ;;
		*) echo "$a" ;;
	esac
}
esp_in() ( # esp_in <name>...: find_esp with ESP_PATHS set to those mount points
	ESP_PATHS=(); for a in "$@"; do ESP_PATHS+=("$WORK/mnt/$a"); done
	ESP=""
	r=$(find_esp 2>/dev/null) || exit 1
	echo "${r##*/}"
)
expect_eq "find_esp: finds an automounted ESP (autofs listed first)" "auto" "$(esp_in auto)"
expect_eq "find_esp: finds a plainly mounted ESP" "plain" "$(esp_in plain)"
expect_eq "find_esp: an ESP mounted twice on one mount point" "twice" "$(esp_in twice)"
expect_eq "find_esp: skips an autofs entry with nothing on it" "plain" "$(esp_in autofs-only plain)"
expect_fail "find_esp: fails with only an autofs entry" esp_in autofs-only
expect_fail "find_esp: fails when nothing is mounted" esp_in none
expect_eq "esp_source: the vfat device under the autofs entry" "/dev/nvme0n1p1" "$(esp_source "$WORK/mnt/auto")"
expect_eq "esp_source: empty when nothing is mounted" "" "$(esp_source "$WORK/mnt/none")"
source_under_set_e() ( # an assignment from esp_source, with set -e as the tool runs
	set -e
	s=$(esp_source "$WORK/mnt/none")
	echo "reached${s}"
)
expect_eq "esp_source: nothing mounted is not an error under set -e" "reached" "$(source_under_set_e)"
set_up_in() ( # is_set_up with the ESP at $WORK/mnt/<name>
	ESP_PATHS=("$WORK/mnt/$1"); ESP=""
	firmware_entry() { echo 0007; }
	is_set_up
)
mkdir -p "$WORK/mnt/auto/loader/entries"; : > "$WORK/mnt/auto/loader/entries/cachyos-eac.conf"
expect_rc "is-set-up: 0 with the entry on an automounted ESP" 0 set_up_in auto
expect_rc "is-set-up: 2 when the firmware entry exists and only autofs is there" 2 set_up_in autofs-only
unset -f findmnt
ESP=""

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

# Without root= in the command line, sync fails before the ESP changes. 0.11
# replaced the kernel and initramfs, then wrote the entry with an empty
# options line and exited 0: the failing $(eac_cmdline) was an argument of
# printf, where set -e doesn't apply. These subshells run with set -e, as the
# tool does (the tests themselves run with +e).
ESP_KDIR=$FAKE/esp/0123456789abcdef0123456789abcdef/linux-cachyos-eac
sync_without_root() ( # args for cmd_sync
	set -e
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	dracut() { : > "$WORK/dracut.ran"; : > "${*: -1}"; }
	CMDLINE="ro quiet" KERNEL_DIR=""
	cmd_sync "$@" >/dev/null 2>&1
)
echo "previous kernel" > "$ESP_KDIR/vmlinuz"
entry_before=$(cat "$FAKE/esp/loader/entries/cachyos-eac.conf")
rm -f "$WORK/dracut.ran"
expect_fail "sync: fails without root= in the command line" sync_without_root 7.3.8-1-cachyos-eac
expect_eq "sync: the failed sync left the loader entry unchanged" "$entry_before" "$(cat "$FAKE/esp/loader/entries/cachyos-eac.conf")"
expect_eq "sync: the failed sync left the kernel on the ESP unchanged" "previous kernel" "$(cat "$ESP_KDIR/vmlinuz")"
if [[ -e $WORK/dracut.ran ]]; then nok "sync: the failed sync built no initramfs"; else ok "sync: the failed sync built no initramfs"; fi

# setup checks the command line before it copies the loader
setup_without_root() (
	set -e
	need_root() { :; }
	check_cachyos_only() { :; }
	dracut() { :; }; sbverify() { :; }; findmnt() { :; }
	efibootmgr() { echo "test: blocked efibootmgr $*" >&2; return 99; }
	find_esp() { echo "$WORK/esp-setup"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	SDBOOT=$WORK/sdboot.efi CMDLINE="ro quiet" KERNEL_DIR=""
	cmd_setup >/dev/null 2>&1
)
mkdir -p "$WORK/esp-setup/EFI"; : > "$WORK/sdboot.efi"
expect_fail "setup: fails without root= in the command line" setup_without_root
if [[ -e $WORK/esp-setup/EFI/cachyos-eac/systemd-bootx64.efi || -e $WORK/esp-setup/loader ]]; then
	nok "setup: the failed setup copied nothing to the ESP"
else
	ok "setup: the failed setup copied nothing to the ESP"
fi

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

# A copy that fails, as on a full ESP (an update needs room for the old and
# new kernel side by side), removes its partial files and keeps the old
# kernel. 0.13 left vmlinuz.new and a partial initramfs.new on the ESP, which
# then stayed full.
full_esp_install() { # install, failing for a file ending in $FULL_AT after writing part of it
	if [[ ${*: -1} == *"$FULL_AT" ]]; then echo partial > "${*: -1}"; return 1; fi
	command install "$@"
}
sync_full_esp() (
	set -e
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	dracut() { : > "${*: -1}"; }
	install() { full_esp_install "$@"; }
	FULL_AT=initramfs.new CMDLINE="root=UUID=abc ro" KERNEL_DIR=""
	cmd_sync 7.3.8-1-cachyos-eac >/dev/null 2>&1
)
printf 'title   x\nversion 7.3.7-2-cachyos-eac\n' > "$FAKE/esp/loader/entries/cachyos-eac.conf"
echo "previous kernel" > "$ESP_KDIR/vmlinuz"
expect_fail "sync: fails when the copy to the ESP fails (full ESP)" sync_full_esp
expect_eq "sync: after a failed copy the entry still boots the old kernel" "7.3.7-2-cachyos-eac" "$(entry_kv "$FAKE/esp")"
expect_eq "sync: after a failed copy the old kernel is still on the ESP" "previous kernel" "$(cat "$ESP_KDIR/vmlinuz")"
if compgen -G "$ESP_KDIR/*.new" >/dev/null; then
	nok "sync: a failed copy leaves no .new files on the ESP (found: $(cd "$ESP_KDIR" && echo *.new))"
else
	ok "sync: a failed copy leaves no .new files on the ESP"
fi
loader_full_esp() (
	set -e
	need_root() { :; }
	check_cachyos_only() { :; }
	find_esp() { echo "$FAKE/esp"; }
	install() { full_esp_install "$@"; }
	FULL_AT=.efi.new SDBOOT=$WORK/sdboot.efi
	cmd_sync_loader >/dev/null 2>&1
)
mkdir -p "$FAKE/esp/EFI/cachyos-eac"
echo "previous loader" > "$FAKE/esp/EFI/cachyos-eac/systemd-bootx64.efi"
expect_fail "sync-loader: fails when the copy to the ESP fails (full ESP)" loader_full_esp
expect_eq "sync-loader: after a failed copy the old loader is still on the ESP" "previous loader" \
	"$(cat "$FAKE/esp/EFI/cachyos-eac/systemd-bootx64.efi")"
if [[ -e $FAKE/esp/EFI/cachyos-eac/systemd-bootx64.efi.new ]]; then
	nok "sync-loader: a failed copy leaves no .new file on the ESP"
else
	ok "sync-loader: a failed copy leaves no .new file on the ESP"
fi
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

# The real efibootmgr's output, not the stand-in's. Recorded from efibootmgr 18
# on the test machine (partition GUIDs zeroed, Windows' optional data cut).
# efibootmgr 18 prints the device path without -v; 17 printed only the label.
REAL18=$WORK/efibootmgr-18.txt
cat > "$REAL18" <<'EOF'
BootCurrent: 0005
Timeout: 1 seconds
BootOrder: 0002,0000
Boot0000* Windows Boot Manager	HD(1,GPT,00000000-0000-0000-0000-000000000000,0x800,0x32000)/\EFI\MICROSOFT\BOOT\BOOTMGFW.EFI57494e444f5753000100000088000000
Boot0002* gentoo	HD(5,GPT,00000000-0000-0000-0000-000000000000,0x4bab8000,0xf4800)/\EFI\gentoo\grubx64.efi
Boot0005* Easy Anti-Cheat (CachyOS kernel)	HD(5,GPT,00000000-0000-0000-0000-000000000000,0x4bab8000,0xf4800)/\EFI\cachyos-eac\systemd-bootx64.efi
EOF
efibootmgr() { [[ $# -eq 0 ]] || return 99; cat "$REAL_LIST"; }
REAL_LIST=$REAL18
expect_eq "efibootmgr 18 output: finds the entry by its label" "0005" "$(firmware_entry)"
REAL_LIST=$WORK/renamed.txt
sed 's/Easy Anti-Cheat (CachyOS kernel)/CachyOS EAC (manual)/' "$REAL18" > "$REAL_LIST"
expect_eq "efibootmgr 18 output: finds an entry under another name by its loader" "0005" "$(firmware_entry)"
REAL_LIST=$WORK/inactive.txt
sed 's/^Boot0005\*/Boot0005 /' "$REAL18" > "$REAL_LIST"
expect_eq "efibootmgr 18 output: finds an inactive entry (no *)" "0005" "$(firmware_entry)"
REAL_LIST=$WORK/v17.txt
sed 's/\t.*//' "$REAL18" > "$REAL_LIST"
expect_eq "efibootmgr 17 output (labels only): finds the entry by its label" "0005" "$(firmware_entry)"
REAL_LIST=$WORK/v17-renamed.txt
sed 's/\t.*//; s/Easy Anti-Cheat (CachyOS kernel)/CachyOS EAC (manual)/' "$REAL18" > "$REAL_LIST"
expect_eq "efibootmgr 17 output: an entry under another name can't be found (no paths)" "" "$(firmware_entry)"
REAL_LIST=$REAL18
efibootmgr() {
	if [[ $# -eq 0 ]]; then cat "$REAL_LIST"; return; fi
	echo "$*" > "$WORK/efibootmgr.args"
}
append_boot_order >/dev/null
expect_eq "efibootmgr 18 output: BootOrder is read past BootCurrent and Timeout" \
	"--quiet --bootorder 0002,0000,0005" "$(cat "$WORK/efibootmgr.args")"
efibootmgr() { "$ROOT/scripts/tests/fake-efibootmgr" "$@"; }

# The stand-in prints entries in the same shape: "BootNNNN* <label><TAB><path>"
printf 'BootOrder: 0000\n' > "$FAKE_EFI"
"$ROOT/scripts/tests/fake-efibootmgr" --create-only --disk /dev/loop0 --part 1 --label 'Easy Anti-Cheat (CachyOS kernel)' --loader "$LOADER"
if grep -qP '^Boot[0-9A-F]{4}\* Easy Anti-Cheat \(CachyOS kernel\)\t\S+\\EFI\\cachyos-eac\\systemd-bootx64\.efi\)?$' "$FAKE_EFI"; then
	ok "fake-efibootmgr: entries have efibootmgr 18's shape (label, tab, path ending in the loader)"
else
	nok "fake-efibootmgr: entries have efibootmgr 18's shape (got: $(grep '^Boot' "$FAKE_EFI"))"
fi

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
printf 'BootOrder: 0000\n%s\n' "$GENTOO_ENTRY" > "$FAKE_EFI"
out=$(boot_in_fake)
if [[ $out == *"run cachyos-eac setup again to recreate it"* ]]; then
	ok "boot: without a firmware entry it says to run setup again"
else
	nok "boot: without a firmware entry it says to run setup again (got: $out)"
fi
efibootmgr() { echo "test: blocked the real efibootmgr $*" >&2; return 99; }
unset FAKE_EFI

# --- remove --------------------------------------------------------------

RM=$WORK/esp-remove RM_K=$WORK/esp-remove/0123456789abcdef0123456789abcdef/linux-cachyos-eac
mk_remove_esp() { # the files setup and sync create, plus a failed update's .new files
	mkdir -p "$RM_K" "$RM/EFI/cachyos-eac" "$RM/loader/entries"
	: > "$RM_K/vmlinuz"; : > "$RM_K/initramfs"; : > "$RM_K/vmlinuz.new"; : > "$RM_K/initramfs.new"
	: > "$RM/EFI/cachyos-eac/systemd-bootx64.efi"; : > "$RM/EFI/cachyos-eac/systemd-bootx64.efi.new"
	: > "$RM/loader/entries/cachyos-eac.conf"
}
remove_in_fake() (
	set -e
	need_root() { :; }
	find_esp() { echo "$RM"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	efibootmgr() { "$ROOT/scripts/tests/fake-efibootmgr" "$@"; }
	KERNEL_DIR=""
	cmd_remove >/dev/null 2>&1
)
export FAKE_EFI=$WORK/efivars-remove
mk_remove_esp
printf 'BootOrder: 0000,0003\n%s\nBoot0003* Easy Anti-Cheat (CachyOS kernel)\tHD(1,GPT)/\\EFI\\cachyos-eac\\systemd-bootx64.efi\n' \
	"$GENTOO_ENTRY" > "$FAKE_EFI"
expect_rc "remove: succeeds" 0 remove_in_fake
if [[ -e $RM_K || -e $RM/EFI/cachyos-eac || -e $RM/loader ]]; then
	nok "remove: deletes a failed update's .new files too, so no directory is left"
else
	ok "remove: deletes a failed update's .new files too, so no directory is left"
fi
if grep -q '^Boot0003' "$FAKE_EFI"; then nok "remove: deletes the firmware entry"; else ok "remove: deletes the firmware entry"; fi
# Without EFI variables (a chroot without efivarfs) the firmware entry can't be
# found: 0.13 deleted the files, skipped the entry and said both were removed
rm -f "$FAKE_EFI"
mk_remove_esp
expect_fail "remove: fails when the firmware's boot entries can't be read" remove_in_fake
if [[ -e $RM_K/vmlinuz && -e $RM/loader/entries/cachyos-eac.conf ]]; then
	ok "remove: deletes nothing when the boot entries can't be read"
else
	nok "remove: deletes nothing when the boot entries can't be read"
fi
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

# --- status, end to end against a fake /sys and /proc -------------------
#
# SYSROOT points status at a tree built here. The ESP side (signatures,
# loader entry) is stubbed or faked; the checks of the running system read
# the tree. The PCR 7 check runs the real tpm2_eventlog on a binary event log
# built here, so it is skipped without tpm2-tools.

ST=$WORK/status
GLOBAL=8be4df61-93ca-11d2-aa0d-00e098032b8c
DBGUID=d719b2cb-3d3a-4596-a3bc-dad00e67656f
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$WORK/stca.key" -subj "/CN=Status Test CA" \
	-days 30 -out "$WORK/stca.pem" 2>/dev/null
openssl x509 -in "$WORK/stca.pem" -outform DER -out "$WORK/stca.der"
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$WORK/other.key" -subj "/CN=Other CA" \
	-days 30 -outform DER -out "$WORK/other.der" 2>/dev/null

# mklog OUT CERT.der [EVENTTYPE]: a TCG2 crypto-agile event log (SHA-256) with
# one PCR 7 event for db whose data is CERT as EFI_SIGNATURE_DATA, the way
# firmware logs the certificate that verified the boot.
# EVENTTYPE defaults to EV_EFI_VARIABLE_AUTHORITY.
mklog() {
	python3 -I - "$@" <<'EOF'
import hashlib, struct, sys, uuid
out, cert = sys.argv[1], open(sys.argv[2], "rb").read()
etype = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x800000E0
spec = (b"Spec ID Event03\0" + struct.pack("<IBBBBI", 0, 0, 2, 0, 2, 1)
        + struct.pack("<HH", 0x000B, 32) + b"\0")
log = struct.pack("<II", 0, 3) + b"\0" * 20 + struct.pack("<I", len(spec)) + spec
data = uuid.UUID(int=1).bytes_le + cert
ev = (uuid.UUID("d719b2cb-3d3a-4596-a3bc-dad00e67656f").bytes_le
      + struct.pack("<QQ", 2, len(data)) + "db".encode("utf-16-le") + data)
log += (struct.pack("<IIIH", 7, etype, 1, 0x000B) + hashlib.sha256(ev).digest()
        + struct.pack("<I", len(ev)) + ev)
open(out, "wb").write(log)
EOF
}

# mk_sysroot: a running EAC boot that passes every check. Tests then change
# single files.
mk_sysroot() {
	local r=$ST/root
	rm -rf "$ST"; mkdir -p "$r/sys/firmware/efi/efivars" "$r/sys/class/tpm/tpm0/pcr-sha256" \
		"$r/sys/kernel/security/tpm0" "$r/sys/module/module/parameters" "$r/proc/sys/kernel" \
		"$r/sys/kernel/btf" "$r/sys/kernel/iommu_groups/0/devices/0000:00:00.0"
	printf '\x06\x00\x00\x00\x01' > "$r/sys/firmware/efi/efivars/SecureBoot-$GLOBAL"
	printf '\x06\x00\x00\x00\x00' > "$r/sys/firmware/efi/efivars/SetupMode-$GLOBAL"
	{ printf '\x27\x00\x00\x00'; cat "$WORK/stca.der"; } > "$r/sys/firmware/efi/efivars/db-$DBGUID"
	echo 2 > "$r/sys/class/tpm/tpm0/tpm_version_major"
	echo 'none [integrity] confidentiality' > "$r/sys/kernel/security/lockdown"
	echo 'capability,landlock,lockdown,yama,integrity,bpf' > "$r/sys/kernel/security/lsm"
	echo Y > "$r/sys/module/module/parameters/sig_enforce"
	echo 1 > "$r/proc/sys/kernel/kexec_load_disabled"
	: > "$r/sys/kernel/btf/vmlinux"
	echo DMA-FQ > "$r/sys/kernel/iommu_groups/0/type"
	echo 0x1022 > "$r/sys/kernel/iommu_groups/0/devices/0000:00:00.0/vendor"
	echo 0x060000 > "$r/sys/kernel/iommu_groups/0/devices/0000:00:00.0/class"
	echo "root=UUID=abc ro $EAC" > "$r/proc/cmdline"
	mklog "$r/sys/kernel/security/tpm0/binary_bios_measurements" "$WORK/stca.der"
	# The ESP: the entry boots the installed kernel, the files are there
	mkdir -p "$ST/esp/EFI/cachyos-eac" "$ST/esp/loader/entries" \
		"$ST/esp/0123456789abcdef0123456789abcdef/linux-cachyos-eac" "$ST/modules/7.3.8-1-cachyos-eac"
	: > "$ST/esp/EFI/cachyos-eac/systemd-bootx64.efi"
	: > "$ST/esp/0123456789abcdef0123456789abcdef/linux-cachyos-eac/vmlinuz"
	: > "$ST/modules/7.3.8-1-cachyos-eac/vmlinuz"
	printf 'title   x\nversion 7.3.8-1-cachyos-eac\n' > "$ST/esp/loader/entries/cachyos-eac.conf"
}
# iommu_group N TYPE VENDOR CLASS: add an IOMMU group with one device
iommu_group() {
	local g=$ST/root/sys/kernel/iommu_groups/$1
	mkdir -p "$g/devices/0000:0$1:00.0"
	echo "$2" > "$g/type"; echo "$3" > "$g/devices/0000:0$1:00.0/vendor"; echo "$4" > "$g/devices/0000:0$1:00.0/class"
}
status_out() ( # runs status against the fake tree; prints its output, then "rc=N"
	need_root() { :; }
	find_esp() { echo "$ST/esp"; }
	machine_id() { echo 0123456789abcdef0123456789abcdef; }
	count_sigs() { echo 1; }
	signed_by_ca() { return 0; }
	uname() { echo "${FAKE_UNAME:-7.3.8-1-cachyos-eac}"; }
	firmware_entry() { echo "${FAKE_FW-0003}"; }
	SYSROOT=$ST/root MODULES_DIR=$ST/modules CA=$WORK/stca.pem KERNEL_DIR=""
	( cmd_status ) 2>&1   # summary() exits: keep that inside
	echo "rc=$?"
)
has_line() { grep -qxF -- "$1" <<<"$2"; } # has_line LINE OUTPUT
show_out() { printf '     | %s\n' "${1//$'\n'/$'\n'     | }"; }
expect_line() { # name line output
	if has_line "$2" "$3"; then ok "$1"; else nok "$1"; echo "     wanted line: $2"; show_out "$3"; fi
}
expect_no_line_matching() { # name regex output
	if grep -qE -- "$2" <<<"$3"; then nok "$1"; show_out "$3"; else ok "$1"; fi
}

if command -v tpm2_eventlog >/dev/null && command -v python3 >/dev/null && command -v xxd >/dev/null; then
	R=$ST/root
	mk_sysroot; out=$(status_out)
	expect_line "status: a passing EAC boot ends with All checks passed" "All checks passed" "$out"
	expect_line "status: a passing EAC boot exits 0" "rc=0" "$out"
	expect_line "status: the firmware boot entry passes" "[ OK ] Firmware boot entry \"$LABEL\"" "$out"
	out=$(FAKE_FW="" status_out)
	expect_line "status: a missing firmware boot entry warns and says to run setup again" \
		"[WARN] No firmware boot entry \"$LABEL\"; run cachyos-eac setup again to recreate it" "$out"
	mk_sysroot; out=$(status_out)
	expect_line "status: PCR 7 log with the CA as the authority passes" \
		"[ OK ] Boot verified by the CachyOS EAC CA (PCR 7 event log)" "$out"
	expect_line "status: IOMMU groups that translate pass" "[ OK ] IOMMU translating" "$out"
	for o in $EAC; do expect_line "status: $o on the command line passes" "[ OK ] $o" "$out"; done

	# PCR 7
	mk_sysroot; mklog "$R/sys/kernel/security/tpm0/binary_bios_measurements" "$WORK/other.der"
	out=$(status_out)
	expect_line "status: PCR 7 log with another CA fails" \
		"[FAIL] PCR 7 event log does not show the CachyOS EAC CA verifying this boot" "$out"
	expect_line "status: a failure exits 1" "rc=1" "$out"
	# Firmware logs all of db (the CA included) as EV_EFI_VARIABLE_DRIVER_CONFIG
	# even when the CA didn't verify this boot; only an AUTHORITY event counts
	mk_sysroot; mklog "$R/sys/kernel/security/tpm0/binary_bios_measurements" "$WORK/stca.der" 0x80000001
	out=$(status_out)
	expect_line "status: the CA logged only as db's contents (EV_EFI_VARIABLE_DRIVER_CONFIG) doesn't count" \
		"[FAIL] PCR 7 event log does not show the CachyOS EAC CA verifying this boot" "$out"
	mk_sysroot; : > "$R/sys/kernel/security/tpm0/binary_bios_measurements"
	out=$(status_out)
	expect_line "status: an empty event log fails" \
		"[FAIL] PCR 7 event log does not show the CachyOS EAC CA verifying this boot" "$out"

	# IOMMU
	mk_sysroot; iommu_group 1 identity 0x1002 0x030000; out=$(status_out)
	expect_line "status: an identity-mapped AMD GPU is a warning" \
		"[WARN] IOMMU group 1 (AMD GPU) is identity-mapped (kernel default)" "$out"
	expect_line "status: the other groups still translate" "[ OK ] IOMMU translating" "$out"
	expect_line "status: warnings alone exit 0" "rc=0" "$out"
	mk_sysroot; iommu_group 1 identity 0x1002 0x040300; out=$(status_out)
	expect_line "status: an identity-mapped AMD device that isn't a GPU fails" "[FAIL] IOMMU bypassed by groups: 1" "$out"
	mk_sysroot; iommu_group 1 identity 0x144d 0x010802; iommu_group 2 identity 0x8086 0x020000; out=$(status_out)
	expect_line "status: identity-mapped groups are listed" "[FAIL] IOMMU bypassed by groups: 1 2" "$out"
	mk_sysroot; rm -rf "$R/sys/kernel/iommu_groups"; mkdir -p "$R/sys/kernel/iommu_groups"; out=$(status_out)
	expect_line "status: no IOMMU groups means the IOMMU is off" "[FAIL] IOMMU disabled" "$out"

	# Command line: the last value of an option counts, as in the kernel
	mk_sysroot; echo "root=UUID=abc lockdown=none ${EAC/iommu.passthrough=0/iommu.passthrough=0 iommu.passthrough=1}" > "$R/proc/cmdline"
	out=$(status_out)
	expect_line "status: an option set again later is judged by its last value" \
		"[FAIL] iommu.passthrough=0 missing from the command line" "$out"
	expect_line "status: an earlier wrong value is overridden by the right one" "[ OK ] lockdown=integrity" "$out"
	mk_sysroot; echo "root=UUID=abc ${EAC/intel_iommu=on /}" > "$R/proc/cmdline"; out=$(status_out)
	expect_line "status: a missing EAC option fails" "[FAIL] intel_iommu=on missing from the command line" "$out"
	mk_sysroot; echo "root=UUID=abc ${EAC/module.sig_enforce=1/xmodule.sig_enforce=1}" > "$R/proc/cmdline"; out=$(status_out)
	expect_line "status: a longer option name doesn't count" "[FAIL] module.sig_enforce=1 missing from the command line" "$out"

	# Kernel state
	mk_sysroot
	echo '[none] integrity confidentiality' > "$R/sys/kernel/security/lockdown"
	echo 'capability,landlock,lockdown,yama,integrity' > "$R/sys/kernel/security/lsm"
	echo N > "$R/sys/module/module/parameters/sig_enforce"
	echo 0 > "$R/proc/sys/kernel/kexec_load_disabled"
	rm "$R/sys/kernel/btf/vmlinux"
	out=$(status_out)
	expect_line "status: lockdown none fails" "[FAIL] Lockdown is not integrity" "$out"
	expect_line "status: no BPF LSM fails" "[FAIL] BPF LSM inactive" "$out"
	expect_line "status: unenforced module signatures fail" "[FAIL] Module signatures not enforced" "$out"
	expect_line "status: kexec enabled fails" "[FAIL] kexec enabled" "$out"
	expect_line "status: no BTF fails" "[FAIL] BTF unavailable" "$out"
	expect_line "status: five failures are counted" "5 check(s) failed" "$out"
	mk_sysroot; echo 'capability,landlock,lockdown,yama,integrity,bpfx' > "$R/sys/kernel/security/lsm"; out=$(status_out)
	expect_line "status: an LSM named like bpf doesn't count" "[FAIL] BPF LSM inactive" "$out"

	# Firmware and TPM
	mk_sysroot
	printf '\x06\x00\x00\x00\x00' > "$R/sys/firmware/efi/efivars/SecureBoot-$GLOBAL"
	printf '\x06\x00\x00\x00\x01' > "$R/sys/firmware/efi/efivars/SetupMode-$GLOBAL"
	out=$(status_out)
	expect_line "status: Secure Boot off fails" "[FAIL] Secure Boot is disabled" "$out"
	expect_line "status: Setup Mode fails" "[FAIL] Firmware is in Setup Mode" "$out"
	mk_sysroot; rm "$R/sys/firmware/efi/efivars/SecureBoot-$GLOBAL"; out=$(status_out)
	expect_line "status: no SecureBoot variable counts as disabled" "[FAIL] Secure Boot is disabled" "$out"
	mk_sysroot; rmdir "$R/sys/class/tpm/tpm0/pcr-sha256"; out=$(status_out)
	expect_line "status: no SHA-256 PCR bank fails" "[FAIL] SHA-256 PCR bank inactive" "$out"
	mk_sysroot; echo 1 > "$R/sys/class/tpm/tpm0/tpm_version_major"; out=$(status_out)
	expect_line "status: a TPM 1.2 fails" "[FAIL] No TPM 2.0" "$out"

	# Not in the EAC boot: the boot checks stop after the entry checks
	mk_sysroot; out=$(FAKE_UNAME=7.3.8-gentoo status_out)
	expect_line "status: outside the EAC boot it says how to boot it" \
		"Not running the EAC kernel; boot it with: cachyos-eac boot" "$out"
	expect_no_line_matching "status: outside the EAC boot the kernel checks don't run" 'Lockdown|IOMMU|PCR 7' "$out"
	expect_line "status: outside the EAC boot, nothing failed so far exits 0" "rc=0" "$out"
else
	echo "SKIP status tests: tpm2_eventlog, python3 or xxd missing"
fi
unset R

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
		if ! curl -fsSL --max-time 300 --retry 2 -A irregularthanis-overlay-tests -o "$WORK/p.tar.zst" "$u" ||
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
