#!/bin/sh
# Install YubiKey OTP. Run on the device: sudo sh install.sh
set -e
cd "$(dirname "$0")"
apt-get install -y --no-install-recommends python3-ykman pcscd python3-pygame python3-evdev fonts-dejavu-core
# pcscd starts on demand and exits when idle.
systemctl enable --now pcscd.socket
# Let members of "users" reach the smart card daemon from any session
# (the app and SSH are not polkit "active" sessions).
cat > /etc/polkit-1/rules.d/50-pcscd-users.rules <<'EOF'
polkit.addRule(function(action, subject) {
    if ((action.id == "org.debian.pcsc-lite.access_pcsc" ||
         action.id == "org.debian.pcsc-lite.access_card") &&
        subject.isInGroup("users")) {
        return polkit.Result.YES;
    }
});
EOF
install -D -m 0755 -o "${SUDO_USER:-root}" yubiotp.py /usr/local/lib/yubiotp/yubiotp.py
install -D -m 0644 yubiotp.png /usr/share/APPLaunch/share/images/yubiotp.png
install -D -m 0644 yubiotp.desktop /usr/share/APPLaunch/applications/yubiotp.desktop
echo YUBIOTP-OK