# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit unpacker

# CachyOS version 7.3.7-2 maps to 7.3.7_p2: one ebuild per EAC kernel release
MY_PV="${PV%_p*}-${PV##*_p}"
KV="${MY_PV}-cachyos-eac"
MIRROR="https://mirror.cachyos.org/repo"

# nvidia-utils versions CachyOS built these modules against (from the package
# DEPENDS). Gentoo's nvidia-drivers must match exactly.
NV_OPEN_VER="620.85.02"
NV_580_VER="580.196.11"

DESCRIPTION="NVIDIA kernel modules signed by CachyOS for the EAC kernel (BETA, untested)"
HOMEPAGE="https://github.com/irregularthanis/gentoo-overlay"
# Repository of the USE=x86-64-v3 build. Set to x86_64/cachyos by
# scripts/bump.py for releases CachyOS's x86-64-v3 repository skipped or
# later deleted; it is always the same as in the cachyos-eac-kernel-bin
# ebuild of this version.
V3_REPO="x86_64/cachyos"
V3_URI="${MIRROR}/${V3_REPO}/linux-cachyos-eac-nvidia"
GEN_URI="${MIRROR}/x86_64/cachyos/linux-cachyos-eac-nvidia"
PKG_SUFFIX="${MY_PV}-x86_64.pkg.tar.zst"
SRC_URI="
	kernel-open? (
		x86-64-v3? ( ${V3_URI}-open-${PKG_SUFFIX} -> ${P}-open-x86-64-v3.tar.zst )
		!x86-64-v3? ( ${GEN_URI}-open-${PKG_SUFFIX} -> ${P}-open-x86-64.tar.zst )
	)
	!kernel-open? (
		x86-64-v3? ( ${V3_URI}-580xx-${PKG_SUFFIX} -> ${P}-580xx-x86-64-v3.tar.zst )
		!x86-64-v3? ( ${GEN_URI}-580xx-${PKG_SUFFIX} -> ${P}-580xx-x86-64.tar.zst )
	)
"
S="${WORKDIR}"

LICENSE="kernel-open? ( || ( MIT GPL-2 ) ) !kernel-open? ( NVIDIA-2025 )"
SLOT="${PV}"
# Beta: nobody has tested these modules on Gentoo yet
KEYWORDS="-* ~amd64"
IUSE="kernel-open x86-64-v3"

# The modules are signed with the build key of one specific CachyOS kernel
# build; Portage must not touch them.
RESTRICT="strip binchecks bindist mirror"
QA_PREBUILT="*"

# The modules only load on the exact kernel build they were signed for (the
# generic and x86-64-v3 builds have different keys), and NVIDIA's userspace
# must be the exact same driver version as the module.
RDEPEND="
	~sys-kernel/cachyos-eac-kernel-bin-${PV}[x86-64-v3=]
	kernel-open? ( ~x11-drivers/nvidia-drivers-${NV_OPEN_VER} )
	!kernel-open? ( ~x11-drivers/nvidia-drivers-${NV_580_VER} )
	sys-apps/kmod[zstd]
"
BDEPEND="$(unpacker_src_uri_depends)"

src_install() {
	local src="usr/lib/modules/${KV}/extramodules"
	[[ -f ${src}/nvidia.ko.zst ]] || die "unexpected package layout, ${src}/nvidia.ko.zst missing"
	dodir "/lib/modules/${KV}/extramodules"
	# cp -a keeps the signed files byte for byte
	cp -a "${src}"/*.ko.zst "${ED}/lib/modules/${KV}/extramodules/" || die
}

# The kernel the EAC entry boots, if it is newer than ${KV} and still
# installed. Rebuilding an older installed slot (a USE change or
# emerge --emptytree with two versions installed) then keeps the entry.
cachyos_eac_newer_entry() {
	local entry
	entry=$(cachyos-eac entry-version 2>/dev/null) || return 1
	[[ -n ${entry} && ${entry} != "${KV}" && -f ${EROOT}/lib/modules/${entry}/vmlinuz ]] || return 1
	[[ $(printf '%s\n' "${entry}" "${KV}" | sort -V | tail -n1) == "${entry}" ]] || return 1
	echo "${entry}"
}

pkg_postinst() {
	depmod -b "${EROOT:-/}" -a "${KV}" || ewarn "depmod failed for ${KV}"

	ewarn "BETA: these NVIDIA modules have not been tested on Gentoo. Please report"
	ewarn "results: ${HOMEPAGE}/issues"

	# The EAC entry and the ESP belong to the system this runs on, not to ROOT
	if [[ -n ${ROOT} ]]; then
		elog "Installed into ${ROOT}: the EAC boot entry was not touched. In that"
		elog "system, run: cachyos-eac sync ${KV}"
		return
	fi

	local rc=0 entry
	cachyos-eac is-set-up || rc=$?
	case ${rc} in
		0)
			if entry=$(cachyos_eac_newer_entry); then
				elog "The EAC boot entry boots ${entry}, which is newer than ${KV}, so it"
				elog "was kept. To boot ${KV} there instead, run: cachyos-eac sync ${KV}"
			else
				cachyos-eac sync "${KV}" || ewarn "cachyos-eac sync failed"
			fi
			;;
		2) ewarn "Mount the ESP and run: cachyos-eac sync ${KV}" ;;
		*)
			elog "NVIDIA modules for ${KV} installed. To set up the EAC boot entry, follow:"
			elog "  https://github.com/irregularthanis/gentoo-overlay/blob/main/sys-kernel/cachyos-eac-kernel-bin/README.md"
			;;
	esac
}

pkg_postrm() {
	# Gentoo profiles set UNINSTALL_IGNORE="/lib/modules/* /usr/lib/modules/*",
	# so Portage never deletes the modules. Delete them here, unless this
	# version was only reinstalled or is the running kernel, so they stop
	# loading once USE=nvidia is off.
	[[ -n ${REPLACED_BY_VERSION} ]] && return
	local dir=${EROOT}/lib/modules/${KV}
	[[ -d ${dir} ]] || return
	# As the kernel's pkg_postrm does: modules the running kernel loads on
	# demand later in this boot (nvidia_uvm for CUDA) must still be there
	if [[ -z ${ROOT} && $(uname -r) == "${KV}" ]]; then
		ewarn "${KV} is the running kernel, so its NVIDIA modules in ${dir}/extramodules"
		ewarn "were kept. After booting another kernel, remove them with:"
		ewarn "  rm ${dir}/extramodules/nvidia*.ko.zst && depmod -a ${KV}"
		return
	fi
	rm -f "${dir}"/extramodules/nvidia*.ko.zst || ewarn "Removing the NVIDIA modules from ${dir}/extramodules failed"
	rmdir "${dir}/extramodules" 2>/dev/null
	depmod -b "${EROOT:-/}" -a "${KV}" || ewarn "depmod failed for ${KV}"
}
