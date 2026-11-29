# YubiKey OTP for Cardputer Zero

Shows the TOTP and HOTP codes stored on a YubiKey (the accounts Yubico
Authenticator shows) on the M5Stack Cardputer Zero's screen. Plug the key in,
open the app, read the code.

![Demo on a Cardputer Zero](demo/yubikey-otp-demo.gif)

Recorded on a Cardputer Zero with a YubiKey 5 NFC; account names and codes are blurred.

![Account list](screenshots/list.png) ![Full-screen code](screenshots/code.png)

Screenshots use sample accounts.

## Requirements

- Cardputer Zero running Gh0st OS or the stock Debian image (arm64)
- A YubiKey with OATH accounts (tested: YubiKey 5 NFC, firmware 5.1.2)
- The USB switch set to **Host**, key in the port under the switch (use an
  OTG adapter for a USB-A key)
- Your user in the `plugdev` group (the default on the CardputerZero images)

## Install

From the CardputerZero AppStore (share code **YOTP**), or download the `.deb`
from [Releases](https://github.com/maxrenke/cardputerzero-yubikey-otp/releases)
and on the device run:

    sudo apt install ./yubikey-otp_<version>_arm64.deb

To build the package yourself on a Debian machine: `sh packaging/build-deb.sh`
(writes `dist/`).

## How it works

The app talks to the key's smart card (CCID) interface over USB directly with
pyusb, and uses yubikit (`python3-ykman`) for the OATH protocol. It needs no
pcscd and no polkit rule. The package adds one udev rule,
`/usr/lib/udev/rules.d/70-yubikey-otp.rules`, that lets the `plugdev` group
open Yubico USB devices.

If pcscd is running (for example after `ykman` in a terminal), it holds the
interface; the app shows "Key busy" and connects once pcscd exits, about a
minute after its last client.

## Use

| Key | Action |
|---|---|
| F / X | Scroll up / down |
| Enter | Show the selected code full screen; calculates touch or HOTP codes (touch the key when asked) |
| R | Recalculate all codes |
| Esc | Back, or quit |

A bar under the header counts down to the next code. If the key has an OATH
password, the app asks for it; it is not saved.

Errors and key presses are logged to `/tmp/yubiotp.log`.

## License

MIT
