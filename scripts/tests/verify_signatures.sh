#!/usr/bin/env bash
# Check that every EAC kernel and systemd-boot package file in a directory is
# signed by the CachyOS EAC CA, using the same check as `cachyos-eac setup`.
# The CA is downloaded from CachyOS and must match the fingerprint pinned in
# the signing-key ebuild.
#
# Usage: scripts/tests/verify_signatures.sh DISTDIR
# The bump workflow runs this on the files it just downloaded, so a release
# signed with a different key fails CI instead of becoming a pull request.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
TOOL=$ROOT/app-admin/cachyos-eac-tools/files/cachyos-eac
DISTDIR=${1:?usage: $0 DISTDIR}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# shellcheck source=/dev/null
source <(sed -e 's#^CONF=.*#CONF=/nonexistent#' -e '/^case \${1:-} in/,$d' "$TOOL")
set +e

# The CA, from the newest signing-key ebuild's package, checked against its pin
key_ebuild=$(find "$ROOT/app-crypt/cachyos-eac-signing-key" -name '*.ebuild' | sort -V | tail -n1)
want_fpr=$(sed -n 's/^CA_FPR="\(.*\)"$/\1/p' "$key_ebuild")
key_url=$(python3 -I - "$ROOT" <<'EOF'
import importlib.util, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("bump", root / "scripts/bump.py")
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
cp = "app-crypt/cachyos-eac-signing-key"; pn = cp.split("/")[1]
pv = max((p.stem[len(pn) + 1:] for p in (root / cp).glob(f"{pn}-*.ebuild")), key=b.vkey)
print(b.upstream_urls(cp, pv)[0])
EOF
)
mkdir -p "$WORK/key"
if ! curl -fsSL --max-time 300 --retry 2 -A irregularthanis-overlay-tests -o "$WORK/key.tar.zst" "$key_url" ||
   ! tar --zstd -xf "$WORK/key.tar.zst" -C "$WORK/key"; then
	echo "FAIL could not fetch $key_url"; exit 1
fi
CA=$WORK/key/usr/share/cachyos-eac/cachyos-eac-ca.crt
fpr=$(openssl x509 -in "$CA" -noout -fingerprint -sha256); fpr=${fpr#*=}
[[ -n $want_fpr && $fpr == "$want_fpr" ]] || { echo "FAIL CA fingerprint $fpr, ebuild pins $want_fpr"; exit 1; }
echo "ok   CA fingerprint matches the signing-key ebuild"
# The .der is what sbctl enrolls into db: the same certificate as the .crt
if ! openssl x509 -in "$CA" -outform DER | cmp -s - "${CA%.crt}.der"; then
	echo "FAIL ${CA%.crt}.der is not the pinned CA certificate"; exit 1
fi
echo "ok   the CA's .der is the pinned certificate"

checked=0 failed=0
for f in "$DISTDIR"/cachyos-eac-kernel-bin-*.tar.zst "$DISTDIR"/systemd-boot-cachyos-signed-bin-*.tar.zst; do
	[[ -f $f ]] || continue
	out=$WORK/x; rm -rf "$out"; mkdir -p "$out"
	tar --zstd -xf "$f" -C "$out" --wildcards 'usr/lib/modules/*/vmlinuz' 'usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed' 2>/dev/null
	img=$(find "$out" -type f \( -name vmlinuz -o -name 'systemd-bootx64.efi.signed' \) | head -n1)
	if [[ -z $img ]]; then
		echo "FAIL $(basename "$f"): no vmlinuz or systemd-boot image inside"; failed=$((failed + 1)); continue
	fi
	checked=$((checked + 1))
	if ( signed_by_ca "$img" ) >/dev/null 2>&1; then
		echo "ok   $(basename "$f"): ${img#"$out"/} signed by the CachyOS EAC CA only"
	else
		echo "FAIL $(basename "$f"): ${img#"$out"/} is not signed by the CachyOS EAC CA alone"
		failed=$((failed + 1))
	fi
done

echo
echo "$checked image(s) checked, $failed failed"
[[ $checked -gt 0 && $failed -eq 0 ]]
