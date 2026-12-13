# Test environment for the xfce4-settings UI tests: Xfce's own CI image (Xfce
# 4.21 development stack, pinned) plus virtual displays and UI automation.
FROM xfce/xfce-build@sha256:67aa6e9d03532130448ab796e31aecc00ec9d37de78f47d404968b0f16317cf4
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      xserver-xorg-core xserver-xorg-video-dummy xdotool x11-xserver-utils x11-apps imagemagick \
      labwc wlr-randr grim dbus-x11 at-spi2-core python3-gi gir1.2-atspi-2.0 gir1.2-gtk-3.0 patch \
    && rm -rf /var/lib/apt/lists/*
