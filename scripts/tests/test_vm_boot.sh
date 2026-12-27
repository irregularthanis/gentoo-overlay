#!/usr/bin/env bash
# Boot test for the EAC entry in a virtual machine: CachyOS's signed
# systemd-boot and kernel, the dracut initramfs and the EAC options, under
# Secure Boot with only the CachyOS EAC CA in db, a TPM 2.0 and an IOMMU.
# Inside the machine, "cachyos-eac status" checks the boot.
#
# The packages have their default USE flags, so cachyos-eac is the
# USE=systemd build ("boot" runs "systemctl reboot"). No init system runs in
# the machine: PID 1 is a test script, and stand-ins for systemctl and reboot
# restart it. Systems without systemd (USE=-systemd, OpenRC) need their own
# test.
#
#   test_vm_boot.sh image OUT     in a throwaway Gentoo container (privileged,
#                                 for the loop device): installs the packages
#                                 with test_install.sh, then writes to OUT an
#                                 ESP image set up by "cachyos-eac setup", a
#                                 root filesystem image of the container, the
#                                 CachyOS EAC CA and the kernel version
#   test_vm_boot.sh boot OUT      on the host: boots those images with QEMU
#                                 (KVM), OVMF and swtpm, and checks the
#                                 serial console
#
# Needs for boot: qemu-system-x86_64 with KVM, OVMF's 4M Secure Boot build,
# swtpm, openssl and virt-fw-vars (virt-firmware).
set -euo pipefail

OVERLAY=${OVERLAY:-$(cd "$(dirname "$0")/../.." && pwd)}
ROOT_LABEL=eacroot
# What the machine's PID 1 prints around the status output
MARK=EAC-VM

failures=0
t_pass() { echo "  ok: $*"; }
t_fail() { echo "::error::$*"; echo "  FAIL: $*"; failures=$((failures + 1)); }
t_check() {
	local what=$1; shift
	if "$@"; then t_pass "$what"; else t_fail "$what"; fi
}
finish() {
	if [[ $failures -gt 0 ]]; then echo "$failures check(s) failed"; exit 1; fi
	echo "All checks passed"
}

# --- image (Gentoo container) ------------------------------------------------

# PID 1 of the test machine, started by dracut's switch_root (init=). The root
# filesystem is mounted read-only.
write_init() {
	cat > "$1" <<-EOF
	#!/bin/bash
	# PID 1 in the EAC boot test: checks this boot with "cachyos-eac status",
	# prints the result on the serial console and powers the machine off.
	#
	# With /efi/eac-vm-setup on the ESP, it instead runs "cachyos-eac setup"
	# against the firmware's real boot variables, removes the firmware's
	# fallback loader so only those entries can boot, and runs
	# "cachyos-eac boot". With /efi/eac-vm-remove, it runs
	# "cachyos-eac remove" after the status check.
	export PATH=/run/vm-bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
	mnt() { mountpoint -q "\$3" || mount -t "\$1" "\$2" "\$3"; }
	mnt proc proc /proc
	mnt sysfs sysfs /sys
	mnt devtmpfs devtmpfs /dev
	mnt tmpfs tmpfs /run
	mnt tmpfs tmpfs /tmp
	mnt securityfs securityfs /sys/kernel/security
	mnt efivarfs efivarfs /sys/firmware/efi/efivars
	# dracut (in setup) writes to /var/tmp; the root filesystem is read-only
	mount -t tmpfs tmpfs /var/tmp
	# Without an init system, systemctl and reboot restart through sysrq
	# /run comes from the initramfs mounted noexec
	mkdir -p /run/vm-bin
	mount -t tmpfs -o mode=755 tmpfs /run/vm-bin
	# shellcheck disable=SC2016 # \$0 and \$* belong to the stand-in
	printf '#!/bin/sh\necho "$MARK restart (\$0 \$*)"\nsync\necho b > /proc/sysrq-trigger\n' > /run/vm-bin/systemctl
	cp /run/vm-bin/systemctl /run/vm-bin/reboot
	chmod 755 /run/vm-bin/systemctl /run/vm-bin/reboot
	# There is no udev here: load what status needs by hand
	modprobe -a vfat nls_cp437 nls_iso8859_1 tpm_tis tpm_crb 2>/dev/null
	for _ in \$(seq 50); do [[ -e /sys/class/tpm/tpm0 ]] && break; sleep 0.1; done
	mount -t vfat -o ro "\$(blkid -L ESP)" /efi
	echo "$MARK kernel \$(uname -r)"
	echo "$MARK cmdline \$(cat /proc/cmdline)"
	if [[ -e /efi/eac-vm-setup ]]; then
		mount -o remount,rw /efi
		rm /efi/eac-vm-setup
		echo "$MARK setup begin"
		efibootmgr
		cachyos-eac setup
		echo "$MARK setup end rc=\$?"
		rm -f /efi/EFI/BOOT/BOOTX64.EFI
		efibootmgr
		sync
		echo "$MARK boot begin"
		cachyos-eac boot
		echo "$MARK boot end rc=\$?"
		sync
		echo o > /proc/sysrq-trigger
	fi
	echo "$MARK firmware \$(efibootmgr | grep -E '^Boot(Current|Next|Order):' | tr '\n' ' ')"
	echo "$MARK status begin"
	cachyos-eac status
	echo "$MARK status end rc=\$?"
	if [[ -e /efi/eac-vm-remove ]]; then
		mount -o remount,rw /efi
		rm /efi/eac-vm-remove
		echo "$MARK remove begin"
		cachyos-eac remove
		echo "$MARK remove end rc=\$?"
		efibootmgr
		echo "$MARK esp \$(find /efi -type f | sort | tr '\n' ' ')"
	fi
	sync
	echo o > /proc/sysrq-trigger
	sleep 5
	poweroff -f
	EOF
	chmod 755 "$1"
}

