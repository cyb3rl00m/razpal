# Run "makepkg -si" in this folder.
pkgname=razpal
pkgver=1.1.0
pkgrel=1
pkgdesc="Manage Razer mice and find your best sensitivity"
arch=(any)
url="https://github.com/cyb3rl00m/razpal"
license=(GPL-3.0-or-later)
# python-dbus and python-gobject come with openrazer-daemon.
depends=(openrazer-daemon python-openrazer python-numpy python-pyqt6 qt6-svg)

check() {
  cd "$startdir"
  python -B -m unittest discover tests
}

package() {
  cd "$startdir"
  sh packaging/install-files.sh "$pkgdir"
  install -Dm644 -t "$pkgdir/usr/share/licenses/razpal" LICENSE
}
