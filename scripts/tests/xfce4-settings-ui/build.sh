#!/bin/sh
# build.sh <name> <tarball> [patch]: builds xfce4-settings from a release
# tarball, with the patch applied if one is given, into /opt/<name>. Runs in
# the test container.
set -eu
name=$1 tarball=$2 patch=${3:-}
rm -rf "/build/$name" && mkdir -p "/build/$name"
tar -xjf "$tarball" -C "/build/$name" --strip-components=1
cd "/build/$name"
if [ -n "$patch" ]; then patch -p1 --quiet < "$patch"; fi
{ ./configure --prefix="/opt/$name" --enable-xrandr --enable-wayland CFLAGS="-O1 -g -Wall" \
    && make -j"${JOBS:-2}" && make install; } > "/build/$name.log" 2>&1 \
    || { tail -40 "/build/$name.log"; exit 1; }
echo "$name: built, $(grep -c 'warning:' "/build/$name.log") compiler warnings"
