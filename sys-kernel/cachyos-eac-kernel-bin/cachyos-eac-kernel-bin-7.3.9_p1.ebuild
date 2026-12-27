# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit unpacker

# CachyOS version 7.3.7-2 maps to 7.3.7_p2
MY_PV="${PV%_p*}-${PV##*_p}"
KV="${MY_PV}-cachyos-eac"
MIRROR="https://mirror.cachyos.org/repo"
# Repository of the USE=x86-64-v3 build. Set to x86_64/cachyos by
# scripts/bump.py for releases CachyOS's x86-64-v3 repository skipped or
# later deleted, so that USE flag then installs the generic build of this
# version.
V3_REPO="x86_64/cachyos"

DESCRIPTION="CachyOS kernel signed for Easy Anti-Cheat Linux v2 (unmodified binary)"
HOMEPAGE="https://github.com/CachyOS/linux-cachyos https://wiki.cachyos.org/configuration/easy_anti_cheat/"
SRC_URI="
	x86-64-v3? ( ${MIRROR}/${V3_REPO}/linux-cachyos-eac-${MY_PV}-x86_64.pkg.tar.zst -> ${P}-x86-64-v3.tar.zst )
	!x86-64-v3? ( ${MIRROR}/x86_64/cachyos/linux-cachyos-eac-${MY_PV}-x86_64.pkg.tar.zst -> ${P}-x86-64.tar.zst )
"
S="${WORKDIR}"

LICENSE="GPL-2"
SLOT="${PV}"
KEYWORDS="-* ~amd64"
IUSE="nvidia x86-64-v3"

# The files carry CachyOS signatures; Portage must not touch them.
RESTRICT="strip binchecks"
QA_PREBUILT="*"

BDEPEND="$(unpacker_src_uri_depends)"

RDEPEND="
	sys-apps/kmod[zstd]
	>=app-admin/cachyos-eac-tools-0.9
"
# 0 while CachyOS hasn't published the NVIDIA modules of this kernel (the
# overlay has no NVIDIA ebuild of this version yet); scripts/bump.py adds the
# kernel with 0 and sets 1 once they arrive.
NVIDIA_MODULES=1
# With USE=nvidia, a kernel version is only installable together with its
# NVIDIA modules. If they are missing (no ebuild yet, or Gentoo lacks the
# nvidia-drivers version they need), emerge stops instead of moving the EAC
# entry to a kernel the NVIDIA GPU can't use.
if [[ ${NVIDIA_MODULES} == 1 ]]; then
	PDEPEND="nvidia? ( ~x11-drivers/cachyos-eac-nvidia-bin-${PV}[x86-64-v3=] )"
fi

pkg_pretend() {
	if use nvidia && [[ ${NVIDIA_MODULES} != 1 ]]; then
		eerror "CachyOS hasn't published NVIDIA modules for kernel ${MY_PV} yet."
		eerror "Install this kernel with USE=-nvidia (only if you don't need the NVIDIA"
		eerror "driver), or wait for the overlay update that adds its modules."
		die "no NVIDIA modules for kernel ${MY_PV} yet"
	fi
}

