#!/bin/sh
# 编出给真机用的安装包（.ipa）。用法：ios/Scripts/build-ipa.sh   先生成好工程（prepare.sh + xcodegen generate）。产物在 ios/dist/
#
# 这里没有 Apple 的签名证书，所以包里只有本地签名（ad-hoc，不需要证书）。iOS 不认这种签名，装之前要用 Sideloadly、AltStore、
# 爱思助手这类工具配上自己的 Apple 账号把它整个重新签一遍。所以这个包的结构和用 Xcode 编出来的一样，只是签名要换成自己的。
set -eu

IOS="$(cd "$(dirname "$0")/.." && pwd)"
APP=QQMusicDownloader
VERSION="$(sed -n 's/^    MARKETING_VERSION: *"\(.*\)" *$/\1/p' "$IOS/project.yml")"
OUT="$IOS/dist"
LOG="$IOS/ipa-build.log"
IPA="$OUT/qqmusic-downloader-ios-v$VERSION.ipa"

rm -rf "$IOS/build-device" "$IOS/ipa" "$OUT"
mkdir -p "$OUT" "$IOS/ipa/Payload"

echo ">>> 编译 Release 版（真机）"
# CODE_SIGNING_ALLOWED=NO：不用真证书签名。标准库里的二进制模块在装进应用包时会被官方脚本逐个本地签一下，
# 它用的身份取自 EXPANDED_CODE_SIGN_IDENTITY，这里指成 -（本地签名），否则脚本会因为找不到身份而失败
if ! xcodebuild build \
     -project "$IOS/$APP.xcodeproj" -scheme "$APP" -configuration Release \
     -destination 'generic/platform=iOS' -derivedDataPath "$IOS/build-device" \
     CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO EXPANDED_CODE_SIGN_IDENTITY=- \
     > "$LOG" 2>&1; then
  echo "--- 编译失败，日志里的报错："
  grep -n -E "error:|fatal error|Undefined symbol|ld: |No profiles|requires a" "$LOG" | head -n 40 || true
  echo "--- 日志末尾："
  tail -n 40 "$LOG"
  exit 1
fi

echo ">>> 打包"
# 产物在 <构建目录>/Build/Products/<配置>-iphoneos/ 下；不写死这个名字，直接找
APP_PATH="$(find "$IOS/build-device/Build" -type d -name "$APP.app" -path '*-iphoneos/*' 2>/dev/null | head -n 1)"
if [ -z "$APP_PATH" ]; then
  echo "找不到编出来的应用。构建目录里有："
  find "$IOS/build-device/Build" -maxdepth 4 -type d 2>/dev/null | sed "s|$IOS/||" | head -n 40
  echo "--- 日志末尾："
  tail -n 40 "$LOG"
  exit 1
fi
rm -rf "$IOS/ipa/Payload/$APP.app"
cp -R "$APP_PATH" "$IOS/ipa/Payload/"
APP_PATH="$IOS/ipa/Payload/$APP.app"

echo ">>> 本地签名"
# 真机上每个二进制都要有签名。由里往外：先是没签过的（官方脚本已经签过的不动），最后是应用自己，
# 这样重新签名的工具接手时面对的就是一个结构完整的包
unsigned() {
  # 列出这个目录下还没有有效签名的二进制：框架按整个目录算，其余的文件看内容是不是 Mach-O
  find "$1" -type d -name '*.framework' | while read -r framework; do
    codesign --verify --strict "$framework" > /dev/null 2>&1 || echo "$framework"
  done
  find "$1" -type f ! -path '*.framework/*' | while read -r file; do
    codesign --verify --strict "$file" > /dev/null 2>&1 && continue
    file "$file" | grep -q "Mach-O" && echo "$file"
  done
}
unsigned "$APP_PATH" | while read -r binary; do
  echo "签 $binary"
  codesign --force --sign - --timestamp=none "$binary"
done
codesign --force --sign - --timestamp=none "$APP_PATH"
( cd "$IOS/ipa" && zip -qry "$IPA" Payload )

{
  echo "version: $VERSION"
  ls -l "$OUT"
  shasum -a 256 "$IPA"
  echo "--- app bundle: $(du -sh "$APP_PATH" | cut -f 1)"
  echo "--- main binary"
  file "$APP_PATH/$APP"
  echo "--- Info.plist"
  plutil -p "$APP_PATH/Info.plist"
  echo "--- contents"
  ls "$APP_PATH"
  if [ -d "$APP_PATH/Frameworks" ]; then
    echo "--- frameworks ($(ls "$APP_PATH/Frameworks" | wc -l | tr -d ' ')):"
    ls "$APP_PATH/Frameworks"
  else
    echo "--- no Frameworks folder"
  fi
  echo "--- biggest files:"
  find "$APP_PATH" -type f -size +1000k -exec du -k {} \; | sort -rn | head -n 15
  echo "--- python:"
  ls "$APP_PATH/python" "$APP_PATH/python/lib"
  find "$APP_PATH/python" -type d -name 'lib-dynload' -exec ls {} \;
  echo "--- app:"
  ls -l "$APP_PATH/app" "$APP_PATH/web"
  echo "--- signature of the app (should say adhoc):"
  codesign -dv "$APP_PATH" 2>&1 | grep -E "Identifier|Signature|TeamIdentifier|Sealed" || true
  if codesign --verify --deep --strict "$APP_PATH" > "$IOS/ipa/verify.txt" 2>&1; then
    echo "the whole bundle verifies as ad-hoc signed"
  else
    echo "VERIFY FAILED:"; sed "s|$IOS/ipa/Payload/||" "$IOS/ipa/verify.txt" | head -n 20
  fi
  echo "--- binaries without a valid signature, if any:"
  unsigned "$APP_PATH" | sed "s|$IOS/ipa/Payload/||"
  echo "(end)"
} > "$OUT/ipa-info.txt"

echo ">>> 完成"
head -n 8 "$OUT/ipa-info.txt"
