#!/usr/bin/env bash
# Runs inside a gentoo/stage3 container in the bump workflow: regenerates the
# Manifest of each package given as an argument and the overlay's metadata
# cache. The overlay is mounted at /overlay, the Gentoo repository at
# /var/db/repos/gentoo and the distfiles directory at /distfiles.
#
# Usage: ci-manifest.sh CATEGORY/PACKAGE...
set -euo pipefail

mkdir -p /etc/portage/repos.conf
cat > /etc/portage/repos.conf/irregularthanis.conf <<'EOF'
[irregularthanis]
location = /overlay
EOF

# Containers can't use Portage's sandboxes; nothing is built here
# EXTRA_FEATURES=-assume-digests re-downloads every file to check old entries
export FEATURES="-sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox ${EXTRA_FEATURES:-}"
export DISTDIR=/distfiles

for cp in "$@"; do
	newest=$(find "/overlay/$cp" -maxdepth 1 -name '*.ebuild' | sort -V | tail -n1)
	echo "::group::Manifest $cp"
	# Downloads the files of new versions and records their hashes. Entries
	# of versions already in the Manifest are kept without downloading them
	# again (assume-digests), and entries of removed versions are dropped.
	ebuild "$newest" manifest
	echo "::endgroup::"
done

echo "::group::Metadata cache"
egencache --update --repo irregularthanis --jobs "$(nproc)"
echo "::endgroup::"

chown -R "${HOST_UID:-0}:${HOST_GID:-0}" /overlay /distfiles
