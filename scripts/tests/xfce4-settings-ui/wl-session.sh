#!/bin/sh
# Wayland session for the tests: labwc's headless backend with three outputs
# (HEADLESS-1..3, 1920x1080), D-Bus with xfconfd and the accessibility bus,
# and xfsettingsd from /opt/$V. Writes the environment to /tmp/env.
set -eu
V=${V:-patched}
export XDG_RUNTIME_DIR=/tmp/xdg; mkdir -m 700 $XDG_RUNTIME_DIR
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=3 WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
eval "$(dbus-launch --sh-syntax)"
/usr/libexec/at-spi-bus-launcher --launch-immediately >/dev/null 2>&1 &
labwc >/tmp/labwc.log 2>&1 &
for _ in $(seq 50); do [ -S $XDG_RUNTIME_DIR/wayland-0 ] && break; sleep 0.1; done
export WAYLAND_DISPLAY=wayland-0 GDK_BACKEND=wayland
cat > /tmp/env <<EOT
export XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR WAYLAND_DISPLAY=wayland-0 GDK_BACKEND=wayland GTK_MODULES=gail:atk-bridge NO_AT_BRIDGE=0 DBUS_SESSION_BUS_ADDRESS='$DBUS_SESSION_BUS_ADDRESS' V=$V PATH=/opt/$V/bin:\$PATH
EOT
/usr/lib/x86_64-linux-gnu/xfce4/xfconf/xfconfd >/tmp/xfconfd.log 2>&1 &
sleep 1
XFSETTINGSD_DEBUG=displays /opt/$V/bin/xfsettingsd --replace --no-daemon >/tmp/xfsettingsd.log 2>&1 &
echo "session up ($V)"
exec sleep infinity
