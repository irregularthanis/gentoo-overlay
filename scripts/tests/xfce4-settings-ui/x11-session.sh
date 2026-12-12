#!/bin/sh
# X11 session for the tests: Xorg's dummy driver with three connected outputs
# laid out like the reporter's desktop, a D-Bus session with xfconfd and the
# accessibility bus, and xfsettingsd from /opt/$V (stock or patched).
#   A = DUMMY0 1920x1080            (main monitor)
#   B = DUMMY1 1920x1080            (capture card, to mirror A)
#   C = DUMMY2 1680x1200            (extended, left of A; the dummy driver
#                                    can't rotate, so C differs in size)
# 1680x1200 is a custom mode only C has, so A and B can't mirror C.
# LAYOUT=origin puts the pair at the origin instead: A 0,0, B 1920,0, C 3840,0.
# LAYOUT=three gives C 1920x1080 too (A 0,0, B 1920,0, C 3840,0), so all three can mirror.
# Writes the session's environment to /tmp/env for `docker exec`.
set -eu
V=${V:-patched}
export DISPLAY=:5 NO_AT_BRIDGE=0 GTK_MODULES=gail:atk-bridge
Xorg :5 -noreset -config /t/xorg-dummy.conf -logfile /tmp/xorg.log >/dev/null 2>&1 &
for _ in $(seq 50); do xrandr >/dev/null 2>&1 && break; sleep 0.1; done
# A dummy output is connected from its first mode set on
xrandr --newmode 1680x1200c 146.25 1680 1784 1960 2240 1200 1203 1209 1245 -hsync +vsync
xrandr --addmode DUMMY2 1680x1200c
xrandr --addmode DUMMY1 1920x1080
if [ "${LAYOUT:-}" = three ]; then
	# All three 1920x1080, side by side: C can mirror A too
	xrandr --addmode DUMMY2 1920x1080
	xrandr --output DUMMY0 --mode 1920x1080 --pos 0x0 --primary \
	       --output DUMMY1 --mode 1920x1080 --pos 1920x0 \
	       --output DUMMY2 --mode 1920x1080 --pos 3840x0
elif [ "${LAYOUT:-}" = origin ]; then
	xrandr --output DUMMY0 --mode 1920x1080 --pos 0x0 --primary \
	       --output DUMMY1 --mode 1920x1080 --pos 1920x0 \
	       --output DUMMY2 --mode 1680x1200c --pos 3840x0
else
	xrandr --output DUMMY2 --mode 1680x1200c --pos 0x0 \
	       --output DUMMY0 --mode 1920x1080 --pos 1680x0 --primary \
	       --output DUMMY1 --mode 1920x1080 --pos 3600x0
fi
eval "$(dbus-launch --sh-syntax)"
/usr/libexec/at-spi-bus-launcher --launch-immediately >/dev/null 2>&1 &
gsettings set org.gnome.desktop.interface toolkit-accessibility true 2>/dev/null || true
cat > /tmp/env <<EOT
export DISPLAY=$DISPLAY LAYOUT=${LAYOUT:-} DBUS_SESSION_BUS_ADDRESS='$DBUS_SESSION_BUS_ADDRESS' GTK_MODULES=$GTK_MODULES NO_AT_BRIDGE=0 V=$V PATH=/opt/$V/bin:\$PATH
EOT
/usr/lib/x86_64-linux-gnu/xfce4/xfconf/xfconfd >/tmp/xfconfd.log 2>&1 &
sleep 1
XFSETTINGSD_DEBUG=displays /opt/$V/bin/xfsettingsd --replace --no-daemon >/tmp/xfsettingsd.log 2>&1 &
echo "session up ($V)"
exec sleep infinity
