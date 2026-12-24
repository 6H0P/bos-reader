#!/bin/zsh
# Builds "BOS Reader.app" and a disk image to share, with Python and the voice software inside.
# The voice model (3 GB) is downloaded by the app on first use. To put it inside instead: mac/build.sh --with-voices
# Every build goes in a new folder under dist/. Nothing is ever deleted; clear out old builds by hand.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="dist/$(date +%Y%m%d-%H%M%S)"
APP="$OUT/BOS Reader.app"; RES="$APP/Contents/Resources"; WORK="$OUT/work"
mkdir -p "$APP/Contents/MacOS" "$RES/reader/models" "$WORK/Reader.iconset"
PY=$(dirname "$(dirname "$(readlink -f .venv/bin/python)")")
skip=(--exclude __pycache__ --exclude '_virtualenv.*' --exclude .DS_Store)
rsync -a $skip --exclude /include --exclude /share --exclude /lib/python3.12/test --exclude /lib/libpython3.12.dylib "$PY/" "$RES/python/" &
rsync -a $skip --exclude /pytest --exclude /_pytest --exclude '/reportlab*' --exclude /PIL --exclude '/pillow*' --exclude '/charset_normalizer*' --exclude /pypdfium2_cli .venv/lib/python3.12/site-packages/ "$RES/packages/" &
rsync -a $skip --exclude /qwen/.venv app qwen "$RES/reader/" &
[[ "${1:-}" == --with-voices ]] && rsync -a --exclude '.*' models/qwen/ "$RES/reader/models/qwen/"
wait
# Versions that run on macOS 15 and later, not just on the system this Mac has.
export MACOSX_DEPLOYMENT_TARGET=15.0
uv export -q --project qwen --frozen --no-emit-project -o "$WORK/requirements.txt" > /dev/null
uv pip install -q --python "$PY/bin/python3.12" --python-platform aarch64-apple-darwin --only-binary :all: \
  --target "$WORK/qwen-packages" -r "$WORK/requirements.txt"
# Leave out what speaking never uses. After updating mlx-audio, try every voice in the built app.
unused=(scipy mistral_common pycountry hf_xet kernels pygments tiktoken)
rsync -a $skip --exclude /bin --exclude /.lock --exclude tests --exclude /mlx/include $(printf -- '--exclude /%s --exclude /%s-*.dist-info ' $(for u in $unused; do echo $u $u; done)) "$WORK/qwen-packages/" "$RES/qwen-packages/"
# Don't ship details of the Mac this was built on.
sed -i '' "s|$HOME|/usr/local|g" "$RES"/python/lib/python3.12/_sysconfigdata*.py
"$RES/python/bin/python3.12" -m compileall -q -j 4 -s "$RES" --invalidation-mode unchecked-hash \
  "$RES/python/lib" "$RES/packages" "$RES/qwen-packages" "$RES/reader" > "$WORK/compile.log" 2>&1 || true
xcrun swiftc -O -swift-version 5 -target arm64-apple-macosx15.0 mac/Reader.swift -o "$APP/Contents/MacOS/BOS Reader"
xcrun swiftc mac/icon.swift -o "$WORK/icon"
for n in 16 32 128 256 512; do
  "$WORK/icon" mac/icon.svg $n "$WORK/Reader.iconset/icon_${n}x$n.png"
  "$WORK/icon" mac/icon.svg $((n*2)) "$WORK/Reader.iconset/icon_${n}x$n@2x.png"
done
iconutil -c icns "$WORK/Reader.iconset" -o "$RES/Reader.icns"
cat > "$APP/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>BOS Reader</string><key>CFBundleDisplayName</key><string>BOS Reader</string>
<key>CFBundleExecutable</key><string>BOS Reader</string><key>CFBundleIdentifier</key><string>local.bos-reader</string>
<key>CFBundleIconFile</key><string>Reader</string><key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.11.0</string><key>CFBundleVersion</key><string>33</string>
<key>LSMinimumSystemVersion</key><string>15.0</string><key>NSHighResolutionCapable</key><true/>
<key>LSApplicationCategoryType</key><string>public.app-category.books</string>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
P
codesign --force --sign - "$APP"
codesign --verify --strict "$APP"
du -sh "$APP"
mkdir "$WORK/disk"
cp -Rc "$APP" "$WORK/disk/"
ln -s /Applications "$WORK/disk/Applications"
hdiutil create -quiet -volname "BOS Reader" -srcfolder "$WORK/disk" -format ULFO "$OUT/BOS-Reader.dmg"
ls -lh "$OUT/BOS-Reader.dmg" | awk '{print "Disk image:", $5}'
echo "Built $APP"
