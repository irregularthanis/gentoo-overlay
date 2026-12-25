#!/usr/bin/env bash
# Runs inside a gentoo/stage3 container in the bump workflows: regenerates the
# Manifest and the metadata cache entries of each package given as an
# argument. Other packages' cache entries are left alone, so one domain's bump
# never touches another's. The overlay is mounted at /overlay, the Gentoo repository at
# /var/db/repos/gentoo and the distfiles directory at /distfiles.
#
# Usage: ci-manifest.sh CATEGORY/PACKAGE...
set -euo pipefail
# With no package, egencache below would regenerate every package's entries
[[ $# -gt 0 ]] || { echo "usage: ci-manifest.sh CATEGORY/PACKAGE..." >&2; exit 2; }

mkdir -p /etc/portage/repos.conf
cat > /etc/portage/repos.conf/irregularthanis.conf <<'EOF'
[irregularthanis]
location = /overlay
EOF

# Containers can't use Portage's sandboxes; nothing is built here
export FEATURES="-sandbox -usersandbox -ipc-sandbox -network-sandbox -pid-sandbox"
export DISTDIR=/distfiles

for cp in "$@"; do
	echo "::group::Manifest $cp"
	if [[ ${VERIFY:-0} == 1 ]]; then
		# Re-download the files of every version and hash them again, so the
		# workflow can compare the result with the committed Manifest
		for eb in "/overlay/$cp"/*.ebuild; do
			ebuild --force "$eb" manifest
		done
	else
		# Downloads the files of new versions and records their hashes.
		# Entries of versions already in the Manifest are kept without
		# downloading them again, and entries of removed versions are dropped.
		newest=$(find "/overlay/$cp" -maxdepth 1 -name '*.ebuild' | sort -V | tail -n1)
		ebuild "$newest" manifest
	fi
	echo "::endgroup::"
done

# mirror.cachyos.org answers 200 with an HTML page for files it doesn't
# have. Never let such a page into a Manifest: every package is zstd data.
bad=0
for f in /distfiles/*.tar.zst; do
	[[ -f $f ]] || continue
	if [[ $(head -c4 "$f" | od -An -tx1 | tr -d ' \n') != 28b52ffd ]]; then
		echo "::error::$(basename "$f") is not a package ($(stat -c %s "$f") bytes; the mirror probably doesn't have it)"
		bad=1
	fi
done
[[ $bad -eq 0 ]] || exit 1

echo "::group::Metadata cache"
# Only these packages; stale entries of their removed versions are deleted
egencache --update --repo irregularthanis --jobs "$(nproc)" "$@"
echo "::endgroup::"

chown -R "${HOST_UID:-0}:${HOST_GID:-0}" /overlay /distfiles
