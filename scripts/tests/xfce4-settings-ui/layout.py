#!/usr/bin/env python3
"""Prints the active outputs as NAME WxH+X+Y, then 'overlap: A B' for every
two outputs that overlap without being a mirror (same origin and size).
Exit status 0. Reads xrandr."""
import re, subprocess
out = subprocess.run(["xrandr"], capture_output=True, text=True).stdout
g = {m[1]: tuple(map(int, m.groups()[1:])) for m in
     re.finditer(r"^(\S+) connected (?:primary )?(\d+)x(\d+)\+(\d+)\+(\d+)", out, re.M)}
for n in sorted(g):
    w, h, x, y = g[n]; print(f"{n} {w}x{h}+{x}+{y}")
names = sorted(g)
for i, a in enumerate(names):
    for b in names[i + 1:]:
        (aw, ah, ax, ay), (bw, bh, bx, by) = g[a], g[b]
        if g[a] == g[b]:
            continue
        if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
            print(f"overlap: {a} {b}")
