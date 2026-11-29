#!/usr/bin/python3
"""YubiKey OATH codes on the Cardputer Zero screen.

Reads the TOTP/HOTP accounts stored on a YubiKey (the ones Yubico
Authenticator shows) over CCID through pcscd, with python3-ykman.
"""

import os
import select
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import evdev  # noqa: E402
import pygame  # noqa: E402

from ykman.device import list_all_devices  # noqa: E402
from yubikit.core.smartcard import SmartCardConnection  # noqa: E402
from yubikit.oath import OathSession, OATH_TYPE  # noqa: E402

W, H = 320, 170
KEYBOARD = "/dev/input/by-path/platform-3f804000.i2c-event"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
BG, FG, DIM, ACC, WARN = (0, 0, 0), (220, 220, 220), (110, 110, 110), (0, 230, 120), (255, 170, 0)
NAV = {"KEY_UP": "up", "KEY_F": "up", "KEY_DOWN": "down", "KEY_X": "down",
       "KEY_ENTER": "enter", "KEY_SPACE": "enter", "KEY_ESC": "esc", "KEY_GRAVE": "esc",
       "KEY_BACKSPACE": "back", "KEY_R": "r"}
ROWS = 4


class Screen:
    def __init__(self):
        dev = next(p for p in ("/dev/fb_lcd", "/dev/fb0") if os.path.exists(p))
        self.fd = os.open(dev, os.O_WRONLY)
        self.s = pygame.Surface((W, H), depth=16)
        self.small = pygame.font.Font(FONT, 12)
        self.mid = pygame.font.Font(FONT, 15)
        self.huge = pygame.font.Font(BOLD, 48)

    def text(self, font, txt, x, y, color=FG):
        self.s.blit(font.render(txt, True, color), (x, y))

    def show(self):
        os.pwrite(self.fd, self.s.get_buffer().raw, 0)


class Keys:
    def __init__(self):
        self.dev = evdev.InputDevice(KEYBOARD)
        self.shift = False

    def read(self, timeout, text=False):
        out = []
        if not select.select([self.dev.fd], [], [], timeout)[0]:
            return out
        for e in self.dev.read():
            if e.type != evdev.ecodes.EV_KEY:
                continue
            name = evdev.ecodes.KEY.get(e.code)
            if isinstance(name, (list, tuple)):
                name = name[0]
            if name in ("KEY_LEFTSHIFT", "KEY_RIGHTSHIFT"):
                self.shift = e.value != 0
            if e.value != 1 or not name:
                continue
            if text:
                k = name[4:]
                if name in ("KEY_ENTER", "KEY_ESC", "KEY_BACKSPACE"):
                    out.append(NAV[name])
                elif len(k) == 1 and (k.isalpha() or k.isdigit()):
                    out.append(k if self.shift or k.isdigit() else k.lower())
                elif name == "KEY_SPACE":
                    out.append(" ")
            elif name in NAV:
                out.append(NAV[name])
        return out


def label(cred):
    return f"{cred.issuer}: {cred.name}" if cred.issuer else cred.name


def find_key():
    try:
        for dev, info in list_all_devices():
            return dev, info
    except Exception:
        pass
    return None, None


def main():
    pygame.font.init()
    scr, keys = Screen(), Keys()
    log("start")
    password = None
    sel = top = 0
    msg = ""
    while True:
        dev, info = find_key()
        if not dev:
            scr.s.fill(BG)
            scr.text(scr.mid, "Insert YubiKey", 10, 40, ACC)
            scr.text(scr.small, "USB switch to HOST, key in the left", 10, 75, DIM)
            scr.text(scr.small, "USB-C (adapter for USB-A keys).", 10, 92, DIM)
            scr.text(scr.small, "Esc: quit", 10, 145, DIM)
            scr.show()
            if "esc" in keys.read(1.5):
                return
            continue
        try:
            with dev.open_connection(SmartCardConnection) as conn:
                session = OathSession(conn)
                if session.locked:
                    if password is None:
                        password = ask_password(scr, keys, msg)
                        if password is None:
                            return
                    try:
                        session.validate(session.derive_key(password))
                    except Exception:
                        password, msg = None, "Wrong password"
                        continue
                msg = ""
                codes = dict(session.calculate_all())
                creds = sorted(codes, key=lambda c: label(c).lower())
                serial = info.serial if info else None
                zoom = False
                toast, toast_until = "", 0.0
                while True:
                    now = time.time()
                    expiry = min((c.valid_to for c in codes.values() if c), default=now + 30)
                    if now >= expiry:
                        codes.update(session.calculate_all())
                        expiry = max(min((c.valid_to for c in codes.values() if c), default=0), now + 1)
                    if creds:
                        sel = max(0, min(sel, len(creds) - 1))
                        top = max(min(top, sel), sel - ROWS + 1)
                    if zoom and creds:
                        draw_zoom(scr, creds, codes, sel, expiry - now)
                    else:
                        draw_list(scr, creds, codes, sel, top, expiry - now, serial,
                                  banner=toast if now < toast_until else "")
                    for k in keys.read(0.25):
                        log(f"key {k}")
                        if k in ("esc", "back"):
                            if zoom:
                                zoom = False
                                continue
                            return
                        if k == "up" and creds:
                            sel = (sel - 1) % len(creds)
                        elif k == "down" and creds:
                            sel = (sel + 1) % len(creds)
                        elif k == "r":
                            codes = dict(session.calculate_all())
                            toast, toast_until = "Codes refreshed", time.time() + 1.2
                        elif k == "enter" and creds:
                            c = creds[sel]
                            if codes.get(c) is None:
                                draw_list(scr, creds, codes, sel, top, expiry - now, serial,
                                          banner="Touch your YubiKey" if c.touch_required
                                          or c.oath_type == OATH_TYPE.TOTP else "Calculating")
                                try:
                                    codes[c] = session.calculate_code(c)
                                except Exception as e:
                                    log(f"calculate {e!r}")
                            zoom = not zoom
        except Exception as e:
            log(f"session {e!r}")
            time.sleep(0.5)  # key pulled out or busy; rescan


