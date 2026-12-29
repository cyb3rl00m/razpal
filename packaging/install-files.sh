#!/bin/sh
# Copies RazPal into the folder tree given as $1. Used by both the .deb and the Arch package.
set -eu
dest=$1
cd "$(dirname "$0")/.."
# Not in site-packages, so a new Python version does not break the app.
install -Dm644 -t "$dest/usr/lib/razpal/razpal" razpal/*.py razpal/*.svg
install -Dm755 data/razpal "$dest/usr/bin/razpal"
install -Dm644 -t "$dest/usr/lib/systemd/user" data/razpal-guard.service
install -Dm644 -t "$dest/usr/share/applications" data/razpal.desktop
install -Dm644 -t "$dest/usr/share/icons/hicolor/scalable/apps" data/razpal.svg