# attach IMG: a loop device for IMG; prints its first partition's device
attach() {
	local loop part dev
	loop=$(losetup --find --show --partscan "$1")
	part=${loop}p1
	# Without udev, the partition's device node may be missing
	if [[ ! -b $part ]]; then
		dev=$(cat "/sys/class/block/${part##*/}/dev")
		mknod "$part" b "${dev%%:*}" "${dev##*:}"
	fi
	echo "$part"
}
detach() { losetup -d "${1%p1}"; }

# Changed copies of the ESP for the cases that must fail. variant NAME runs
# variant_NAME with the mounted copy of OUT/esp.img, saved as OUT/esp-NAME.img.
variant() {
	local name=$1 img=$OUT/esp-$1.img part
	cp --sparse=always "$OUT/esp.img" "$img"
	part=$(attach "$img")
	mkdir -p /mnt/esp; mount "$part" /mnt/esp
	"variant_$name" "$(find /mnt/esp -path '*/linux-cachyos-eac' -type d)"
	umount /mnt/esp; detach "$part"
}
# The kernel signed only by a key the firmware doesn't trust
variant_foreign_kernel() {
	sbattach --remove "$1/vmlinuz" >/dev/null
	sbsign --key "$KEYS/test.key" --cert "$KEYS/test.crt" --output "$1/vmlinuz.new" "$1/vmlinuz" >/dev/null
	mv "$1/vmlinuz.new" "$1/vmlinuz"
}
# A second signature next to CachyOS's: the firmware boots it, EAC wouldn't
variant_double_signed_kernel() {
	sbsign --key "$KEYS/test.key" --cert "$KEYS/test.crt" --output "$1/vmlinuz.new" "$1/vmlinuz" >/dev/null
	mv "$1/vmlinuz.new" "$1/vmlinuz"
}
# Phase 3: setup and boot inside the machine, then status and remove
variant_nvram() {
	: > /mnt/esp/eac-vm-setup
	: > /mnt/esp/eac-vm-remove
}
# An EFI program where the initramfs belongs, like the unified kernel image
# dracut wrote with uefi="yes" before cachyos-eac 0.11 (issue #1)
variant_efi_initramfs() {
	cp "$1/vmlinuz" "$1/initramfs"
}

