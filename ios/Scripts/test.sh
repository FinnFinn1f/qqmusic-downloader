#!/bin/sh
# 在模拟器里把 iOS 版编出来、实际操作一遍，结果收集到 ios/out/。GitHub Actions 里跑的也是这个脚本。
# 用法：ios/Scripts/test.sh [模拟器型号，默认 iPhone 16] [系统版本，默认用这台电脑上最新的，如 18.5]
# 需要 Xcode 16 或更新版本（自带 iOS 模拟器）。
#
# 测试分两部分（ios/QQMusicDownloaderUITests）：
#   - 对着本地的接口替身（mock_api.py）下载单曲和整张专辑，应用存下来的文件由 check_downloads.py 核对。
#     用替身是因为跑测试的机器不一定连得上 QQ 音乐（GitHub 的服务器在美国，那边的地址被接口拒绝）
#   - 连得上真实的 QQ 音乐时再下载一首，连不上就跳过
set -u

IOS="$(cd "$(dirname "$0")/.." && pwd)"
DEVICE="${1:-iPhone 16}"
OS="${2:-}"
PORT=8765
OUT="$IOS/out"

sh "$IOS/Scripts/prepare.sh"
( cd "$IOS" && .build/tools/xcodegen/bin/xcodegen generate )

# 按型号挑一个模拟器（给了系统版本就挑那个版本的，否则用最新的），记下它的号：后面启动它、从它里面取文件都要用
UDID="$(xcrun simctl list devices available -j | python3 -c '
import json, sys
name = sys.argv[1]
want = tuple(int(x) for x in sys.argv[2].split(".")) if len(sys.argv) > 2 and sys.argv[2] else None
found = []
for runtime, items in json.load(sys.stdin)["devices"].items():
    parts = runtime.rsplit("iOS-", 1)[-1].split("-")        # 形如 com.apple.CoreSimulator.SimRuntime.iOS-18-5
    if len(parts) != 2:
        continue
    for d in items:
        if d["name"] == name and (want is None or tuple(map(int, parts)) == want):
            found.append((tuple(map(int, parts)), d["udid"]))
if not found:
    sys.exit("no available simulator named %s%s" % (name, " (iOS %s)" % sys.argv[2] if want else ""))
print(max(found)[1])' "$DEVICE" "$OS")" || exit 1
echo ">>> 模拟器：$DEVICE${OS:+ (iOS $OS)}，号 $UDID"
# 没有硬件键盘连着，模拟器才会弹出屏幕键盘，测试靠它打字（这一条会改掉模拟器「连接硬件键盘」的设置）
defaults write com.apple.iphonesimulator ConnectHardwareKeyboard -bool false
# 先把模拟器开起来、等它启动完，别让第一个测试赶在系统还没就绪的时候开始
xcrun simctl boot "$UDID" 2>/dev/null || true
xcrun simctl bootstatus "$UDID" 2>&1 | tail -n 1

echo ">>> 真实的 QQ 音乐接口从这里连得上吗（只看一眼，不影响后面的）"
python3 - "$IOS/.." <<'PY'
import os, sys
sys.path.insert(0, os.path.abspath(sys.argv[1]))
import qqmusic as q
try:
    songs = q.QQMusic().search("Taylor Swift")
    print("连得上：%d 条结果，第一条是 %s" % (len(songs), songs[0].title if songs else "-"))
except Exception as e:
    print("连不上：%r" % (e,))
PY

echo ">>> 启动接口替身"
python3 "$IOS/Scripts/mock_api.py" "$PORT" > "$IOS/mock.log" 2>&1 &
STUB=$!
trap 'kill "$STUB" 2>/dev/null || true' EXIT
for i in $(seq 1 50); do
  curl -s -o /dev/null "http://127.0.0.1:$PORT/not-there" && break
  sleep 0.2
done

echo ">>> 编译并在模拟器里跑界面测试（完整日志在 ios/build.log）"
rm -rf "$IOS/Test.xcresult"
# 带这个前缀的变量会传给跑测试的那个进程，测试从环境变量 MOCK_API 里读替身的地址
TEST_RUNNER_MOCK_API="http://127.0.0.1:$PORT" xcodebuild test \
  -project "$IOS/QQMusicDownloader.xcodeproj" -scheme QQMusicDownloader \
  -destination "platform=iOS Simulator,id=$UDID" \
  -derivedDataPath "$IOS/build" -resultBundlePath "$IOS/Test.xcresult" > "$IOS/build.log" 2>&1
RESULT=$?
if [ "$RESULT" != 0 ]; then
  echo "--- 编译错误："
  grep -n -E "error:|fatal error|Undefined symbol|ld: " "$IOS/build.log" | head -n 40
  echo "--- 日志末尾："
  tail -n 40 "$IOS/build.log"
else
  grep -E "Test Case|Executed|TEST SUCCEEDED" "$IOS/build.log" | tail -n 12
fi

echo ">>> 收集截图、应用存下来的文件和日志（ios/out/）"
rm -rf "$OUT"
SIM_UDID="$UDID" sh "$IOS/Scripts/collect.sh" "$IOS/Test.xcresult" "$OUT" | head -n 30
echo "--- 接口替身收到的请求："
tail -n 12 "$IOS/mock.log"

if [ "$RESULT" = 0 ]; then
  echo ">>> 核对应用存下来的文件"
  python3 "$IOS/Scripts/check_downloads.py" "$OUT/documents" || RESULT=1
fi
echo "--- 应用自己的日志："
cat "$OUT/app-data/app.log" 2>/dev/null || echo "（没有 app.log）"
exit "$RESULT"
