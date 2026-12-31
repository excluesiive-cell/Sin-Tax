"""The chosen button over an item in game = one Ctrl+C. One press, one copy, and only while the game is in front."""
import ctypes, ctypes.wintypes as wt, threading, time

GAME = 'Path of Exile 2'
BUTTONS = {'Middle mouse': 4, 'F6': 0x75, 'F7': 0x76, '` key': 0xC0, 'Mouse 4': 5, 'Mouse 5': 6}      # name -> Windows key code
CTRL, C = (0x11, 0x1D), (0x43, 0x2E)        # (key code, scan code)
user32 = ctypes.WinDLL('user32')            # our own copy, so these types can't upset anyone else's
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowTextW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
user32.GetAsyncKeyState.restype = ctypes.c_short


class KEY(ctypes.Structure):
    _fields_ = [('vk', wt.WORD), ('scan', wt.WORD), ('flags', wt.DWORD), ('time', wt.DWORD), ('extra', ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    _fields_ = [('type', wt.DWORD), ('key', KEY), ('pad', ctypes.c_ubyte * 8)]


def down(vk): return user32.GetAsyncKeyState(vk) < 0


def in_game():
    b = ctypes.create_unicode_buffer(64); user32.GetWindowTextW(user32.GetForegroundWindow(), b, 64)
    return b.value == GAME


def press(key, up=False):
    e = INPUT(1, KEY(key[0], key[1], 2 if up else 0, 0, 0)); user32.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))


def copy():
    held = down(CTRL[0])        # already holding Ctrl? then leave it alone
    try:
        if not held: press(CTRL); time.sleep(.02)
        press(C); time.sleep(.03)
    finally:
        press(C, True)
        if not held: time.sleep(.01); press(CTRL, True)


def watch(button):
    """button() names the one to listen for ('Off' for none). Runs in the background."""
    def loop():
        was = True      # held while starting doesn't count
        while True:
            vk = BUTTONS.get(button()); now = bool(vk) and down(vk)
            if now and not was and in_game(): copy()
            was = now; time.sleep(.01 if vk else .3)
    threading.Thread(target=loop, daemon=True).start()
