#!/bin/sh
# 构建前的准备：下载 Python 运行时、拷要打进应用包的代码和页面、取 CA 证书、画应用图标。
# 产物都在 ios/.build 和图标目录里，不进仓库。
# 用法：ios/Scripts/prepare.sh   之后在 ios/ 里运行 xcodegen generate
set -eu

IOS="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(dirname "$IOS")"
BUILD="$IOS/.build"

# BeeWare 打包好的 CPython（https://github.com/beeware/Python-Apple-support），和 qqmusic.py 在电脑上用的同一个大版本。
# 换版本时把下面四个值一起改；SHA-256 是压缩包的校验值。
PYTHON_VERSION=3.14
PYTHON_BUILD=b16
PYTHON_SHA256=6325ff19b7ec06d0d90b882903d24000ff6935f1e8936674a100c6115cca26f2
PYTHON_URL="https://github.com/beeware/Python-Apple-support/releases/download/$PYTHON_VERSION-$PYTHON_BUILD/Python-$PYTHON_VERSION-iOS-support.$PYTHON_BUILD.tar.gz"

# XcodeGen（把 project.yml 生成 .xcodeproj 的工具）用官方发布的现成程序，不用 brew：Homebrew 已经不再给 Intel 的 macOS
# 提供现成的包，用 brew 装会从源码编译，要好几分钟。下载后放在 .build/tools/ 里，生成工程时用
# `.build/tools/xcodegen/bin/xcodegen generate`；自己已经用 brew 装过的话，直接运行 xcodegen generate 也一样
XCODEGEN_VERSION=2.49.1

mkdir -p "$BUILD"

# ---- 0. XcodeGen
if [ ! -x "$BUILD/tools/xcodegen/bin/xcodegen" ]; then
  echo ">>> 下载 XcodeGen $XCODEGEN_VERSION"
  rm -rf "$BUILD/tools" "$BUILD/xcodegen.zip"
  curl -fL --retry 3 -o "$BUILD/xcodegen.zip" "https://github.com/yonaskolb/XcodeGen/releases/download/$XCODEGEN_VERSION/xcodegen.zip"
  unzip -q "$BUILD/xcodegen.zip" -d "$BUILD/tools"
  rm -f "$BUILD/xcodegen.zip"
fi

# ---- 1. Python 运行时（只在第一次下载；压缩包解开就是一个 Python.xcframework）
if [ ! -f "$BUILD/Python.xcframework/Info.plist" ]; then
  echo ">>> 下载 Python 运行时 $PYTHON_VERSION-$PYTHON_BUILD"
  rm -rf "$BUILD/Python.xcframework" "$BUILD/python-support.tar.gz"
  mkdir -p "$BUILD"
  curl -fL --retry 3 -o "$BUILD/python-support.tar.gz" "$PYTHON_URL"
  echo "$PYTHON_SHA256  $BUILD/python-support.tar.gz" | shasum -a 256 -c -
  tar xzf "$BUILD/python-support.tar.gz" -C "$BUILD"
  rm -f "$BUILD/python-support.tar.gz"
fi

# ---- 2. 要打进应用包的 Python 代码和页面
# 核心 qqmusic.py 在仓库根目录，命令行、桌面界面、安卓版、iOS 版共用同一份；backend.py 和 index.html 在安卓目录里，iOS 用同一份。
# 只拷这几个文件，不把仓库根目录整个加进去（免得 cookie.txt、downloads/ 之类被打进应用）。
rm -rf "$BUILD/app" "$BUILD/web"
mkdir -p "$BUILD/app" "$BUILD/web"
cp "$ROOT/qqmusic.py" "$BUILD/app/qqmusic.py"
cp "$ROOT/android/app/src/main/python/backend.py" "$BUILD/app/backend.py"
cp "$ROOT/android/app/src/main/assets/ui/index.html" "$BUILD/web/index.html"

# ---- 3. CA 证书
# iOS 上的 Python 用自带的 OpenSSL，没有系统证书可用，所以带上 Mozilla 的证书包（certifi 里的 cacert.pem，
# 它的开头就是 MPL 2.0 的许可说明）。应用启动时用 SSL_CERT_FILE 指给它。
if [ ! -s "$BUILD/app/cacert.pem" ]; then
  echo ">>> 取 CA 证书包（certifi）"
  if [ -z "$(ls "$BUILD"/certifi-*.whl 2>/dev/null)" ]; then
    python3 -m pip download --quiet --no-deps --only-binary=:all: --dest "$BUILD" certifi || true
  fi
  WHEEL="$(ls "$BUILD"/certifi-*.whl 2>/dev/null | head -n 1)"
  if [ -n "$WHEEL" ]; then
    unzip -p "$WHEEL" certifi/cacert.pem > "$BUILD/app/cacert.pem"
  else
    echo "    pip 取不到 certifi，改用 macOS 自带的证书包"
    cp /etc/ssl/cert.pem "$BUILD/app/cacert.pem"
  fi
fi

# ---- 4. 应用图标：仓库里不放图片，构建前画一个
ICON="$IOS/QQMusicDownloader/Assets.xcassets/AppIcon.appiconset/AppIcon-1024.png"
if [ ! -s "$ICON" ] || [ "$IOS/Scripts/make-icon.swift" -nt "$ICON" ]; then
  echo ">>> 画应用图标"
  swift "$IOS/Scripts/make-icon.swift" "$ICON"
fi

echo ">>> 准备好了："
ls -l "$BUILD/app" "$BUILD/web"
ls -ld "$BUILD/Python.xcframework" "$BUILD/tools/xcodegen/bin/xcodegen"
echo ">>> 接下来生成工程：cd ios && .build/tools/xcodegen/bin/xcodegen generate"
