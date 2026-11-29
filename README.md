# YubiKey OTP for Cardputer Zero

Shows the TOTP and HOTP codes stored on a YubiKey (the accounts Yubico
Authenticator shows) on the M5Stack Cardputer Zero's screen. Plug the key in,
open the app, read the code.

![Account list](screenshots/list.png) ![Full-screen code](screenshots/code.png)

Screenshots use sample accounts.

## Requirements

- Cardputer Zero running Gh0st OS or the stock Debian image (arm64)
- A YubiKey with OATH accounts (YubiKey 5 series tested: 5 NFC, firmware 5.1.2)
- The USB switch set to **Host**, key in the port under the switch (use an
  OTG adapter for a USB-A key)

## Install

On the device:

    git clone https://github.com/maxrenke/cardputerzero-yubikey-otp
    cd cardputerzero-yubikey-otp
    sudo sh install.sh

The installer:

- installs `python3-ykman`, `pcscd`, `python3-pygame`, `python3-evdev` and
  `fonts-dejavu-core`
- enables `pcscd.socket` (the daemon starts on demand and exits when idle)
- adds a polkit rule so members of the `users` group can reach the smart card
  daemon from apps and SSH, which are not polkit "active" sessions
- copies the app to `/usr/local/lib/yubiotp` and adds a launcher entry

Your account must be in the `users` group: `sudo usermod -aG users $USER`.

## Use

| Key | Action |
|---|---|
| F / X | Scroll up / down |
| Enter | Show the selected code full screen; calculates touch or HOTP codes (touch the key when asked) |
| R | Recalculate all codes |
| Esc | Back, or quit |

A bar under the header counts down to the next code. If the key has an OATH
password, the app asks for it. From a terminal, `ykman oath accounts code`
does the same.

Errors and key presses are logged to `/tmp/yubiotp.log`.

## Uninstall

    sudo rm -r /usr/local/lib/yubiotp /usr/share/APPLaunch/applications/yubiotp.desktop \
      /usr/share/APPLaunch/share/images/yubiotp.png /etc/polkit-1/rules.d/50-pcscd-users.rules

## License

MIT