phase_image() {
	local out=$1 t=$OVERLAY/scripts/tests/test_install.sh variant img part kv staging
	OUT=$out
	mkdir -p "$out"

	# Portage and the packages, as the install test does it
	GITHUB_OUTPUT=/tmp/setup.out bash "$t" setup
	if grep -qx 'x86_64_v3=true' /tmp/setup.out; then variant=x86-64-v3
	elif grep -qx 'generic=true' /tmp/setup.out; then variant=generic
	else echo "::error::Neither kernel build is on CachyOS's mirror"; exit 1; fi
	echo "Kernel build: $variant"
	bash "$t" install "$variant"

	# The ESP: a GPT disk image with one FAT32 partition, mounted at /efi
	img=$out/esp.img
	rm -f "$img"; truncate -s 512M "$img"
	printf 'label: gpt\ntype=C12A7328-F81F-11D2-BA4B-00A0C93EC93B\n' | sfdisk --quiet "$img"
	part=$(attach "$img")
	mkfs.vfat -F 32 -n ESP "$part" >/dev/null
	mkdir -p /efi
	mount "$part" /efi
	# cachyos-eac takes a vfat filesystem with an EFI folder for the ESP
	mkdir -p /efi/EFI

	# The machine's command line: its root filesystem, the serial console with
	# every kernel message (the CachyOS kernel's default level hides "Linux
	# version", which the cases that must fail look for), and the check as
	# PID 1. A generic initramfs, for the machine's drivers.
	cat > /etc/cachyos-eac.conf <<-EOF
	ESP=/efi
	CMDLINE="root=LABEL=$ROOT_LABEL rootfstype=ext4 ro console=ttyS0,115200 ignore_loglevel panic=-1 init=/usr/local/sbin/eac-vm-check"
	DRACUT_ARGS=(--no-hostonly)
	EOF
	# The stand-in efibootmgr from test_install.sh setup keeps entries in a file
	printf 'BootOrder: \n' > /var/tmp/eac-install-test/efivars
	cachyos-eac setup
	# The test firmware has no boot entries; it starts the removable-media path
	mkdir -p /efi/EFI/BOOT
	cp /efi/EFI/cachyos-eac/systemd-bootx64.efi /efi/EFI/BOOT/BOOTX64.EFI
	kv=$(cachyos-eac entry-version)
	echo "$kv" > "$out/kernel-version"
	find /efi -printf '%y %p %s\n'
	cat /efi/loader/entries/cachyos-eac.conf
	umount /efi
	detach "$part"

	cp /usr/share/cachyos-eac/cachyos-eac-ca.crt "$out/cachyos-eac-ca.crt"

	KEYS=$(mktemp -d)
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=EAC VM test signing key" \
		-keyout "$KEYS/test.key" -out "$KEYS/test.crt" 2>/dev/null
	for v in foreign_kernel double_signed_kernel efi_initramfs nvram; do variant "$v"; done
	rm -rf "$KEYS"

	# The root filesystem: this container, without the Gentoo repository, the
	# caches and the mounts (the overlay checkout, OUT, /proc, /sys, /dev)
	write_init /usr/local/sbin/eac-vm-check
	staging=/var/tmp/vm-root
	rm -rf "$staging"; mkdir -p "$staging"
	tar -C / --one-file-system --numeric-owner \
		--exclude=./var/db/repos --exclude=./var/cache --exclude=./usr/src \
		--exclude=./var/tmp --exclude=./tmp \
		-cf - . | tar -C "$staging" --numeric-owner -xf -
	mkdir -p "$staging"/{proc,sys,dev,run,tmp,efi,var/tmp}
	# test_install.sh setup's stand-ins: the machine has real EFI variables
	rm -f "$staging/usr/local/sbin/efibootmgr" "$staging/usr/local/bin/systemctl" "$staging/usr/local/sbin/reboot"
	chmod 1777 "$staging/tmp" "$staging/var/tmp"
	du -sh "$staging"
	rm -f "$out/root.img"
	mke2fs -q -t ext4 -L "$ROOT_LABEL" -d "$staging" "$out/root.img" 8G
	rm -rf "$staging"
	ls -ls "$out"
}

# --- boot (host) -------------------------------------------------------------

OVMF_CODE=${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}
OVMF_VARS=${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.fd}
# Owner GUID of the test keys
OWNER=6b8e7c9a-1f2d-4e3b-9a5c-0d1e2f3a4b5c

