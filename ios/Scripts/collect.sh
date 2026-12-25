#!/bin/sh
# 测试跑完后收集结果，放进一个目录等着被取走：测试里截的图、应用存下来的文件、应用日志、系统日志。
# 用法：SIM_UDID=<模拟器的号> ios/Scripts/collect.sh <测试结果.xcresult> <输出目录>
# xcodebuild 跑完会把模拟器关掉，而应用的数据只有模拟器开着时才取得出来，所以这里先把它再开起来。
set -u

IOS="$(cd "$(dirname "$0")/.." && pwd)"
RESULT="$1"
OUT="$2"
UDID="${SIM_UDID:-booted}"
BUNDLE_ID=com.finnfinn.qqmusic
mkdir -p "$OUT"

{
  echo "--- simulator: $UDID"
  xcrun simctl list devices available | grep -E "^-- |iPhone"
} > "$OUT/simulators.txt" 2>&1

if ! xcrun simctl list devices | grep -F "$UDID" | grep -q "(Booted)"; then
  xcrun simctl boot "$UDID" >> "$OUT/boot.log" 2>&1 || true
fi
# bootstatus 等到系统启动完才返回（已经启动完的话马上返回）
xcrun simctl bootstatus "$UDID" >> "$OUT/boot.log" 2>&1 || true
xcrun simctl io "$UDID" screenshot "$OUT/final.png" > /dev/null 2>&1 || echo "couldn't take a screenshot" > "$OUT/final.txt"

if [ -d "$RESULT" ]; then
  # Xcode 16 起：导出测试里附上的截图等文件，以及一份结果摘要
  xcrun xcresulttool export attachments --path "$RESULT" --output-path "$OUT/attachments" > "$OUT/attachments.log" 2>&1
  xcrun xcresulttool get test-results summary --path "$RESULT" > "$OUT/summary.json" 2>&1
fi

CONTAINER="$(xcrun simctl get_app_container "$UDID" "$BUNDLE_ID" data 2>/dev/null)"
if [ -n "$CONTAINER" ]; then
  # 「文稿」目录就是「文件」App 里的「我的 iPhone › QQ Music Downloader」，下载的歌在其中的 qqmusic 文件夹里。
  # 原样拷一份（保留子文件夹），好核对名字、标签和歌词
  mkdir -p "$OUT/documents"
  cp -R "$CONTAINER/Documents/." "$OUT/documents/" 2>/dev/null || true
  {
    echo "container: $CONTAINER"
    echo "--- files under Documents"
    find "$CONTAINER/Documents" -type f -exec ls -l {} \;
  } > "$OUT/app-files.txt" 2>&1
  # 应用的日志和设置。只拿这两个：Cookie 不拿，那是用户的凭证
  mkdir -p "$OUT/app-data"
  for name in app.log settings.json; do
    cp "$CONTAINER/Library/Application Support/backend/$name" "$OUT/app-data/" 2>/dev/null || true
  done
else
  echo "the app isn't installed on this simulator" > "$OUT/app-files.txt"
fi

# 应用和 Python 的输出都进了系统日志（Python 用的是系统日志）。网页那边的事记在 WebKit 几个进程的日志里，那些话很多，
# 只留报错和提到本应用的
xcrun simctl spawn "$UDID" log show --last 60m --style compact --predicate "
  process == \"QQMusicDownloader\" OR (process CONTAINS[c] \"webkit\"
    AND (messageType == error OR messageType == fault OR eventMessage CONTAINS[c] \"finnfinn\"))" > "$OUT/system.log" 2>&1
if [ "$(wc -c < "$OUT/system.log")" -gt 6000000 ]; then
  tail -c 6000000 "$OUT/system.log" > "$OUT/system.log.tmp"
  mv "$OUT/system.log.tmp" "$OUT/system.log"
fi

echo "--- collected (besides the test attachments: $(find "$OUT/attachments" -type f 2>/dev/null | wc -l | tr -d ' ') files):"
find "$OUT" -type f ! -path "$OUT/attachments/*" -exec ls -l {} \; 2>/dev/null
