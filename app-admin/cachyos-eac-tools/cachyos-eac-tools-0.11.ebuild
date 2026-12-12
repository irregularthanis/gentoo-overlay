# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

DESCRIPTION="Set up and check an Easy Anti-Cheat Linux v2 boot entry"
HOMEPAGE="https://github.com/irregularthanis/gentoo-overlay"
S="${WORKDIR}"

LICENSE="GPL-2"
SLOT="0"
KEYWORDS="~amd64"
IUSE="+systemd"

RDEPEND="
	app-crypt/cachyos-eac-signing-key
	app-crypt/sbctl
	app-crypt/sbsigntools
	app-crypt/tpm2-tools
	app-editors/vim-core
	dev-libs/openssl
	sys-apps/util-linux
	sys-boot/efibootmgr
	sys-boot/systemd-boot-cachyos-signed-bin
	sys-kernel/dracut
"

src_install() {
	if use systemd; then
		dosbin "${FILESDIR}/cachyos-eac"
	else
		# "cachyos-eac boot" reboots with reboot(8) instead of systemctl
		sed -e 's/^REBOOT=(systemctl reboot)$/REBOOT=(reboot)/' \
			"${FILESDIR}/cachyos-eac" > "${T}/cachyos-eac" || die
		grep -qx 'REBOOT=(reboot)' "${T}/cachyos-eac" || die "REBOOT= not found in cachyos-eac"
		dosbin "${T}/cachyos-eac"
	fi
	insinto /etc
	newins - cachyos-eac.conf <<-EOT
	# Settings for cachyos-eac. Uncomment to override the defaults.

	# Mount point of the EFI system partition. Default: the first of /efi,
	# /boot/efi and /boot that is a mounted vfat filesystem with an EFI directory.
	#ESP=/efi

	# Directory on the ESP for the EAC kernel and initramfs, relative to the ESP
	# root. Default: <machine-id>/linux-cachyos-eac (Boot Loader Specification).
	# Don't use a name GRUB scans for (kernel-*, vmlinuz-*) in /boot. After
	# changing it, run "cachyos-eac sync" and delete the old directory.
	#KERNEL_DIR=cachyos-eac

	# Base kernel command line for the EAC entry. The EAC options are always
	# appended. Default: the running command line (/proc/cmdline).
	#CMDLINE="root=UUID=... ro"

	# Extra dracut arguments for the EAC initramfs
	#DRACUT_ARGS=(--hostonly)
	EOT
}

pkg_postinst() {
	# No dependency on sys-apps/systemd: OpenRC systems get udev from
	# sys-apps/systemd-utils, which blocks it, so OpenRC users who kept the
	# default USE would get a blocker instead of this hint.
	if use systemd && [[ -z ${ROOT} && ! -d /run/systemd/system ]]; then
		ewarn "This system isn't running systemd, but USE=systemd is set, so"
		ewarn "\"cachyos-eac boot\" will reboot with systemctl. On OpenRC and other"
		ewarn "inits, rebuild with USE=-systemd so it uses reboot(8):"
		ewarn "  echo 'app-admin/cachyos-eac-tools -systemd' >> /etc/portage/package.use/cachyos-eac"
	fi
}