# boot_vm DIR CA ESP SECONDS [VARS]: Secure Boot variables with a test PK and
# KEK and only CA in db, a fresh swtpm, then QEMU with the ESP image ESP until
# the machine powers off or SECONDS pass. The serial console goes to
# DIR/serial.log; BOOT_RC is QEMU's exit status (124 on the time limit).
# Without VARS, the variables are new and the ESP's changes are discarded.
# With VARS, that variable store is used (created the first time) and the
# ESP keeps its changes, so a second boot continues where the first stopped.
boot_vm() {
	local dir=$1 ca=$2 esp=$3 limit=$4 vars=${5:-} snapshot=on rc=0
	mkdir -p "$dir/tpm"
	if [[ -n $vars ]]; then snapshot=off; else vars=$dir/vars.fd; fi
	if [[ ! -f $vars ]]; then
		for k in pk kek; do
			openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=EAC VM test ${k^^}" \
				-keyout "$dir/$k.key" -out "$dir/$k.pem" 2>/dev/null
		done
		virt-fw-vars --input "$OVMF_VARS" --output "$vars" \
			--set-pk "$OWNER" "$dir/pk.pem" --add-kek "$OWNER" "$dir/kek.pem" \
			--add-db "$OWNER" "$ca" --secure-boot >/dev/null
	fi
	swtpm socket --tpm2 --tpmstate dir="$dir/tpm" \
		--ctrl type=unixio,path="$dir/swtpm.sock" --log file="$dir/swtpm.log" --daemon
	for _ in $(seq 50); do [[ -S $dir/swtpm.sock ]] && break; sleep 0.1; done

	timeout "$limit" qemu-system-x86_64 \
		-enable-kvm -cpu host -smp 2 -m 3072 \
		-machine q35,smm=on,kernel-irqchip=split \
		-global driver=cfi.pflash01,property=secure,value=on \
		-global ICH9-LPC.disable_s3=1 \
		-drive if=pflash,format=raw,unit=0,readonly=on,file="$OVMF_CODE" \
		-drive if=pflash,format=raw,unit=1,file="$vars" \
		-device intel-iommu,intremap=on \
		-chardev socket,id=chrtpm,path="$dir/swtpm.sock" \
		-tpmdev emulator,id=tpm0,chardev=chrtpm -device tpm-tis,tpmdev=tpm0 \
		-drive if=none,id=esp,format=raw,file="$esp",snapshot="$snapshot" \
		-device virtio-blk-pci,drive=esp,bootindex=0 \
		-drive if=none,id=root,format=raw,file="$OUT/root.img",snapshot=on \
		-device virtio-blk-pci,drive=root \
		-nic none -display none -monitor none -no-reboot \
		-serial file:"$dir/serial.log" || rc=$?
	echo "QEMU exited with $rc"
	BOOT_RC=$rc
	pkill -f "swtpm socket --tpm2 --tpmstate dir=$dir/tpm" 2>/dev/null || true
}
console() { tr -d '\r' < "$1"; }
lacks() { ! grep -qE -- "$1" <(console "$2"); }  # lacks REGEX LOG
# Kernel faults in a boot that must be clean: a WARN() (its "cut here" and
# "WARNING: CPU:" lines), a stack trace, BUG, Oops or panic. Not "panic=-1" on
# the command line, "drm panic" (a feature's name) or the "Speculative Return
# Stack Overflow: WARNING" notice about the runner's CPU.
KERNEL_FAULT='\[ cut here \]|WARNING: CPU: |Call Trace:|BUG: |Oops: |Kernel panic'
no_faults() { t_check "$1: no kernel warning, stack trace, BUG, Oops or panic" lacks "$KERNEL_FAULT" "$2"; }

# The status lines between the markers, without carriage returns
status_lines() { tr -d '\r' < "$1" | sed -n "/^$MARK status begin/,/^$MARK status end/p"; }

