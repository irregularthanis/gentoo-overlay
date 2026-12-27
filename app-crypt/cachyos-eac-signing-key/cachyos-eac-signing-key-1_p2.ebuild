# Copyright 2026 irregularthanis
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit unpacker

MY_PV="${PV%_p*}-${PV##*_p}"
# SHA-256 fingerprint of the CA, checked again at install time
CA_FPR="2D:EC:B6:43:0E:3A:D1:22:1A:4E:6F:D3:20:00:29:7F:13:BE:51:DC:76:AB:76:F4:1F:26:FE:44:C5:E8:36:AD"

DESCRIPTION="CachyOS EAC CA certificate, for enrollment into the Secure Boot db"
HOMEPAGE="https://wiki.cachyos.org/configuration/easy_anti_cheat/"
SRC_URI="https://mirror.cachyos.org/repo/x86_64/cachyos/cachyos-eac-signing-key-${MY_PV}-any.pkg.tar.zst -> ${P}.tar.zst"
S="${WORKDIR}"

LICENSE="GPL-3+"
SLOT="0"
KEYWORDS="-* ~amd64"

BDEPEND="
	$(unpacker_src_uri_depends)
	dev-libs/openssl
"

src_prepare() {
	default
	local fpr
	fpr=$(openssl x509 -in usr/share/cachyos-eac/cachyos-eac-ca.crt -noout -fingerprint -sha256) || die
	[[ ${fpr#*=} == "${CA_FPR}" ]] || die "CA fingerprint mismatch: ${fpr}"
	# The .der is what sbctl enrolls: it must be the pinned certificate too
	openssl x509 -in usr/share/cachyos-eac/cachyos-eac-ca.crt -outform DER |
		cmp -s - usr/share/cachyos-eac/cachyos-eac-ca.der ||
		die "cachyos-eac-ca.der is not the pinned CA certificate"
}

src_install() {
	insinto /usr/share/cachyos-eac
	doins usr/share/cachyos-eac/cachyos-eac-ca.{crt,der}
	# Where sbctl looks for custom db keys (sbctl enroll-keys --custom)
	insinto /var/lib/sbctl/keys/custom/db
	doins usr/share/cachyos-eac/cachyos-eac-ca.der
}

pkg_postinst() {
	elog "The certificate is not enrolled automatically. To append it to an"
	elog "existing Secure Boot db (firmware must allow it), run:"
	elog "  sbctl enroll-keys --append --partial db --custom"
	elog "Read the guide before changing firmware keys:"
	elog "  https://github.com/irregularthanis/gentoo-overlay/blob/main/sys-kernel/cachyos-eac-kernel-bin/README.md"
}
