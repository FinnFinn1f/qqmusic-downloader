#!/usr/bin/env python3
"""核对模拟器测试里应用存下来的文件。

应用在测试里从接口替身（mock_api.py）下载了两首单曲和第一张专辑，这里按替身给出的数据逐个核对：
文件在不在「文件」App 能看到的位置（Documents/qqmusic）、名字对不对、标签里有没有歌名 / 歌手 / 专辑 / 音轨号和封面、
标签后面的音频和替身给的一字节不差、歌词的内容对不对。标签是自己解析的，不经过 qqmusic.py。
界面测试是先打开了「保存歌词」和「封面写进音频文件」再下载的，所以每首歌都该有 .lrc、标签里都该有封面。

用法：check_downloads.py <收集出来的 Documents 目录>
有不符的地方就列出来，退出码 1。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mock_api as mock  # noqa: E402

# 第一张专辑（界面测试里「下载整张」的那张）有几首曲目，音轨号写成「第几首 / 共几首」
ALBUM_TRACKS = len([song for song in mock.SONGS if song[3] == "mockalbum001"])


def title(song):
    """文件名的主干，和 qqmusic.py 里 Song.title 一个算法：歌手用「、」连起来，接「 - 歌名」。"""
    return "、".join(song[2]) + " - " + song[1]


def expected():
    """(qqmusic 下的相对路径, 歌曲, 音轨号或 None)。和界面测试里下载的是同一批：前两首单曲 + 第一张专辑的全部曲目。"""
    items = [(title(song) + ".mp3", song, None) for song in mock.SONGS[:2]]
    album = mock.album("mockalbum001")
    tracks = [song for song in mock.SONGS if song[3] == album[0]]
    folder = "%s - %s" % (album[2], album[1])           # 专辑的子文件夹叫「歌手 - 专辑名」
    items += [("%s/%02d. %s.mp3" % (folder, i, title(song)), song, i) for i, song in enumerate(tracks, 1)]
    return items


def read_id3(raw):
    """文件开头的 ID3v2 标签：返回 (标签长度, {帧 ID: 内容字节})，没有就返回 (0, {})。只认 v2.3 / v2.4、帧头 flags 为 0 的帧。"""
    if len(raw) < 10 or raw[:3] != b"ID3" or raw[3] not in (3, 4) or raw[5] & 0xC0 or any(c & 0x80 for c in raw[6:10]):
        return 0, {}
    total = 10 + ((raw[6] << 21) | (raw[7] << 14) | (raw[8] << 7) | raw[9])
    if total > len(raw):            # 标签比整个文件还长：不是完整的标签
        return 0, {}
    frames, pos = {}, 10
    while pos + 10 <= total:
        head = raw[pos:pos + 10]
        length = ((head[4] << 21) | (head[5] << 14) | (head[6] << 7) | head[7]) if raw[3] == 4 \
            else int.from_bytes(head[4:8], "big")
        if not all(48 <= c <= 57 or 65 <= c <= 90 for c in head[:4]) or not 0 < length <= total - pos - 10 \
                or head[8:10] != b"\x00\x00":       # 帧 ID 只会是大写字母和数字
            break
        frames[head[:4].decode("ascii")] = raw[pos + 10:pos + 10 + length]
        pos += 10 + length
    return total, frames


def text_frame(body):
    """文本帧的内容：第一个字节是编码（0 = Latin-1，1 = 带 BOM 的 UTF-16，3 = UTF-8）。"""
    return body[1:].decode({0: "latin-1", 1: "utf-16", 3: "utf-8"}[body[0]], "strict")


def check_mp3(path, song, track, tracks, problems):
    raw = open(path, "rb").read()
    total, frames = read_id3(raw)
    if not total:
        return problems.append("%s: 没有 ID3v2 标签" % path)
    want = {"TIT2": song[1], "TPE1": "、".join(song[2]), "TALB": mock.album(song[3])[1]}
    if track:
        want["TRCK"] = "%d/%d" % (track, tracks)
    for frame_id, text in want.items():
        got = text_frame(frames[frame_id]) if frame_id in frames else None
        if got != text:
            problems.append("%s: %s 应为 %r，实际 %r" % (path, frame_id, text, got))
    picture = frames.get("APIC")
    cover = mock.COVERS[song[3]]
    if picture is None:
        problems.append("%s: 标签里没有封面（APIC 帧）" % path)
    elif picture[1:picture.index(b"\x00", 1)].decode("ascii", "replace") != "image/png" or not picture.endswith(cover):
        problems.append("%s: 封面和替身给的不一样（%d 字节）" % (path, len(picture)))
    audio = raw[total:]
    if audio != mock.audio(song):
        problems.append("%s: 标签后面的音频和替身给的不一样（%d 字节，应为 %d）" % (path, len(audio), len(mock.audio(song))))


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = os.path.join(sys.argv[1], "qqmusic")
    print("--- 核对 %s" % root)
    problems, seen = [], []
    for rel, song, track in expected():
        path = os.path.join(root, *rel.split("/"))
        seen.append(rel)
        stem, ext = os.path.splitext(rel)
        if not os.path.isfile(path):
            problems.append("%s: 没有这个文件" % rel)
            continue
        check_mp3(path, song, track, ALBUM_TRACKS, problems)
        seen.append(stem + ".lrc")
        lrc = path[:-len(ext)] + ".lrc"
        if not os.path.isfile(lrc):
            problems.append("%s.lrc: 没有这个文件" % stem)
        elif open(lrc, "rb").read() != b"\xef\xbb\xbf" + mock.LYRIC.strip().encode("utf-8"):   # 带 BOM 的 UTF-8，接口给的歌词去掉首尾空白
            problems.append("%s.lrc: 内容和替身给的不一样" % stem)
        print("  %s  %7d 字节  (%s)" % (rel, os.path.getsize(path), "音轨 %d" % track if track else "单曲"))
    if not problems:
        print("全部 %d 个文件都对" % len(seen))
    for problem in problems:
        print("  × " + problem)
    extra = []
    for folder, _, files in os.walk(root):
        extra += [os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/") for name in files
                  if os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/") not in seen]
    if extra:
        print("--- 另外还有 %d 个不在这批核对范围里的文件（比如连得上真实接口时下载的歌）：" % len(extra))
        for name in sorted(extra):
            print("  " + name)
    if any(name.endswith((".part", ".tmp")) for name in extra):
        problems.append("留下了下载到一半的文件")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
