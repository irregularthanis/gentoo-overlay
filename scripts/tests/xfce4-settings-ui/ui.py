#!/usr/bin/env python3
"""Drives xfce4-display-settings through AT-SPI.
  ui.py tree                      dump the dialog's widgets
  ui.py combo <label> <item>      choose <item> in the combo box after <label>
  ui.py click <name>              press the button / check box named <name>
  ui.py state <name>              print a check box's state
  ui.py combo-items <label>       list the items, with sensitivity
  ui.py output <name>             select output <name> (DUMMY1, ...) in the dialog
  ui.py drag <x> <y> <dx> <dy>    drag the output at layout point (x, y) by
                                  (dx, dy) layout pixels, mapped onto the preview
                                  the way main.c paints it; the layout's total
                                  size is read from xrandr
  ui.py buttons                   list every showing button of the application
  ui.py radio <text> [state]      press the quick-setup popup's radio button above
                                  the label or combo box containing <text> ("Mirror",
                                  "Extend", "Only DUMMY0"), or with "state" print
                                  whether it is sensitive and checked
"""
import sys, time
import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi

def app(name="xfce4-display-settings", wait=10):
    for _ in range(wait * 10):
        d = Atspi.get_desktop(0)
        for i in range(d.get_child_count()):
            a = d.get_child_at_index(i)
            if a and a.get_name() == name:
                return a
        time.sleep(0.1)
    sys.exit(f"{name} not on the accessibility bus")

def walk(node, depth=0):
    yield node, depth
    for i in range(node.get_child_count()):
        c = node.get_child_at_index(i)
        if c is not None:
            yield from walk(c, depth + 1)

def showing(n):
    return n.get_state_set().contains(Atspi.StateType.SHOWING)

def find(role, name):
    for n, _ in walk(app()):
        if n.get_role_name() == role and n.get_name().replace("_", "") == name and showing(n):
            return n
    sys.exit(f"no {role} '{name}'")

def combo_after(label):
    """The combo box labelled by <label> (GTK labels it through LABELLED_BY)."""
    for n, _ in walk(app()):
        if n.get_role_name() == "combo box" and showing(n):
            for r in n.get_relation_set():
                if r.get_relation_type() == Atspi.RelationType.LABELLED_BY:
                    if r.get_target(0).get_name().replace("_", "").rstrip(":") == label:
                        return n
    sys.exit(f"no combo box labelled '{label}'")

def items(combo):
    menu = combo.get_child_at_index(0)
    return [menu.get_child_at_index(i) for i in range(menu.get_child_count())]

MARGIN = 16  # main.c

def canvas():
    """The preview (FooScrollArea): the first showing panel under the notebook
    page that has no children, the largest one."""
    best = None
    for n, _ in walk(app()):
        if n.get_role_name() in ("panel", "drawing area") and showing(n) and n.get_child_count() == 0:
            e = n.get_extents(Atspi.CoordType.SCREEN)
            if best is None or e.width * e.height > best.width * best.height:
                best = e
    return best

def total_size():
    import re, subprocess
    w = h = 0
    for m in re.finditer(r" connected (?:primary )?(\d+)x(\d+)\+(\d+)\+(\d+)",
                         subprocess.run(["xrandr"], capture_output=True, text=True).stdout):
        ow, oh, ox, oy = map(int, m.groups())
        w, h = max(w, ox + ow), max(h, oy + oh)
    return w, h

def to_screen(x, y):
    import math
    c = canvas(); tw, th = total_size()
    vw, vh = c.width - 2 * MARGIN, c.height - 2 * MARGIN
    scale = min(vw / tw, vh / th)
    return (c.x + math.ceil(x * scale + MARGIN + (vw - tw * scale) / 2),
            c.y + math.ceil(y * scale + MARGIN + (vh - th * scale) / 2), scale)

cmd = sys.argv[1]
if cmd == "tree":
    for n, d in walk(app()):
        if showing(n) or d < 2:
            print("  " * d + f"{n.get_role_name()}: {n.get_name()!r}")
elif cmd == "combo-items":
    for it in items(combo_after(sys.argv[2])):
        s = it.get_state_set()
        print(f"{it.get_name()!r} sensitive={s.contains(Atspi.StateType.SENSITIVE)}"
              f" selected={s.contains(Atspi.StateType.SELECTED)}")
elif cmd == "combo":
    c = combo_after(sys.argv[2])
    for i, it in enumerate(items(c)):
        if it.get_name() == sys.argv[3]:
            c.select_child(i) if False else it.get_action_iface().do_action(0)
            break
    else:
        sys.exit(f"no item '{sys.argv[3]}'")
elif cmd == "click":
    n = None
    for role in ("check box", "push button", "button", "toggle button", "radio button"):
        try:
            n = find(role, sys.argv[2]); break
        except SystemExit:
            pass
    if n is None:
        sys.exit(f"nothing named '{sys.argv[2]}'")
    n.get_action_iface().do_action(0)
elif cmd == "radio":
    # The quick-setup popup's radio buttons have no names: each is found by
    # the label or combo box under it, at the same x
    showing_nodes = [n for n, _ in walk(app()) if showing(n)]
    under = [n for n in showing_nodes if n.get_role_name() in ("label", "combo box")
             and sys.argv[2].lower() in n.get_name().lower()]
    if not under:
        sys.exit(f"no label or combo box '{sys.argv[2]}'")
    x = under[0].get_extents(Atspi.CoordType.SCREEN).x
    radios = [n for n in showing_nodes if n.get_role_name() == "radio button"
              and n.get_extents(Atspi.CoordType.SCREEN).x == x]
    if not radios:
        sys.exit(f"no radio button above '{sys.argv[2]}'")
    n = radios[0]
    if len(sys.argv) > 3:
        st = n.get_state_set()
        print(("sensitive" if st.contains(Atspi.StateType.SENSITIVE) else "insensitive") + " " +
              ("checked" if st.contains(Atspi.StateType.CHECKED) else "unchecked"))
    else:
        n.get_action_iface().do_action(0)
elif cmd == "state":
    n = find("check box", sys.argv[2]); s = n.get_state_set()
    print("checked" if s.contains(Atspi.StateType.CHECKED) else
          "inconsistent" if s.contains(Atspi.StateType.INDETERMINATE) else "unchecked")
elif cmd == "output":
    for n, _ in walk(app()):
        # The output selector is the only combo box without a label
        if n.get_role_name() == "combo box" and showing(n) and not any(
                r.get_relation_type() == Atspi.RelationType.LABELLED_BY for r in n.get_relation_set()):
            for i, it in enumerate(items(n)):
                if it.get_name().endswith(" - " + sys.argv[2]):
                    it.get_action_iface().do_action(0)
                    sys.exit(0)
    sys.exit(f"no output {sys.argv[2]}")
elif cmd == "drag":
    import subprocess
    x, y, dx, dy = map(int, sys.argv[2:6])
    sx, sy, scale = to_screen(x, y)
    steps = 10
    cmds = ["xdotool", "mousemove", str(sx), str(sy), "sleep", "0.2", "mousedown", "1", "sleep", "0.2"]
    for i in range(1, steps + 1):
        cmds += ["mousemove", str(round(sx + dx * scale * i / steps)),
                 str(round(sy + dy * scale * i / steps)), "sleep", "0.05"]
    cmds += ["sleep", "0.2", "mouseup", "1"]
    subprocess.run(cmds, check=True)
elif cmd == "buttons":
    for n, _ in walk(app()):
        if n.get_role_name() in ("push button", "button") and showing(n):
            print(repr(n.get_name()))
