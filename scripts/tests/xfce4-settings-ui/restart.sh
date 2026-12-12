#!/bin/sh
# restart.sh <version>: a fresh X11 session with /opt/<version>, the dialog open
cd "$(dirname "$0")" || exit 1
docker rm -f xfce4-settings-ui-x11 >/dev/null 2>&1
docker run -d --name xfce4-settings-ui-x11 --cpus 2 --memory 4g -e V="$1" -e LAYOUT="${LAYOUT:-}" -v "${OPT_VOLUME:-xfce4-settings-ui-opt}":/opt -v "$PWD":/t:ro "${IMAGE:-xfce4-settings-ui:local}" /t/x11-session.sh >/dev/null
sleep 5
docker exec -d xfce4-settings-ui-x11 sh -c '. /tmp/env; exec xfce4-display-settings >/tmp/dialog.log 2>&1'
sleep 3