src_install() {
	local mod="usr/lib/modules/${KV}"
	[[ -f ${mod}/vmlinuz ]] || die "unexpected package layout, ${mod}/vmlinuz missing"
	[[ $(<"${mod}/pkgbase") == linux-cachyos-eac ]] || die "unexpected pkgbase"

	# cp -a keeps the files byte for byte
	dodir /lib/modules
	cp -a "${mod}" "${ED}/lib/modules/" || die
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

# The newest other EAC kernel installed, for pkg_prerm's advice. A plain
# "cachyos-eac sync" picks the newest kernel with a vmlinuz, and when the one
# being removed is the running kernel, pkg_postrm keeps its files, so sync
# would pick it again.
cachyos_eac_other_kv() {
	local d kvs=()
	for d in "${EROOT}"/lib/modules/*-cachyos-eac; do
		[[ ${d##*/} != "${KV}" && -f ${d}/vmlinuz ]] && kvs+=( "${d##*/}" )
	done
	[[ ${#kvs[@]} -gt 0 ]] || return 1
	printf '%s\n' "${kvs[@]}" | sort -V | tail -n1
}
# For pkg_prerm, when no other EAC kernel is left: removing the whole EAC
# setup leaves the entry's files on the ESP and the firmware boot entry, and
# "cachyos-eac remove" goes away with cachyos-eac-tools.
cachyos_eac_remove_hint() {
	ewarn "If you are removing the EAC setup altogether, run this first, before"
	ewarn "unmerging app-admin/cachyos-eac-tools: cachyos-eac remove"
}
cachyos_eac_setup_hint() {
	elog "Kernel ${KV} installed. To set up the EAC boot entry, follow:"
	elog "  https://github.com/irregularthanis/gentoo-overlay/blob/main/sys-kernel/cachyos-eac-kernel-bin/README.md"
}

pkg_postinst() {
	depmod -b "${EROOT:-/}" -a "${KV}" || ewarn "depmod failed for ${KV}"

	if use x86-64-v3 && [[ ${V3_REPO} != x86_64_v3/* ]]; then
		elog "CachyOS's x86-64-v3 repository has no build of ${MY_PV} (it skipped it,"
		elog "or deleted it after moving on to a newer kernel), so the generic build was"
		elog "installed. It runs on every x86-64 CPU; the next release with an"
		elog "x86-64-v3 build switches back."
	fi

	# The EAC entry and the ESP belong to the system this runs on, not to ROOT
	if [[ -n ${ROOT} ]]; then
		elog "Installed into ${ROOT}: the EAC boot entry was not touched. In that"
		elog "system, run: cachyos-eac sync ${KV}"
		return
	fi

	local rc=0
	cachyos-eac is-set-up || rc=$?

	if use nvidia; then
		if ! { has "${PV}" ${REPLACING_VERSIONS} &&
				has_version "~x11-drivers/cachyos-eac-nvidia-bin-${PV}"; }; then
			# cachyos-eac-nvidia-bin-${PV} is installed next and switches the
			# entry once its modules are in place
			case ${rc} in
				0|2) elog "The EAC boot entry switches to ${KV} when cachyos-eac-nvidia-bin-${PV} is installed." ;;
				*) cachyos_eac_setup_hint ;;
			esac
			return
		fi
		# Reinstalled at the same version, with its NVIDIA modules already
		# installed: those aren't reinstalled with it, so nothing else syncs
		# the entry, and the ESP would keep the previous kernel image. That
		# image only loads modules signed for its own build, and the build can
		# change at the same version (scripts/bump.py switches a release whose
		# x86-64-v3 build CachyOS deleted to the generic one). Sync here, and
		# have the NVIDIA modules reinstalled to match.
		ewarn "${P} was reinstalled at the same version. Reinstall its NVIDIA modules"
		ewarn "too, so they match this kernel build, before booting the EAC entry:"
		ewarn "  emerge --oneshot =x11-drivers/cachyos-eac-nvidia-bin-${PV}"
	fi

	local entry
	case ${rc} in
		0)
			if entry=$(cachyos_eac_newer_entry); then
				elog "The EAC boot entry boots ${entry}, which is newer than ${KV}, so it"
				elog "was kept. To boot ${KV} there instead, run: cachyos-eac sync ${KV}"
			else
				cachyos-eac sync "${KV}" ||
					ewarn "cachyos-eac sync failed; the EAC boot entry still has the old kernel"
			fi
			;;
		2)
			ewarn "The EAC boot entry exists, but its ESP is not mounted, so it was"
			ewarn "not updated and still boots the previous kernel. Mount the ESP and run:"
			ewarn "  cachyos-eac sync ${KV}"
			;;
		*)
			cachyos_eac_setup_hint
			;;
	esac
}

pkg_prerm() {
	# Only when this version goes away, not when it is reinstalled
	[[ -n ${REPLACED_BY_VERSION} ]] && return
	# The EAC entry belongs to the system this runs on, not to ROOT
	[[ -z ${ROOT} ]] || return
	command -v cachyos-eac >/dev/null || return

	local rc=0 other sync
	cachyos-eac is-set-up || rc=$?
	other=$(cachyos_eac_other_kv) || other=
	if [[ -n ${other} ]]; then
		sync="cachyos-eac sync ${other}"
	else
		sync="cachyos-eac sync (after installing another EAC kernel)"
	fi
	case ${rc} in
		0)
			if [[ $(cachyos-eac entry-version 2>/dev/null) == "${KV}" ]]; then
				ewarn "The EAC boot entry boots ${KV}, which is being removed. It won't"
				ewarn "boot until it points to an installed kernel. Run: ${sync}"
				if [[ $(uname -r) == "${KV}" ]]; then
					ewarn "${KV} is the running kernel, so its files stay until you remove"
					ewarn "them, and a plain \"cachyos-eac sync\" would pick it again."
				fi
				[[ -n ${other} ]] || cachyos_eac_remove_hint
			fi
			;;
		2)
			ewarn "The ESP is not mounted, so it can't be checked whether the EAC boot entry"
			ewarn "boots ${KV}, which is being removed. If it does, the EAC boot breaks."
			ewarn "Mount the ESP and run: ${sync}"
			[[ -n ${other} ]] || cachyos_eac_remove_hint
			;;
	esac
}

pkg_postrm() {
	# Gentoo profiles set UNINSTALL_IGNORE="/lib/modules/* /usr/lib/modules/*",
	# so Portage never deletes the kernel's files. Delete them here, except
	# when this version was only reinstalled or is the running kernel.
	[[ -n ${REPLACED_BY_VERSION} ]] && return
	local dir=${EROOT}/lib/modules/${KV}
	[[ -d ${dir} ]] || return
	if [[ -z ${ROOT} && $(uname -r) == "${KV}" ]]; then
		ewarn "${KV} is the running kernel, so ${dir} was kept."
		ewarn "After booting another kernel, remove it with: rm -r ${dir}"
		return
	fi
	rm -rf "${dir}" || ewarn "Removing ${dir} failed; remove it by hand"
	# Created by this package on systems without other kernels
	rmdir "${EROOT}/lib/modules" 2>/dev/null || :
}
