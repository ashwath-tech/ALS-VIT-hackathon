"""Normalize focused Tk events while keeping OS-specific calls isolated."""

from .runtime import WINDOWS

if WINDOWS:
    import ctypes

    user = ctypes.windll.user32

SYMBOLS = {
    **{str(n): 48 + n for n in range(1, 5)},
    **{f"KP_{n}": 96 + n for n in range(1, 5)},
    **{f"F{n}": 111 + n for n in (1, 2, 3, 5, 6, 8, 9, 12)},
    "Escape": 27,
    "space": 32,
}


def key(event):
    return event.keycode if WINDOWS else SYMBOLS.get(event.keysym)


def modified(event):
    if WINDOWS:
        return any(user.GetKeyState(v) & 0x8000 for v in (16, 17, 18, 91, 92))
    # X11 Shift, Control, Alt, Super and AltGr. Allow Caps Lock and Num Lock.
    return bool(event.state & 0xCD)


def held_on_focus(keys):
    if WINDOWS:
        return {k for k in keys.watched if user.GetAsyncKeyState(k) & 0x8000}
    # Retain previously held buttons until a fresh key-up is observed.
    return keys.held


def dpi(canvas):
    if WINDOWS:
        return user.GetDpiForWindow(canvas.winfo_id())
    return round(canvas.winfo_fpixels("1i"), 1)


def configure():
    if WINDOWS:
        user.SetProcessDpiAwarenessContext(-4)