def log(line):
    try:
        with open("/tmp/yubiotp.log", "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {line}\n")
    except OSError:
        pass


def draw_zoom(scr, creds, codes, sel, remaining):
    c = creds[sel]
    scr.s.fill(BG)
    scr.text(scr.mid, (c.issuer or c.name)[:30], 8, 8, FG)
    if c.issuer:
        scr.text(scr.small, c.name[:42], 8, 30, DIM)
    code = codes.get(c)
    txt = code.value if code else "------"
    if len(txt) == 6:
        txt = txt[:3] + " " + txt[3:]
    big = scr.huge.render(txt, True, ACC)
    scr.s.blit(big, ((W - big.get_width()) // 2, 58))
    frac = max(0.0, min(1.0, remaining / (c.period or 30)))
    pygame.draw.rect(scr.s, WARN if remaining < 6 else ACC, (0, 122, int(W * frac), 4))
    scr.text(scr.small, f"{int(remaining)}s", 8, 132, DIM)
    scr.text(scr.small, "Esc/Enter: back to list", 8, 152, DIM)
    scr.show()


def draw_list(scr, creds, codes, sel, top, remaining, serial, banner=""):
    scr.s.fill(BG)
    head = f"YubiKey {serial}" if serial else "YubiKey"
    scr.text(scr.small, head, 6, 3, DIM)
    pos = f"{sel + 1}/{len(creds)}" if creds else "0"
    scr.text(scr.small, pos, W - 8 - scr.small.size(pos)[0], 3, DIM)
    frac = max(0.0, min(1.0, remaining / 30))
    pygame.draw.rect(scr.s, WARN if remaining < 6 else ACC, (0, 18, int(W * frac), 3))
    if not creds:
        scr.text(scr.mid, "No OATH accounts on this key", 10, 70)
    for i, c in enumerate(creds[top:top + ROWS]):
        y = 26 + i * 32
        idx = top + i
        on = idx == sel
        if on:
            pygame.draw.rect(scr.s, ACC, (0, y - 1, W, 31))
        scr.text(scr.small, label(c)[:42], 6, y, BG if on else DIM)
        code = codes.get(c)
        if code:
            scr.text(scr.mid, code.value, 6, y + 13, BG if on else ACC)
        else:
            hint = "Enter: touch key" if c.touch_required or c.oath_type == OATH_TYPE.TOTP else "Enter: next HOTP"
            scr.text(scr.small, hint, 6, y + 15, BG if on else WARN)
    scr.text(scr.small, "F/X scroll  Enter big  R refresh  Esc quit", 6, 155, DIM)
    if banner:
        pygame.draw.rect(scr.s, (40, 30, 0), (20, 60, 280, 40))
        scr.text(scr.mid, banner, 40, 71, WARN)
    scr.show()


def ask_password(scr, keys, msg):
    buf = ""
    while True:
        scr.s.fill(BG)
        scr.text(scr.mid, "OATH password", 10, 20, ACC)
        if msg:
            scr.text(scr.small, msg, 10, 45, WARN)
        pygame.draw.rect(scr.s, DIM, (10, 70, 300, 28), 1)
        scr.text(scr.mid, "*" * len(buf), 16, 75)
        scr.text(scr.small, "Enter: unlock  Esc: quit", 10, 145, DIM)
        scr.show()
        for k in keys.read(1, text=True):
            if k == "esc":
                return None
            if k == "enter":
                return buf
            if k == "back":
                buf = buf[:-1]
            else:
                buf += k


if __name__ == "__main__":
    sys.exit(main())