phase_boot() {
	OUT=$1
	local kv dir log
	[[ -w /dev/kvm ]] || { echo "::error::/dev/kvm is not usable"; exit 1; }
	for f in "$OVMF_CODE" "$OVMF_VARS"; do
		[[ -f $f ]] || { echo "::error::$f missing"; ls /usr/share/OVMF/ || true; exit 1; }
	done
	kv=$(cat "$OUT/kernel-version")

	# A passing EAC boot
	echo "=== A passing EAC boot"
	dir=$OUT/run-pass
	boot_vm "$dir" "$OUT/cachyos-eac-ca.crt" "$OUT/esp.img" 600
	[[ $BOOT_RC -ne 124 ]] || t_fail "the machine didn't power off within 10 minutes"
	log=$dir/serial.log
	echo "--- serial console (status part)"
	status_lines "$log"
	echo "---"
	t_check "the machine reached its root filesystem and ran the check" grep -q "^$MARK status begin" <(tr -d '\r' < "$log")
	t_check "it runs the EAC kernel $kv" grep -qx "$MARK kernel $kv" <(tr -d '\r' < "$log")
	t_check "status: Secure Boot is enabled" grep -qxF '[ OK ] Secure Boot is enabled' <(status_lines "$log")
	t_check "status: the CachyOS EAC CA is enrolled in db" grep -qxF '[ OK ] CachyOS EAC CA is enrolled in db' <(status_lines "$log")
	t_check "status: lockdown is integrity" grep -qxF '[ OK ] Lockdown: integrity' <(status_lines "$log")
	t_check "status: module signatures are enforced" grep -qxF '[ OK ] Module signatures enforced' <(status_lines "$log")
	t_check "status: the IOMMU translates" grep -qxF '[ OK ] IOMMU translating' <(status_lines "$log")
	t_check "status: PCR 7 shows the CachyOS EAC CA verifying this boot" \
		grep -qxF '[ OK ] Boot verified by the CachyOS EAC CA (PCR 7 event log)' <(status_lines "$log")
	# This boot comes through the fallback loader with fresh firmware
	# variables, so there is no EAC firmware entry: a warning, not a failure
	t_check "status: no firmware boot entry is a warning" \
		grep -qxF '[WARN] No firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"; run cachyos-eac setup again to recreate it' <(status_lines "$log")
	t_check "status: No failures, 1 warning(s)" grep -qxF 'No failures, 1 warning(s)' <(status_lines "$log")
	t_check "status exited 0" grep -qx "$MARK status end rc=0" <(tr -d '\r' < "$log")

	t_check "the console shows the kernel's messages (Linux version)" grep -q "Linux version" <(console "$log")
	no_faults "the EAC boot" "$log"

	# The cases that must fail. A machine the firmware refuses to boot sits in
	# the boot menu, so these get a minute.
	local other
	other=$OUT/other-ca.pem
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=Not the CachyOS EAC CA" \
		-keyout "$OUT/other-ca.key" -out "$other" 2>/dev/null

	echo "=== db without the CachyOS EAC CA"
	dir=$OUT/run-other-db
	boot_vm "$dir" "$other" "$OUT/esp.img" 60
	log=$dir/serial.log
	grep -aiE 'access denied|security violation' "$log" | tr -d '\r' | head -3 || true
	t_check "the firmware refuses systemd-boot (Access Denied)" \
		grep -qE '^BdsDxe: failed to (load|start) Boot[0-9A-F]{4} .*: Access Denied$' <(console "$log")
	t_check "without the CachyOS EAC CA in db, the firmware doesn't start the EAC kernel" \
		lacks "Linux version" "$log"

	echo "=== The kernel signed by a key the firmware doesn't trust"
	dir=$OUT/run-foreign-kernel
	boot_vm "$dir" "$OUT/cachyos-eac-ca.crt" "$OUT/esp-foreign_kernel.img" 60
	log=$dir/serial.log
	grep -aiE 'access denied|security violation|error' "$log" | tr -d '\r' | head -3 || true
	t_check "systemd-boot starts, and the firmware refuses the kernel (Access denied)" \
		grep -qE 'Error loading EFI binary .*\\vmlinuz: Access denied$' <(console "$log")
	t_check "a kernel signed by another key doesn't start" \
		lacks "Linux version" "$log"

	echo "=== The kernel with a second signature next to CachyOS's"
	dir=$OUT/run-double-signed
	boot_vm "$dir" "$OUT/cachyos-eac-ca.crt" "$OUT/esp-double_signed_kernel.img" 600
	log=$dir/serial.log
	status_lines "$log" | grep -F -e FAIL -e 'check(s)' || true
	t_check "the firmware starts a kernel that also carries the CachyOS signature" grep -q "^$MARK status begin" <(console "$log")
	t_check "status reports the second signature" \
		grep -qE '^\[FAIL\] .*/vmlinuz: 2 signatures, EAC needs the CachyOS signature only$' <(status_lines "$log")
	t_check "status exits 1 for it" grep -qx "$MARK status end rc=1" <(console "$log")
	no_faults "the double-signed kernel's boot" "$log"

	echo "=== An EFI program as the initramfs (issue #1)"
	dir=$OUT/run-efi-initramfs
	boot_vm "$dir" "$OUT/cachyos-eac-ca.crt" "$OUT/esp-efi_initramfs.img" 300
	log=$dir/serial.log
	grep -aE 'Kernel panic|VFS: Unable|Initramfs unpacking failed|invalid magic' "$log" | tr -d '\r' | head -3 || true
	t_check "the kernel starts" grep -q "Linux version" <(console "$log")
	t_check "it never reaches the root filesystem" lacks "^$MARK status begin" "$log"
	t_check "it panics" grep -q "Kernel panic" <(console "$log")

	# Phase 3: the firmware's real boot variables. The first boot (through
	# the firmware's fallback loader) runs cachyos-eac setup, deletes the
	# fallback and runs cachyos-eac boot. The second boot can then only come
	# from the entry setup created, through BootNext; it runs status and
	# cachyos-eac remove.
	echo "=== cachyos-eac setup and boot with the firmware's boot variables"
	local nv=$OUT/nvram num
	mkdir -p "$nv"
	cp --sparse=always "$OUT/esp-nvram.img" "$nv/esp.img"
	boot_vm "$nv/run1" "$OUT/cachyos-eac-ca.crt" "$nv/esp.img" 600 "$nv/vars.fd"
	log=$nv/run1/serial.log
	console "$log" | sed -n "/^$MARK setup begin/,/^$MARK restart/p"
	t_check "setup in the machine succeeds" grep -qx "$MARK setup end rc=0" <(console "$log")
	t_check "setup creates the firmware entry" grep -qx 'Created firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"' <(console "$log")
	num=$(console "$log" | sed -n 's/^BootNext set to \([0-9A-F]\{4\}\); rebooting$/\1/p' | head -n1)
	t_check "boot sets BootNext to the new entry ($num)" test -n "$num"
	# OVMF reorders BootOrder at the next boot, so this is checked on what setup wrote
	t_check "setup adds the entry to the end of BootOrder" \
		grep -qE "^Added $num to the end of BootOrder \(([0-9A-F]{4},)+$num\)$" <(console "$log")
	t_check "the firmware's BootOrder ends with the entry after setup" \
		grep -qE "^BootOrder: ([0-9A-F]{4},)+$num$" <(console "$log" | sed -n "/^$MARK setup end/,/^$MARK boot begin/p")
	t_check "boot restarts the machine" grep -q "^$MARK restart" <(console "$log")
	t_check "the machine restarted rather than hanging" test "$BOOT_RC" -ne 124
	no_faults "the setup boot" "$log"

	boot_vm "$nv/run2" "$OUT/cachyos-eac-ca.crt" "$nv/esp.img" 600 "$nv/vars.fd"
	log=$nv/run2/serial.log
	console "$log" | grep -E "^$MARK (firmware|status end|remove|esp)" || true
	console "$log" | sed -n "/^$MARK remove begin/,/^$MARK esp/p"
	t_check "the second boot came from the EAC entry (BootCurrent: $num)" \
		grep -qE "^$MARK firmware .*BootCurrent: $num( |$)" <(console "$log")
	t_check "BootNext was used up" lacks "^$MARK firmware .*BootNext:" "$log"
	t_check "the EAC entry is still in BootOrder" grep -qE "^$MARK firmware .*BootOrder: ([0-9A-F]{4},)*$num(,|$| )" <(console "$log")
	t_check "status passes in the boot from the firmware entry" grep -qx "$MARK status end rc=0" <(console "$log")
	t_check "status finds the firmware entry setup created" \
		grep -qxF '[ OK ] Firmware boot entry "Easy Anti-Cheat (CachyOS kernel)"' <(status_lines "$log")
	t_check "remove in the machine succeeds" grep -qx "$MARK remove end rc=0" <(console "$log")
	t_check "remove deletes the firmware entry" \
		lacks "^Boot$num" <(console "$log" | sed -n "/^$MARK remove end/,/^$MARK esp/p")
	t_check "remove deletes the EAC files from the ESP" \
		lacks "^$MARK esp .*(cachyos-eac|vmlinuz|initramfs)" "$log"
	no_faults "the boot from the firmware entry" "$log"
	finish
}

case ${1:-} in
	image) phase_image "${2:?OUT}" ;;
	boot) phase_boot "${2:?OUT}" ;;
	*) echo "usage: $0 image OUT | boot OUT" >&2; exit 2 ;;
esac
