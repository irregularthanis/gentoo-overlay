# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit unpacker

# CachyOS version 262.2_1-1 maps to 262.2.1_p1, 263_1-1 to 263.1_p1: the
# last dot before _p is the "_" (scripts/bump.py, sdboot_pv)
MY_BASE=${PV%_p*}
MY_PV="${MY_BASE%.*}_${MY_BASE##*.}-${PV##*_p}"

DESCRIPTION="systemd-boot EFI binary signed by CachyOS for Easy Anti-Cheat Linux v2"
HOMEPAGE="https://wiki.cachyos.org/configuration/easy_anti_cheat/"
SRC_URI="https://mirror.cachyos.org/repo/x86_64/cachyos/systemd-boot-cachyos-signed-${MY_PV}-x86_64.pkg.tar.zst -> ${P}.tar.zst"
S="${WORKDIR}"

LICENSE="LGPL-2.1+"
SLOT="0"
KEYWORDS="-* ~amd64"

RESTRICT="strip binchecks"
QA_PREBUILT="*"

BDEPEND="$(unpacker_src_uri_depends)"

src_install() {
	insinto /usr/lib/cachyos-eac
	doins usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed
}

pkg_postinst() {
	# The EAC entry and the ESP belong to the system this runs on, not to ROOT
	if [[ -n ${ROOT} ]]; then
		elog "Installed into ${ROOT}: the signed systemd-boot on the ESP was not"
		elog "touched. In that system, run: cachyos-eac sync-loader"
		return
	fi
	command -v cachyos-eac >/dev/null || return

	local rc=0
	cachyos-eac is-set-up || rc=$?
	case ${rc} in
		0)
			cachyos-eac sync-loader || ewarn "Updating systemd-boot on the ESP failed"
			;;
		2)
			ewarn "The EAC boot entry exists, but its ESP is not mounted, so the signed"
			ewarn "systemd-boot on it was not updated. Mount the ESP and run:"
			ewarn "  cachyos-eac sync-loader"
			;;
	esac
}
