#!/usr/bin/env bash
# ci.sh x11|wayland [case...]: what the CI jobs run, also locally. Downloads
# the overlay's xfce4-settings tarball (checked against the Manifest), builds
# the test image, builds "stock" (the tarball) and "patched" (the tarball plus
# the overlay's patch), and runs the cases against both. Writes results/ and
# a summary (also to the job summary in CI). Exits 1 if a check fails on
# patched; stock's results are the baseline the patch is compared with.
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
kind=${1:?usage: ci.sh x11|wayland [case...]}; shift
pkg=$(cd ../../../xfce-base/xfce4-settings && pwd)

ebuilds=("$pkg"/xfce4-settings-*.ebuild)
[[ ${#ebuilds[@]} == 1 ]] || { echo "expected one ebuild in $pkg" >&2; exit 1; }
p=$(basename "${ebuilds[0]}" .ebuild); P=${p%-r[0-9]*}; PV=${P#xfce4-settings-}
tarball=$P.tar.bz2
patch=$P-display-settings-mirror-of.patch
[[ -f $pkg/files/$patch ]] || { echo "no files/$patch" >&2; exit 1; }
sha=$(awk -v f="$tarball" '$1 == "DIST" && $2 == f { for (i = 3; i < NF; i++) if ($i == "SHA512") print $(i + 1) }' "$pkg/Manifest")
[[ -n $sha ]] || { echo "no SHA512 for $tarball in the Manifest" >&2; exit 1; }

dist=${DISTDIR:-$here/dist}; mkdir -p "$dist"
[[ -f $dist/$tarball ]] || curl -fsSL --max-time 300 --retry 2 -o "$dist/$tarball" "https://archive.xfce.org/src/xfce/xfce4-settings/${PV%.*}/$tarball"
echo "$sha  $dist/$tarball" | sha512sum -c --quiet

export IMAGE=${IMAGE:-xfce4-settings-ui:local} OPT_VOLUME=${OPT_VOLUME:-xfce4-settings-ui-opt}
docker build -q -t "$IMAGE" . >/dev/null
build() { # build <name> [patch]
	docker run --rm --cpus 2 --memory 4g -e JOBS="${JOBS:-2}" -v "$OPT_VOLUME":/opt \
		-v "$dist":/dist:ro -v "$pkg/files":/patches:ro -v "$here":/t:ro "$IMAGE" \
		/t/build.sh "$1" "/dist/$tarball" ${2:+"/patches/$2"}
}
build stock
build patched "$patch"

rm -rf results
case $kind in
	x11) ./run-x11.sh "stock patched" "$@"; dirs=(results/stock results/patched) ;;
	wayland) ./run-wl.sh stock; ./run-wl.sh patched; dirs=(results/wl-stock results/wl-patched) ;;
	*) echo "x11 or wayland" >&2; exit 1 ;;
esac

{
	echo "### xfce4-settings $PV UI tests, $kind"
	echo
	echo "| Build | Pass | Fail | Info |"
	echo "|---|---|---|---|"
	for d in "${dirs[@]}"; do
		echo "| ${d##*/} | $(cat "$d"/*.txt | grep -c ' PASS ') | $(cat "$d"/*.txt | grep -c ' FAIL ') | $(cat "$d"/*.txt | grep -c ' INFO ') |"
	done
	for d in "${dirs[@]}"; do
		fails=$(grep -l ' FAIL ' "$d"/*.txt || true)
		[[ -n $fails ]] || continue
		echo
		echo "Failed checks on ${d##*/}:"
		echo
		for f in $fails; do sed -n 's/^  FAIL /- '"$(basename "$f" .txt)"': /p' "$f"; done
	done
} | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"

if grep -q ' FAIL ' "${dirs[1]}"/*.txt; then
	echo "checks failed on patched" >&2
	exit 1
fi
