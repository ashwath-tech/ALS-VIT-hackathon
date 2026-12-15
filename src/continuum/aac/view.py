"""Original Continuum pictograms. Coordinates and artwork dedicated to CC0 1.0."""

from .board import boxes, neutral_radii
from .runtime import WINDOWS

BG = "#0c1623"
INK = "#f5f9ff"
MUTED = "#b5c5d9"
MINT = "#7ef0ca"
GOLD = "#ffda76"
COLORS = ("#ff938a", "#7cd8ff", "#c1afff", MINT)


def icon(c, name, x, y, scale, color):
    def coords(*values):
        return [v * scale + (x if i % 2 == 0 else y) for i, v in enumerate(values)]

    def line(*values, smooth=False):
        c.create_line(
            *coords(*values),
            width=5 * scale,
            fill=color,
            capstyle="round",
            joinstyle="round",
            smooth=smooth,
        )

    if name == "bell":
        line(
            -31,
            20,
            -30,
            15,
            -22,
            7,
            -22,
            -21,
            0,
            -34,
            22,
            -21,
            22,
            7,
            30,
            15,
            31,
            20,
            smooth=True,
        )
        line(-31, 20, 31, 20)
        line(-7, 29, 0, 36, 7, 29, smooth=True)
        line(0, -30, 0, -35)
    elif name == "cup":
        line(-26, -31, 26, -31, 18, 31, -18, 31, -26, -31)
        line(-22, -3, -12, -10, 12, 4, 22, -3, smooth=True)
    elif name == "bed":
        line(-38, -27, -38, 26)
        line(-38, 12, 38, 12, 38, 26)
        line(-35, 0, -12, 0, -12, -16, 23, -16, 38, -12, 38, 12)
        c.create_oval(*coords(-32, -18, -21, -7), fill=color, outline="")
    elif name == "toilet":
        line(-33, -5, -33, -31, -11, -31, -11, -5)
        line(-33, -5, 33, -5, 26, 8, 12, 18, -10, 18, -26, 8, -33, -5,
             smooth=True)
        line(-9, 18, -13, 31, 19, 31, 12, 18)


def draw(
    c,
    size,
    tiles,
    mode,
    status,
    last,
    selected,
    gaze,
    menu,
    audio,
    monitor="Cue monitoring off",
    notice="",
    question=None,
):
    c.delete("all")
    w, h = size

    def text(x, y, value, px, color=INK, anchor="center", weight="bold"):
        c.create_text(
            x,
            y,
            text=value,
            fill=color,
            anchor=anchor,
            font=("Segoe UI" if WINDOWS else "DejaVu Sans", -int(px), weight),
        )

    text(22, 20, question or mode, 19, GOLD if question else MINT, "w")
    text(22, 45, status, 15, INK, "w", "normal")
    text(
        w - 22,
        20,
        (
            "F1 Eyes   F2 Buttons   F3 Voice   F12 Help"
            if question
            else (
                "F5 Recalibrate    F2 Buttons    F3 Voice    F8 Settings    F12 Help"
                if gaze
                else "F1 Eyes     F2 Buttons     F3 Voice     F8 Settings     F12 Help"
            )
        ),
        14,
        MUTED,
        "e",
    )
    text(w - 22, 45, audio + "    /    " + monitor, 13, MUTED, "e", "normal")
    for i, (a, b, d, e) in enumerate(boxes(size)):
        tile = tiles[i]
        label, symbol = tile["label"], tile["icon"]
        if tile["id"] == 4:
            # This substitution is visual only. The controller owns the action.
            label, symbol = "Bathroom", "toilet"
        mid, cy = (a + d) / 2, (b + e) / 2
        accent = COLORS[i]
        active = gaze and gaze.candidate == i + 1 and gaze.progress >= 0.2
        chosen = selected == i + 1
        border = GOLD if active else MINT if chosen else "#334962"
        c.create_rectangle(
            a,
            b,
            d,
            e,
            fill="#16493f" if chosen else "#192c41",
            outline=border,
            width=5 if active or chosen else 2,
        )
        text(a + 24, b + 24, str(i + 1), 28, accent)
        if chosen:
            text(d - 18, b + 24, "✓  Selected", 16, MINT, "e")
        scale = min((e - b) / 175, (d - a) / 350, 2)
        if not menu:
            icon(c, symbol, mid, cy - 25 * scale, scale, accent)
        text(
            mid,
            cy if menu else cy + 40 * scale,
            menu[i] if menu else label,
            36 * scale,
        )
        if active:
            c.create_rectangle(
                a + 4,
                e - 13,
                a + 4 + (d - a - 8) * gaze.progress,
                e - 4,
                fill=GOLD,
                outline="",
            )
    text(24, h - 45, mode.split(" · ")[0] if question else "MESSAGE", 14, MUTED, "w")
    text(120, h - 45, last["phrase"] if last else "Choose a tile", 21, INK, "w")
    text(24, h - 18, notice, 15, GOLD, "w")
    if gaze:
        if gaze.phase in ("Verifying", "Ready", "Neutral", "Failed"):
            rx, ry = neutral_radii(size)
            c.create_oval(
                w / 2 - rx,
                h / 2 - ry,
                w / 2 + rx,
                h / 2 + ry,
                fill=BG,
                outline="#526984",
                width=2,
            )
        target = gaze.target
        if gaze.phase == "Verifying":
            digit = gaze.prompts[0]
            if digit:
                a, b, d, e = boxes(size)[digit - 1]
                target = ((a + d) / 2, (b + e) / 2)
            else:
                target = w / 2, h / 2
        elif gaze.phase == "Neutral":
            target = w / 2, h / 2
        if target:
            x, y = target
            if gaze.phase == "Verifying" and gaze.progress:
                c.create_arc(
                    x - 28,
                    y - 28,
                    x + 28,
                    y + 28,
                    start=90,
                    extent=-359 * gaze.progress,
                    style="arc",
                    outline=MINT,
                    width=5,
                )
            for radius, color in ((21, BG), (17, GOLD), (8, BG), (4, INK)):
                c.create_oval(
                    x - radius,
                    y - radius,
                    x + radius,
                    y + radius,
                    fill=color,
                    outline="",
                )
