#!/bin/sh
# Builds dist/razpal_VERSION_all.deb. Needs only dpkg-deb.
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' razpal/__init__.py)
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"
sh packaging/install-files.sh "$root"
install -Dm644 LICENSE "$root/usr/share/doc/razpal/copyright"
mkdir -p "$root/DEBIAN" dist
cat > "$root/DEBIAN/control" <<END
Package: razpal
Version: $version
Architecture: all
Maintainer: cyb3rl00m <cyb3rl00m@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-openrazer, openrazer-daemon, python3-dbus, python3-gi, python3-numpy, python3-pyqt6, python3-pyqt6.qtsvg
Recommends: qt6-wayland
Homepage: https://github.com/cyb3rl00m/razpal
Description: Manage Razer mice and find your best sensitivity
 Shows and sets the DPI behind every colour, the polling rate and the lights
 of Razer mice through OpenRazer. Runs aim tests to find the DPI you aim best
 with, and keeps your settings when other programs change them.
END
dpkg-deb --root-owner-group --build "$root" "dist/razpal_${version}_all.deb"
