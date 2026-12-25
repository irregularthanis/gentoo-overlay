#!/bin/sh
# restart-wl.sh <version>: a fresh Wayland session laid out like the X11 one, dialog open.
# LAYOUT=three or LAYOUT=origin as on X11 (README.md, Layouts).
#   C = HEADLESS-3 1680x1200 at 0,0; A = HEADLESS-2 1920x1080 at 1680,0; B = HEADLESS-1 at 3600,0
cd "$(dirname "$0")" || exit 1
docker rm -f xfce4-settings-ui-wl >/dev/null 2>&1
docker run -d --name xfce4-settings-ui-wl --cpus 2 --memory 4g -e V="$1" -v "${OPT_VOLUME:-xfce4-settings-ui-opt}":/opt -v "$PWD":/t:ro "${IMAGE:-xfce4-settings-ui:local}" /t/wl-session.sh >/dev/null
sleep 5
# labwc leaves an output automatically placed until a configuration changes its
# position, and moves such outputs right of the others on every layout change.
# Move every output away and back so all three keep the positions they're given.
docker exec xfce4-settings-ui-wl sh -c '. /tmp/env; wlr-randr --output HEADLESS-3 --pos 10000,5000 --output HEADLESS-2 --pos 14000,5000 --output HEADLESS-1 --pos 18000,5000'
sleep 1
case ${LAYOUT:-} in
	# All three 1920x1080, side by side (A 0,0, B 1920,0, C 3840,0): any output can mirror any other
	three) layout='--output HEADLESS-2 --custom-mode 1920x1080 --pos 0,0 --output HEADLESS-1 --custom-mode 1920x1080 --pos 1920,0 --output HEADLESS-3 --custom-mode 1920x1080 --pos 3840,0' ;;
	# The pair at the origin (A 0,0, B 1920,0), C 1680x1200 at 3840,0
	origin) layout='--output HEADLESS-2 --custom-mode 1920x1080 --pos 0,0 --output HEADLESS-1 --custom-mode 1920x1080 --pos 1920,0 --output HEADLESS-3 --custom-mode 1680x1200 --pos 3840,0' ;;
	*) layout='--output HEADLESS-3 --custom-mode 1680x1200 --pos 0,0 --output HEADLESS-2 --custom-mode 1920x1080 --pos 1680,0 --output HEADLESS-1 --custom-mode 1920x1080 --pos 3600,0' ;;
esac
docker exec xfce4-settings-ui-wl sh -c ". /tmp/env; wlr-randr $layout"
sleep 1
docker exec -d xfce4-settings-ui-wl sh -c '. /tmp/env; exec xfce4-display-settings >/tmp/dialog.log 2>&1'
sleep 4
