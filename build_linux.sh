#!/usr/bin/env bash
# Martek PRF Studio v1.5.1 - builds the Linux app: a .tar.gz (any distro) and a .deb (Debian/Ubuntu/Mint)
# Needs Python 3.10+ and, for the .deb, dpkg-deb. Run on the oldest distro you want to support
# (the build links against that system's glibc).
set -euo pipefail
cd "$(dirname "$0")"
VER=1.5.1
python3 -m venv .venv-linux
. .venv-linux/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
rm -rf build dist
python -m PyInstaller --noconfirm --clean --windowed --name martek-prf-studio \
  --add-data "prfstudio/assets:prfstudio/assets" --collect-submodules keyring.backends run_prfstudio.py
mkdir -p dist-linux

# ---- tar.gz with install.sh
T=dist-linux/martek-prf-studio-$VER-linux-x86_64
rm -rf "$T"; mkdir -p "$T"
cp -r dist/martek-prf-studio "$T/app"
cp installer/prfstudio.png "$T/martek-prf-studio.png"
cp linux/martek-prf-studio.desktop linux/martek-prf-studio-mime.xml README.md CHANGELOG.md "$T/"
cp prfstudio/assets/User_Guide.pdf "$T/"
cat > "$T/install.sh" <<'EOS'
#!/usr/bin/env bash
# Installs for the current user (no root):  ./install.sh      Remove:  ./install.sh --uninstall
set -e
D="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/.local/opt/martek-prf-studio"
if [ "${1:-}" = "--uninstall" ]; then
  rm -rf "$APP" "$HOME/.local/share/applications/martek-prf-studio.desktop" \
     "$HOME/.local/share/icons/hicolor/256x256/apps/martek-prf-studio.png" "$HOME/.local/share/mime/packages/martek-prf-studio.xml"
  update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
  update-mime-database "$HOME/.local/share/mime" 2>/dev/null || true
  echo "Removed."; exit 0
fi
mkdir -p "$APP" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps" "$HOME/.local/share/mime/packages"
rm -rf "$APP"/*; cp -r "$D/app/." "$APP/"; cp "$D/User_Guide.pdf" "$APP/"
cp "$D/martek-prf-studio.png" "$HOME/.local/share/icons/hicolor/256x256/apps/"
cp "$D/martek-prf-studio-mime.xml" "$HOME/.local/share/mime/packages/martek-prf-studio.xml"
sed "s|/opt/martek-prf-studio/martek-prf-studio|$APP/martek-prf-studio|" "$D/martek-prf-studio.desktop" > "$HOME/.local/share/applications/martek-prf-studio.desktop"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
update-mime-database "$HOME/.local/share/mime" 2>/dev/null || true
echo "Installed. Find 'Martek PRF Studio' in your applications menu, or run $APP/martek-prf-studio"
EOS
chmod +x "$T/install.sh" "$T/app/martek-prf-studio"
tar -C dist-linux -czf "dist-linux/martek-prf-studio-$VER-linux-x86_64.tar.gz" "$(basename "$T")"

# ---- .deb
if command -v dpkg-deb >/dev/null; then
  P=dist-linux/deb; rm -rf "$P"
  mkdir -p "$P/DEBIAN" "$P/opt/martek-prf-studio" "$P/usr/share/applications" "$P/usr/share/icons/hicolor/256x256/apps" "$P/usr/share/mime/packages" "$P/usr/bin"
  cp -r dist/martek-prf-studio/. "$P/opt/martek-prf-studio/"
  cp prfstudio/assets/User_Guide.pdf "$P/opt/martek-prf-studio/"
  cp linux/martek-prf-studio.desktop "$P/usr/share/applications/"
  cp installer/prfstudio.png "$P/usr/share/icons/hicolor/256x256/apps/martek-prf-studio.png"
  cp linux/martek-prf-studio-mime.xml "$P/usr/share/mime/packages/martek-prf-studio.xml"
  ln -s /opt/martek-prf-studio/martek-prf-studio "$P/usr/bin/martek-prf-studio"
  SIZE=$(du -sk "$P/opt" | cut -f1)
  cat > "$P/DEBIAN/control" <<EOC
Package: martek-prf-studio
Version: $VER
Section: hamradio
Priority: optional
Architecture: amd64
Installed-Size: $SIZE
Maintainer: Martek
Recommends: libsecret-1-0, gnome-keyring | kwalletmanager
Depends: libc6, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libegl1, libfontconfig1, libdbus-1-3
Description: Editor for NetLogger club profile (.prf) files
 Download and upload profiles over HTTPS, FTP, FTPS and SFTP, find and fix
 duplicate call signs, check entries against QRZ.com and import Member IDs.
EOC
  printf '#!/bin/sh\nupdate-desktop-database -q /usr/share/applications 2>/dev/null || true\nupdate-mime-database /usr/share/mime 2>/dev/null || true\nexit 0\n' > "$P/DEBIAN/postinst"
  cp "$P/DEBIAN/postinst" "$P/DEBIAN/postrm"; chmod 755 "$P/DEBIAN/postinst" "$P/DEBIAN/postrm"
  dpkg-deb --root-owner-group --build "$P" "dist-linux/martek-prf-studio_${VER}_amd64.deb"
fi
echo; ls -lh dist-linux/*.tar.gz dist-linux/*.deb 2>/dev/null
