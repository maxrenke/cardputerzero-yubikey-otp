#!/usr/bin/python3
"""YubiKey OTP: the OATH codes stored on a YubiKey, on the Cardputer Zero screen.

Talks to the key's CCID interface over USB directly (pyusb), so it needs no
pcscd and no polkit grant. If pcscd holds the interface, it waits for it.
The OATH protocol itself comes from yubikit (python3-ykman).
"""

import os
import select
import struct
import sys
import time

# pygame's package init pulls numpy and pkg_resources (about 1 s on the CM0)
# for features this app doesn't use; both imports are optional in pygame.
sys.modules.setdefault("numpy", None)
sys.modules.setdefault("pkg_resources", None)
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

W, H = 320, 170
KEYBOARD = "/dev/input/by-path/platform-3f804000.i2c-event"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
BG, FG, DIM, ACC, WARN = (0, 0, 0), (220, 220, 220), (110, 110, 110), (0, 230, 120), (255, 170, 0)
ROWS = 4
YUBICO = 0x1050

# Linux key codes (input-event-codes.h).
NAV = {1: "esc", 14: "back", 28: "enter", 57: "enter", 41: "esc",
       33: "up", 103: "up", 45: "down", 108: "down", 19: "r"}
SHIFT = (42, 54)
TEXT = {}
for row, first in (("1234567890", 2), ("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)):
    for i, ch in enumerate(row):
        TEXT[first + i] = ch
EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux


def log(line):
    try:
        with open("/tmp/yubiotp.log", "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {line}\n")
    except OSError:
        pass


class Screen:
    def __init__(self):
        dev = next(p for p in ("/dev/fb_lcd", "/dev/fb0") if os.path.exists(p))
        self.fd = os.open(dev, os.O_WRONLY)
        self.s = pygame.Surface((W, H), depth=16)
        pygame.font.init()
        self.small = pygame.font.Font(FONT, 12)
        self.mid = pygame.font.Font(FONT, 15)
        self._huge = None

    @property
    def huge(self):
        if self._huge is None:
            self._huge = pygame.font.Font(BOLD, 48)
        return self._huge

    def text(self, font, txt, x, y, color=FG):
        self.s.blit(font.render(txt, True, color), (x, y))

    def show(self):
        os.pwrite(self.fd, self.s.get_buffer().raw, 0)


class Keys:
    def __init__(self):
        self.fd = os.open(KEYBOARD, os.O_RDONLY | os.O_NONBLOCK)
        self.shift = False

    def read(self, timeout, text=False):
        out = []
        if not select.select([self.fd], [], [], timeout)[0]:
            return out
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return out
        for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, kind, code, value = EVENT.unpack_from(data, i)
            if kind != 1:
                continue
            if code in SHIFT:
                self.shift = value != 0
            if value != 1:
                continue
            if text and code in TEXT:
                ch = TEXT[code]
                out.append(ch.upper() if self.shift else ch)
            elif text and code == 57:
                out.append(" ")
            elif code in NAV:
                out.append(NAV[code])
        return out


def splash(scr, line, sub=""):
    scr.s.fill(BG)
    scr.text(scr.mid, line, 10, 50, ACC)
    if sub:
        scr.text(scr.small, sub, 10, 80, DIM)
    scr.text(scr.small, "Esc: quit", 10, 152, DIM)
    scr.show()


def make_usb_connection(reset=False):
    """A SmartCardConnection over the key's CCID interface, using pyusb."""
    import usb.core
    import usb.util
    from yubikit.core import TRANSPORT
    from yubikit.core.smartcard import SmartCardConnection

    class UsbCcid(SmartCardConnection):
        def __init__(self, dev):
            self.dev = dev
            intf = next(i for i in dev.get_active_configuration() if i.bInterfaceClass == 0x0B)
            self.num = intf.bInterfaceNumber
            if dev.is_kernel_driver_active(self.num):
                dev.detach_kernel_driver(self.num)
            usb.util.claim_interface(dev, self.num)
            try:
                def bulk(direction):
                    return next(e for e in intf
                                if usb.util.endpoint_direction(e.bEndpointAddress) == direction
                                and usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK)
                self.out, self.inp = bulk(usb.util.ENDPOINT_OUT), bulk(usb.util.ENDPOINT_IN)
                self.seq = 0
                self._xfer(0x62, b"")  # PC_to_RDR_IccPowerOn
            except Exception:
                # Never keep the interface claimed after a failed open.
                usb.util.release_interface(dev, self.num)
                usb.util.dispose_resources(dev)
                raise

        @property
        def transport(self):
            return TRANSPORT.USB

        def _xfer(self, kind, data, timeout=5000):
            # 5 s per read: while the key waits for a touch it sends time
            # extensions, so a touch can take as long as it needs; a key
            # that stopped answering fails fast instead of freezing the app.
            self.out.write(struct.pack("<BIBB3x", kind, len(data), 0, self.seq) + data, timeout=5000)
            self.seq = (self.seq + 1) & 0xFF
            while True:
                r = bytes(self.inp.read(65546, timeout=timeout))
                n = struct.unpack_from("<I", r, 1)[0]
                while len(r) < 10 + n:
                    r += bytes(self.inp.read(65546, timeout=timeout))
                status = r[7]
                if status & 0xC0 == 0x80:
                    continue  # time extension: the key is waiting for a touch
                if status & 0x40:
                    raise IOError(f"CCID error {r[8]:#x}")
                return r[10:10 + n]

        def send_and_receive(self, apdu):
            resp = self._xfer(0x6F, apdu)  # PC_to_RDR_XfrBlock
            return resp[:-2], resp[-2] << 8 | resp[-1]

        def close(self):
            try:
                self._xfer(0x63, b"", timeout=2000)  # PC_to_RDR_IccPowerOff
            except Exception:
                pass
            usb.util.release_interface(self.dev, self.num)
            usb.util.dispose_resources(self.dev)

    dev = usb.core.find(idVendor=YUBICO)
    if dev is None:
        if stuck_port():
            raise KeyStuck()
        return None, None
    if reset:
        try:
            dev.reset()  # a key that stopped answering: re-enumerate it
            time.sleep(1.5)
            dev = usb.core.find(idVendor=YUBICO)
            if dev is None:
                return None, None
        except usb.core.USBError as e:
            log(f"reset {e!r}")
    try:
        name = dev.product or "YubiKey"
    except Exception:
        name = "YubiKey"
    try:
        return UsbCcid(dev), name
    except usb.core.USBError as e:
        # Busy: pcscd (or another app) holds the smart card interface. pcscd
        # exits by itself about a minute after its last client; don't poke it.
        if e.errno == 16:
            raise KeyBusy() from e
        raise


class KeyBusy(Exception):
    pass


class KeyStuck(Exception):
    pass


def stuck_port():
    """A device sits on a hub port but never finished enumerating (state
    'default'): a key that wedged, or a bad contact. Only a replug helps."""
    import glob
    for p in glob.glob("/sys/bus/usb/devices/*/*-port*/state"):  # hub interface/port
        try:
            with open(p) as f:
                if f.read().strip() == "default":
                    return True
        except OSError:
            pass
    return False


def label(cred):
    return f"{cred.issuer}: {cred.name}" if cred.issuer else cred.name


def main():
    scr = Screen()
    splash(scr, "YubiKey OTP", "Loading...")
    keys = Keys()
    log("start")
    from yubikit.oath import OathSession, OATH_TYPE
    password = None
    sel = top = 0
    msg = ""
    failures = 0      # consecutive errors talking to a present key
    while True:
        title = "Insert YubiKey"
        try:
            # After two failures in a row, reset the key once (re-enumerate).
            conn, name = make_usb_connection(reset=failures == 2)
            if conn is None:
                failures = 0
        except KeyBusy:
            conn, name = None, None
            msg = "Key busy (pcscd); waiting for it to let go"
        except KeyStuck:
            conn, name = None, None
            title, msg = "Replug the YubiKey", "It stopped answering on USB; unplug it and plug it back in"
        except Exception as e:
            log(f"open {e!r}")
            conn, name = None, None
            failures += 1
            msg = "Can't open the key; replug it" if failures > 3 else "Key not answering; retrying..."
        if conn is None:
            splash(scr, title, msg or "USB switch to Host, key in the port under it")
            # Back off while it keeps failing: hammering a confused key makes it worse.
            if "esc" in keys.read(min(1.0 + failures, 6.0)):
                return
            continue
        try:
            with conn:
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
                failures = 0
                creds = sorted(codes, key=lambda c: label(c).lower())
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
                        draw_list(scr, creds, codes, sel, top, expiry - now, name, OATH_TYPE,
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
                                draw_list(scr, creds, codes, sel, top, expiry - now, name, OATH_TYPE,
                                          banner="Touch your YubiKey" if c.touch_required
                                          or c.oath_type == OATH_TYPE.TOTP else "Calculating")
                                try:
                                    codes[c] = session.calculate_code(c)
                                except Exception as e:
                                    log(f"calculate {e!r}")
                            zoom = not zoom
        except Exception as e:
            log(f"session {e!r}")
            failures += 1
            time.sleep(min(0.5 * failures, 4))  # key pulled out or confused; rescan, slower each time


def draw_list(scr, creds, codes, sel, top, remaining, name, OATH_TYPE, banner=""):
    scr.s.fill(BG)
    scr.text(scr.small, name or "YubiKey", 6, 3, DIM)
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
