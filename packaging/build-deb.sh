#!/bin/sh
# Builds dist/yubikey-otp_<version>_arm64.deb. Run on Debian with dpkg-deb.
set -eu
cd "$(dirname "$0")/.."
VERSION=${VERSION:-0.1.0}
PKG=yubikey-otp
root=$(mktemp -d)
chmod 0755 "$root"
trap 'rm -rf "$root"' EXIT
install -D -m 0755 yubiotp.py "$root/usr/lib/$PKG/yubiotp.py"
install -D -m 0644 yubiotp.png "$root/usr/share/APPLaunch/share/images/$PKG.png"
install -D -m 0644 yubiotp.desktop "$root/usr/share/APPLaunch/applications/$PKG.desktop"
install -D -m 0644 packaging/pcscd.rules "$root/usr/share/polkit-1/rules.d/50-$PKG-pcscd.rules"
install -D -m 0644 LICENSE "$root/usr/share/doc/$PKG/copyright"
install -d "$root/DEBIAN"
install -m 0755 packaging/postinst "$root/DEBIAN/postinst"
cat > "$root/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Architecture: arm64
Maintainer: Max Renke <maxrenke@users.noreply.github.com>
Depends: python3, python3-ykman, pcscd, python3-pygame, python3-evdev, fonts-dejavu-core
Section: utils
Priority: optional
Homepage: https://github.com/maxrenke/cardputerzero-yubikey-otp
Description: Show YubiKey OATH codes on the Cardputer Zero
 Reads the TOTP and HOTP accounts stored on a plugged-in YubiKey, the ones
 Yubico Authenticator shows, and displays their codes on the built-in screen.
EOF
mkdir -p dist
dpkg-deb --root-owner-group -Zxz --build "$root" "dist/${PKG}_${VERSION}_arm64.deb"