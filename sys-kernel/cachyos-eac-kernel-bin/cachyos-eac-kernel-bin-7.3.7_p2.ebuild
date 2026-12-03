# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit unpacker

# CachyOS version 7.3.7-2 maps to 7.3.7_p2
MY_PV="${PV%_p*}-${PV##*_p}"
KV="${MY_PV}-cachyos-eac"
MIRROR="https://mirror.cachyos.org/repo"

DESCRIPTION="CachyOS kernel signed for Easy Anti-Cheat Linux v2 (unmodified binary)"
HOMEPAGE="https://github.com/CachyOS/linux-cachyos https://wiki.cachyos.org/configuration/easy_anti_cheat/"
SRC_URI="
	x86-64-v3? ( ${MIRROR}/x86_64_v3/cachyos-v3/linux-cachyos-eac-${MY_PV}-x86_64.pkg.tar.zst -> ${P}-x86-64-v3.tar.zst )
	!x86-64-v3? ( ${MIRROR}/x86_64/cachyos/linux-cachyos-eac-${MY_PV}-x86_64.pkg.tar.zst -> ${P}-x86-64.tar.zst )
"
S="${WORKDIR}"

LICENSE="GPL-2"
SLOT="${PV}"
KEYWORDS="-* ~amd64"
IUSE="x86-64-v3"

# The files carry CachyOS signatures; Portage must not touch them.
RESTRICT="strip binchecks"
QA_PREBUILT="*"

BDEPEND="$(unpacker_src_uri_depends)"

RDEPEND="
	sys-apps/kmod[zstd]
	>=app-admin/cachyos-eac-tools-0.7
"

src_install() {
	local mod="usr/lib/modules/${KV}"
	[[ -f ${mod}/vmlinuz ]] || die "unexpected package layout, ${mod}/vmlinuz missing"
	[[ $(<"${mod}/pkgbase") == linux-cachyos-eac ]] || die "unexpected pkgbase"

	# cp -a keeps the files byte for byte
	dodir /lib/modules
	cp -a "${mod}" "${ED}/lib/modules/" || die
}

pkg_postinst() {
	depmod -a "${KV}" || ewarn "depmod failed for ${KV}"

	local rc=0
	cachyos-eac is-set-up || rc=$?
	case ${rc} in
		0)
			cachyos-eac sync "${KV}" ||
				ewarn "cachyos-eac sync failed; the EAC boot entry still has the old kernel"
			;;
		2)
			ewarn "The EAC boot entry exists, but its ESP is not mounted, so it was"
			ewarn "not updated and still boots the previous kernel. Mount the ESP and run:"
			ewarn "  cachyos-eac sync ${KV}"
			;;
		*)
			elog "Kernel ${KV} installed. To set up the EAC boot entry, follow:"
			elog "  https://github.com/irregularthanis/gentoo-overlay/blob/main/sys-kernel/cachyos-eac-kernel-bin/README.md"
			;;
	esac
}

pkg_postrm() {
	# Remove files depmod generated, unless this version is still installed
	[[ -f ${EROOT}/lib/modules/${KV}/vmlinuz ]] && return
	rm -f "${EROOT}"/lib/modules/"${KV}"/modules.{alias,alias.bin,builtin.alias.bin,builtin.bin,dep,dep.bin,devname,softdep,symbols,symbols.bin,weakdep}
	rmdir "${EROOT}/lib/modules/${KV}" 2>/dev/null
}
