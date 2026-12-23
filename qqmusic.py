#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QQ音乐搜索下载小工具（只用 Python 标准库，无需安装任何依赖，需要 Python 3.8+）

用法示例:
    python qqmusic.py                          交互模式：输入关键词 -> 选序号 -> 下载
    python qqmusic.py 晴天 周杰伦               搜索后手动选择序号下载
    python qqmusic.py 晴天 -n 1,3-5             直接下载第 1、3、4、5 首
    python qqmusic.py 晴天 -f                   直接下载第一个结果
    python qqmusic.py 晴天 -l -c                保存歌词，并把封面写进音频文件
    python qqmusic.py -a 叶惠美 -f              搜索专辑并直接下载整张专辑（同样可以加 -l -c）
    python qqmusic.py 晴天 -f -s               无视 VIP 歌曲，下载第一首能下载的
    python qqmusic.py -s                       交互模式下无视 VIP：列表里只有能下载的，每页仍凑满 20 首
    python qqmusic.py 晴天 -q 320 -o D:\\Music   指定音质与保存目录

Cookie 说明（下载 VIP 歌曲需要 VIP 账号）:
    1. 浏览器登录 y.qq.com
    2. F12 -> Network -> 随便点开一个请求 -> 复制 Request Headers 里整行 Cookie
    3. 存成脚本同目录下的 cookie.txt（会自动读取），或用 --cookie-file 指定路径

仅供个人学习试听使用，请支持正版。
"""

import argparse
import base64
import http.client
import json
import locale
import os
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
REFERER = "https://y.qq.com/"
SEARCH_URL = "https://c.y.qq.com/soso/fcgi-bin/search_for_qq_cp"
SUGGEST_URL = "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg"
API_URL = "https://u.y.qq.com/cgi-bin/musicu.fcg"
ALBUM_INFO_URL = "https://c.y.qq.com/v8/fcg-bin/fcg_v8_album_info_cp.fcg"
CDN_FALLBACK = "https://dl.stream.qqmusic.qq.com/"
COVER_URL = "https://y.gtimg.cn/music/photo_new/T002R800x800M000{mid}.jpg?max_age=2592000"
COVER_URL_SMALL = "https://y.gtimg.cn/music/photo_new/T002R300x300M000{mid}.jpg?max_age=2592000"
PAGE_SIZE = 20
API_PAGE = 30         # 搜索接口单页上限（再大也会被截到 30）：一次多拿一点，-s 凑页时能少发请求
SCAN_WORKERS = 4      # -s 凑一页时，往后拉接口页的并发数
SCAN_PAGES = 60       # -s 凑一页最多往后查这么多接口页（最热的关键词整个结果集也只有 50 页左右，这只是保险）

# 音质名 -> (资源文件名前缀, 扩展名, 展示名)。字典顺序即降级顺序（高 -> 低）
QUALITIES = {
    "flac": ("F000", ".flac", "FLAC"),
    "320": ("M800", ".mp3", "320k"),
    "128": ("M500", ".mp3", "128k"),
}
LRC_TIMESTAMP = re.compile(r"\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]")

# ---------------------------------------------------------------- 界面语言

LANG = "auto"         # "auto" 跟随系统，或者 "zh" / "en"：图形界面和安卓版用 set_language() 切换，命令行用 --lang
_system_lang = None


def system_language():
    """系统的界面语言：中文返回 "zh"，其余返回 "en"；判断不出来时按中文处理。只判断一次，之后用缓存。"""
    global _system_lang
    if _system_lang is None:
        name = ""
        try:
            if sys.platform == "win32":
                import ctypes
                name = "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04 else "en"
            else:
                name = (next((os.environ[key] for key in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(key)), "")
                        or locale.getlocale()[0] or "")
        except Exception:
            name = ""
        _system_lang = "en" if name and not name.lower().startswith("zh") else "zh"
    return _system_lang


def set_language(lang):
    """切换界面语言："auto" 跟随系统，"zh" 中文，其余一律英文。"""
    global LANG
    LANG = "auto" if not lang or lang == "auto" else ("zh" if str(lang).lower().startswith("zh") else "en")


def language():
    """当前生效的语言："zh" 或 "en"。"""
    return system_language() if LANG == "auto" else LANG


def t(zh, en):
    """界面文案：按当前语言返回中文或英文。"""
    return zh if language() == "zh" else en


class ApiError(Exception):
    """接口返回业务错误，或网络层出错。

    kind 是出错类别，给程序判断用（安卓版靠它生成提示，不用去匹配文字）：
    "network" 网络不通或中途断开、"http" 服务器返回错误状态码、"cdn" 下载链接失效、"api" 接口报错；没有就是空串。
    """

    def __init__(self, message="", kind=""):
        super().__init__(message)
        self.kind = kind


# ---------------------------------------------------------------- 数据结构

@dataclass
class Song:
    mid: str
    name: str
    singers: list
    album: str = ""
    interval: int = 0
    sizes: dict = field(default_factory=dict)   # {"128": 字节数, "320": ..., "flac": ...}
    vip: bool = False
    album_mid: str = ""                         # 用来取封面
    media_mid: str = ""                         # 拼资源文件名用；接口没带时再查详情

    @property
    def title(self):
        return " - ".join(filter(None, ["、".join(self.singers), self.name]))


@dataclass
class Album:
    mid: str
    name: str
    singer: str
    date: str = ""
    pic: str = ""

    @property
    def title(self):
        return " - ".join(filter(None, [self.singer, self.name]))


def plain(text):
    """去掉搜索结果里的 <em> 高亮标签，并把空白（含不断行空格 U+00A0）压成单个普通空格。"""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def parse_song(item):
    """把搜索 / 联想 / 专辑曲目接口的一首歌解析成 Song。"""
    singers = item.get("singer") or []
    if isinstance(singers, str):
        names = [plain(singers)]
    else:
        names = [plain(s.get("name", "")) for s in singers if isinstance(s, dict)]
    album = item.get("album") if isinstance(item.get("album"), dict) else {}
    info = item.get("file") if isinstance(item.get("file"), dict) else {}
    return Song(
        mid=item.get("songmid") or item.get("mid") or "",
        name=plain(item.get("songname") or item.get("name") or item.get("title")),
        singers=[n for n in names if n],
        album=plain(album.get("name") or album.get("title") or item.get("albumname")),
        interval=int(item.get("interval") or 0),
        sizes={"128": item.get("size128") or info.get("size_128mp3") or 0,
               "320": item.get("size320") or info.get("size_320mp3") or 0,
               "flac": item.get("sizeflac") or info.get("size_flac") or 0},
        vip=bool((item.get("pay") or {}).get("payplay")),
        album_mid=item.get("albummid") or album.get("mid") or "",
        media_mid=item.get("strMediaMid") or info.get("media_mid") or "",
    )


def parse_album(item):
    return Album(
        mid=item.get("albummid") or "",
        name=plain(item.get("name")),
        singer=plain(item.get("singer")),
        date=(item.get("publish_date") or "").strip(),
        pic=item.get("pic") or "",
    )


def quality_candidates(quality):
    """按优先级列出要尝试的音质名；auto 优先 320k，拿不到再降到 128k。"""
    chain = list(QUALITIES)
    if quality == "auto":
        return ["320", "128"]
    return chain[chain.index(quality):]


def cover_urls(album_mid, pic=""):
    """封面地址候选：800x800 -> 300x300 -> 搜索结果里带的原图。"""
    urls = []
    if album_mid:
        urls += [COVER_URL.format(mid=album_mid), COVER_URL_SMALL.format(mid=album_mid)]
    if pic:
        urls.append(pic.replace("http://", "https://", 1))
    return urls


# ---------------------------------------------------------------- HTTP

def _request(url, data=None, headers=None, timeout=15):
    """GET / POST 并返回响应体字节；超时或连接失败时重试一次。"""
    req = urllib.request.Request(url, data=data, headers=headers or {},
                                 method="POST" if data else "GET")
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            raise ApiError(f"HTTP {e.code} {e.reason}", "http") from None
        except OSError as e:    # URLError / 超时 / 连接失败都属于 OSError
            if attempt == 2:
                raise ApiError(t(f"网络错误: {e}", f"Network error: {e}"), "network") from None
            time.sleep(1)


def _json(url, data=None, headers=None):
    raw = _request(url, data, headers)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ApiError(t("接口返回了无法解析的内容（可能触发了风控）",
                         "The API returned something unreadable (possibly rate-limited)"), "api") from None


class QQMusic:
    def __init__(self, cookie=""):
        self.cookie = " ".join(cookie.split())        # 压成一行
        self.uin, self.key = parse_cookie(self.cookie)

    def _headers(self, as_json=False):
        headers = {"User-Agent": UA, "Referer": REFERER}
        if as_json:
            headers["Content-Type"] = "application/json"
        if self.cookie:
            headers["Cookie"] = self.cookie
        return headers

    def _api(self, module, method, param):
        """调 musicu.fcg，返回 req_0.data。"""
        body = {
            "comm": {"uin": self.uin, "format": "json", "ct": 19, "cv": 0, "authst": self.key},
            "loginUin": self.uin,
            "req_0": {"module": module, "method": method, "param": param},
        }
        resp = _json(API_URL, json.dumps(body).encode("utf-8"), self._headers(as_json=True))
        result = resp.get("req_0") or {}
        code = result.get("code", resp.get("code"))
        if code not in (0, None):
            raise ApiError(t(f"接口返回错误 (code={code})", f"API error (code={code})"), "api")
        return result.get("data") or {}

    # ---- 搜索 ----

    def search(self, keyword, page=1):
        """搜索单曲的第 page 页，每页最多 API_PAGE 条；没有更多结果时返回空列表。"""
        query = {
            "g_tk": 5381, "uin": self.uin, "format": "json", "inCharset": "utf-8", "outCharset": "utf-8",
            "notice": 0, "platform": "h5", "needNewCode": 1, "w": keyword, "zhidaqu": 1, "catZhida": 1,
            "t": 0, "flag": 1, "ie": "utf-8", "sem": 1, "aggr": 0, "perpage": API_PAGE, "n": API_PAGE,
            "p": page, "remoteplace": "txt.mqq.all",
        }
        url = SEARCH_URL + "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
        resp = _json(url, headers=self._headers())
        if resp.get("code") not in (0, None):
            raise ApiError(t(f"搜索接口返回错误 (code={resp.get('code')})", f"Search API error (code={resp.get('code')})"), "api")
        items = ((resp.get("data") or {}).get("song") or {}).get("list") or []
        if not items and page == 1:       # 主接口没结果时退回到联想接口
            items = self._suggest(keyword)
        return [parse_song(it) for it in items if isinstance(it, dict)]

    def _suggest(self, keyword):
        query = urllib.parse.urlencode({"key": keyword, "format": "json", "inCharset": "utf-8",
                                        "outCharset": "utf-8"}, quote_via=urllib.parse.quote)
        resp = _json(SUGGEST_URL + "?" + query, headers=self._headers())
        return ((resp.get("data") or {}).get("song") or {}).get("itemlist") or []

    def search_albums(self, keyword, page=1):
        """搜专辑。同一个搜索服务里只有 Lite 这个方法名还能返回结果。"""
        data = self._api("music.search.SearchCgiService", "DoSearchForQQMusicLite",
                         {"query": keyword, "search_type": 2, "num_per_page": PAGE_SIZE, "page_num": page})
        items = (data.get("body") or {}).get("item_album") or []
        albums, seen = [], set()
        for it in items:
            album = parse_album(it)
            if album.mid and album.mid not in seen:
                seen.add(album.mid)
                albums.append(album)
        return albums

    def album_tracks(self, album):
        """返回专辑的全部曲目（曲目自带 media_mid，下载时不用再逐首查详情）。"""
        tracks = []
        while True:
            offset = len(tracks)
            query = urllib.parse.urlencode({
                "albummid": album.mid, "song_begin": offset, "g_tk": 5381, "format": "json",
                "inCharset": "utf8", "outCharset": "utf-8", "notice": 0, "platform": "yqq", "needNewCode": 0,
            })
            resp = _json(ALBUM_INFO_URL + "?" + query, headers=self._headers())
            if resp.get("code") not in (0, None):
                raise ApiError(t(f"专辑接口返回错误 (code={resp.get('code')})",
                                 f"Album API error (code={resp.get('code')})"), "api")
            data = resp.get("data") or {}
            # 翻页时如果服务端没理会 song_begin（回显的偏移和请求的不一致），宁缺毋滥也不要重复曲目
            if offset and data.get("song_begin", offset) != offset:
                return tracks
            batch = [parse_song(it) for it in data.get("list") or [] if isinstance(it, dict)]
            tracks.extend(batch)
            # 曲目多于接口单页上限时继续翻
            if not batch or len(tracks) >= int(data.get("total_song_num") or 0):
                return tracks

    # ---- 资源 ----

    def media_mid(self, song):
        """拼资源文件名要用的 media_mid；查不到时退化用 song.mid。"""
        if song.media_mid:
            return song.media_mid
        try:
            data = self._api("music.pf_song_detail_svr", "get_song_detail_yqq", {"song_mid": song.mid})
        except ApiError:
            return song.mid
        return ((data.get("track_info") or {}).get("file") or {}).get("media_mid") or song.mid

    def play_urls(self, song, quality="auto"):
        """返回 ([(音质名, purl), ...] 按优先级排序, [CDN 前缀...])；拿不到时返回 ([], [])。"""
        wanted = quality_candidates(quality)
        names = [QUALITIES[q][0] + self.media_mid(song) + QUALITIES[q][1] for q in wanted]
        data = self._api("vkey.GetVkeyServer", "CgiGetVkey", {
            "filename": names, "guid": str(random.randint(1000000000, 9999999999)),
            "songmid": [song.mid] * len(names), "songtype": [0] * len(names),
            "uin": self.uin, "loginflag": 1, "platform": "20",
        })
        purls = {it.get("filename"): (it.get("purl") or "").strip()
                 for it in data.get("midurlinfo") or [] if isinstance(it, dict)}
        sips = [s.replace("http://", "https://", 1) for s in data.get("sip") or [] if s]
        sips.append(CDN_FALLBACK)
        return [(q, purls[name]) for q, name in zip(wanted, names) if purls.get(name)], sips

    def lyrics(self, song):
        """返回歌词文本（通常是带时间轴的 LRC）；没有歌词时返回空串。"""
        data = self._api("music.musichallSong.PlayLyricInfo", "GetPlayLyricInfo",
                         {"songMID": song.mid, "crypt": 0, "lrc_t": 0, "qrc_t": 0, "roman_t": 0, "trans_t": 0})
        raw = data.get("lyric") or ""
        try:
            raw = base64.b64decode(raw).decode("utf-8-sig", "replace")
        except ValueError:
            pass    # 个别情况下直接就是明文
        return raw.strip()


def parse_cookie(cookie):
    """从 Cookie 串里取出 (uin, 鉴权 key)。"""
    jar = {}
    for part in re.split(r"[;\s]+", cookie):
        k, sep, v = part.partition("=")
        if sep:
            jar[k] = v
    # uin 形如 o0123456789：o + 补零到 10 位的 QQ 号，要去掉前缀和前导零
    uin = re.sub(r"\D", "", jar.get("wxuin") or jar.get("uin") or "").lstrip("0")
    key = jar.get("qqmusic_key") or jar.get("wxrefresh_token") or ""
    return uin or "0", key


def load_cookie(args):
    if args.cookie:
        return args.cookie
    path = args.cookie_file
    if not path:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cookie.txt")
        if not os.path.isfile(path):
            return ""
    with open(path, encoding="utf-8-sig") as fh:
        return fh.read().strip()


def fetch(url, dest, progress=True, retries=2):
    """流式下载到 dest（先写 .part，成功后改名），返回字节数。
    中途断开时保留已经下好的部分，用 Range 接着下，最多重试 retries 次。"""
    part = dest + ".part"
    try:
        done, total, start = 0, 0, time.time()        # done：已经写进 .part 的字节数
        for attempt in range(retries + 1):
            if attempt:
                time.sleep(1)
            headers = {"User-Agent": UA, "Referer": REFERER}
            if done:
                headers["Range"] = f"bytes={done}-"
            req = urllib.request.Request(url, headers=headers)
            try:
                resp = urllib.request.urlopen(req, timeout=30)
            except urllib.error.HTTPError as e:
                raise ApiError(f"HTTP {e.code} {e.reason}", "http") from None
            except OSError as e:
                raise ApiError(t(f"网络错误: {e}", f"Network error: {e}"), "network") from None
            with resp:
                ctype = resp.headers.get("Content-Type", "").lower()
                if "html" in ctype or "json" in ctype:
                    raise ApiError(t("CDN 返回了错误页面（链接可能已失效）",
                                     "The CDN returned an error page (the link may have expired)"), "cdn")
                # 不支持续传的服务器会忽略 Range、回 200 和完整内容，那就从头下
                resume = bool(done) and resp.status == 206
                length = int(resp.headers.get("Content-Length") or 0)
                if resume:
                    m = re.search(r"/(\d+)$", resp.headers.get("Content-Range") or "")
                    total = int(m.group(1)) if m else done + length
                else:
                    total, done = length, 0
                error = ""
                try:
                    with open(part, "ab" if resume else "wb") as fh:
                        while chunk := resp.read(64 * 1024):
                            fh.write(chunk)
                            done += len(chunk)
                            if progress:
                                show_progress(done, total, start)
                except (OSError, http.client.HTTPException) as e:
                    error = t(f"下载中断: {e}", f"Download interrupted: {e}")
                else:
                    if not total or done >= total:
                        break               # 下完了
                    error = t(f"下载不完整 ({done}/{total} 字节)", f"Incomplete download ({done}/{total} bytes)")
                if attempt == retries:
                    raise ApiError(error, "network") from None
                print(t(f"  ! {error}，接着下（第 {attempt + 1}/{retries} 次重试）",
                        f"  ! {error} - resuming (retry {attempt + 1} of {retries})"))
        if not done:
            raise ApiError(t("下载内容为空", "The download was empty"), "empty")
        os.replace(part, dest)
        return done
    finally:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass


# ---------------------------------------------------------------- 音频标签

def _syncsafe(raw):
    return (raw[0] << 21) | (raw[1] << 14) | (raw[2] << 7) | raw[3]


def _utf16(text):
    """ID3v2.3 文本编码 1：带 BOM 的 UTF-16LE，中文在各家播放器里都不会乱码。"""
    return ("\ufeff" + text).encode("utf-16-le")


def _id3_frame(frame_id, payload):
    return frame_id.encode("ascii") + len(payload).to_bytes(4, "big") + b"\x00\x00" + payload


def _id3_text(frame_id, text):
    return _id3_frame(frame_id, b"\x01" + _utf16(text))


def _read_id3(path):
    """读取文件开头的 ID3v2 标签，返回 (标签总长度, 主版本号, {帧ID: 原始帧字节})。

    没有标签，或标签带了扩展头 / 反同步时返回 (0, 0, {})；帧只认 flags 为 0 的，其余丢弃。
    """
    with open(path, "rb") as fh:
        head = fh.read(10)
    if head[:3] != b"ID3" or head[3] not in (3, 4) or head[5] & 0xC0 or any(c & 0x80 for c in head[6:10]):
        return 0, 0, {}
    total = 10 + _syncsafe(head[6:10])
    with open(path, "rb") as fh:
        raw = fh.read(total)
    if len(raw) < total:
        return 0, 0, {}
    frames, pos = {}, 10
    while pos + 10 <= total:
        frame_id, size = raw[pos:pos + 4], raw[pos + 4:pos + 8]
        size = _syncsafe(size) if head[3] == 4 else int.from_bytes(size, "big")
        if (not re.fullmatch(rb"[A-Z0-9]{4}", frame_id) or not 0 < size <= total - pos - 10
                or raw[pos + 8:pos + 10] != b"\x00\x00"):
            break
        frames[frame_id.decode("ascii")] = raw[pos:pos + 10 + size]
        pos += 10 + size
    return total, head[3], frames


def _rewrite(path, head, skip):
    """把文件改写成 head + 原文件从第 skip 字节起的内容。先写临时文件，成功后才替换，失败不影响原文件。"""
    tmp = path + ".tmp"
    try:
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            src.seek(skip)
            dst.write(head)
            shutil.copyfileobj(src, dst, 1 << 20)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _tag_mp3(path, image, mime, title, artist, album, track):
    """MP3：重建 ID3v2.3 标签。QQ 的文件本来就带歌名 / 歌手 / 专辑，原样保留，缺的才补；封面写进 APIC 帧。"""
    total, version, old = _read_id3(path)
    keep = old if version == 3 else {}    # v2.4 的帧可能用 UTF-8 编码，不能原样搬进 v2.3
    frames = []
    for frame_id, text in (("TIT2", title), ("TPE1", artist), ("TALB", album)):
        if frame_id in keep:
            frames.append(keep[frame_id])
        elif text:
            frames.append(_id3_text(frame_id, text))
    frames += [raw for frame_id, raw in keep.items() if frame_id not in ("TIT2", "TPE1", "TALB", "TRCK", "APIC")]
    frames.append(_id3_text("TRCK", f"{track[0]}/{track[1]}") if track else keep.get("TRCK"))
    frames.append(_id3_frame("APIC", b"\x01" + mime.encode("ascii") + b"\x00\x03" + b"\xff\xfe\x00\x00" + image))
    body = b"".join(frame for frame in frames if frame)
    if len(body) >= 1 << 28:
        raise ApiError(t("封面太大，写不进标签", "Cover image too large to fit in the tag"))
    _rewrite(path, b"ID3\x03\x00\x00" + bytes((len(body) >> s) & 0x7F for s in (21, 14, 7, 0)) + body, total)


def _read_flac_blocks(path):
    """读取 FLAC 的元数据块，返回 (音频起始偏移, [(类型, 数据), ...])；结构不对时返回 (0, [])。"""
    with open(path, "rb") as fh:
        if fh.read(4) != b"fLaC":
            return 0, []
        blocks, offset = [], 4
        while True:
            header = fh.read(4)
            size = int.from_bytes(header[1:], "big") if len(header) == 4 else -1
            data = fh.read(size) if size >= 0 else b""
            if size < 0 or len(data) < size:
                return 0, []
            blocks.append((header[0] & 0x7F, data))
            offset += 4 + size
            if header[0] & 0x80:
                return offset, blocks


def _tag_flac(path, image, mime, title, artist, album, track):
    """FLAC：重写 VORBIS_COMMENT（歌曲信息）和 PICTURE（封面）两个块，其余块原样保留。"""
    offset, blocks = _read_flac_blocks(path)
    if not blocks or blocks[0][0] != 0:
        raise ApiError(t("FLAC 文件结构异常", "Unrecognized FLAC file structure"))
    comments = {"TITLE": title, "ARTIST": artist, "ALBUM": album}
    if track:
        comments["TRACKNUMBER"], comments["TOTALTRACKS"] = str(track[0]), str(track[1])
    vendor = b"qqmusic.py"
    lines = [f"{k}={v}".encode("utf-8") for k, v in comments.items() if v]
    vorbis = (len(vendor).to_bytes(4, "little") + vendor + len(lines).to_bytes(4, "little")
              + b"".join(len(line).to_bytes(4, "little") + line for line in lines))
    picture = (b"\x00\x00\x00\x03" + len(mime).to_bytes(4, "big") + mime.encode("ascii")
               + bytes(20) + len(image).to_bytes(4, "big") + image)
    blocks = [(kind, data) for kind, data in blocks if kind not in (4, 6)] + [(4, vorbis), (6, picture)]
    head = b"fLaC" + b"".join(bytes([(0x80 if i == len(blocks) - 1 else 0) | kind])
                              + len(data).to_bytes(3, "big") + data for i, (kind, data) in enumerate(blocks))
    _rewrite(path, head, offset)


def tag_audio(path, image, mime, title, artist, album, track=None):
    """把封面写进音频文件，顺带补齐歌曲信息：MP3 写 ID3v2.3，FLAC 写元数据块。track 为 (序号, 总数)。"""
    with open(path, "rb") as fh:
        magic = fh.read(4)
    info = (title, artist, album, track)
    if magic == b"fLaC":
        _tag_flac(path, image, mime, *info)
    elif magic[:3] == b"ID3" or (magic[0] == 0xFF and magic[1] & 0xE0 == 0xE0):
        _tag_mp3(path, image, mime, *info)
    else:
        raise ApiError(t("不是 MP3 / FLAC，无法写入封面", "Not an MP3 / FLAC file, so the cover can\'t be written"))


def has_embedded_cover(path):
    """音频文件里是否已经有封面。"""
    with open(path, "rb") as fh:
        if fh.read(4) == b"fLaC":
            return any(kind == 6 for kind, _ in _read_flac_blocks(path)[1])
    return "APIC" in _read_id3(path)[2]


def image_mime(data):
    for magic, mime in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif")):
        if data.startswith(magic):
            return mime
    return "image/jpeg"


_cover_cache = {}


def load_cover(song):
    """取封面图片的字节；同一张专辑只下载一次。拿不到返回 None。"""
    if song.album_mid not in _cover_cache:
        data = None
        for url in cover_urls(song.album_mid):
            try:
                data = _request(url, headers={"User-Agent": UA, "Referer": REFERER})
            except ApiError:
                continue
            break
        _cover_cache[song.album_mid] = data
    return _cover_cache[song.album_mid]


def embed_cover(song, path, track=None):
    """把封面写进已下载的音频文件（-c 选项）。"""
    image = load_cover(song)
    if not image:
        print(t("  - 没有封面信息", "  - No cover available") if not song.album_mid
              else t("  × 封面下载失败，未写入文件", "  × Cover download failed - nothing was written"))
        return
    try:
        if has_embedded_cover(path):
            print(t("  - 文件里已有封面，跳过", "  - File already has a cover, skipped"))
            return
        tag_audio(path, image, image_mime(image), song.name, "、".join(song.singers), song.album, track)
    except (ApiError, OSError) as e:
        print(t(f"  × 写入封面失败: {e}", f"  × Failed to write the cover: {e}"))
    else:
        print(t(f"  √ 封面已写入文件（{human_size(len(image))}）", f"  √ Cover embedded ({human_size(len(image))})"))


# ---------------------------------------------------------------- 显示

def disp_width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def pad(text, width):
    return text + " " * max(0, width - disp_width(text))


def truncate(text, width):
    if disp_width(text) <= width:
        return text
    out = ""
    for c in text:
        if disp_width(out + c) > width - 1:
            break
        out += c
    return out + "…"


def human_size(num):
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f}{unit}" if unit in ("B", "KB") else f"{num:.1f}{unit}"
        num /= 1024


def fmt_time(sec):
    sec = int(sec or 0)
    return f"{sec // 60:02d}:{sec % 60:02d}"


progress_callback = None      # 图形界面把它设成 (已下载字节, 总字节) 的回调，进度就交给它显示


def show_progress(done, total, start):
    if progress_callback:
        progress_callback(done, total)
        return
    if not sys.stdout.isatty():
        return
    elapsed = max(time.time() - start, 0.001)
    speed = f"{human_size(done / elapsed)}/s"
    if total:
        pct = min(done * 100 // total, 100)
        bar = "█" * (pct * 20 // 100) + "░" * (20 - pct * 20 // 100)
        text = f"    {bar} {pct:3d}%  {human_size(done)}/{human_size(total)}  {speed}"
    else:
        text = t(f"    已下载 {human_size(done)}  {speed}", f"    Downloaded {human_size(done)}  {speed}")
    sys.stdout.write("\r" + pad(text, 72))
    sys.stdout.flush()


def table_width(fixed, min_flex, max_flex):
    """按终端宽度算出弹性列的总宽度。"""
    width = shutil.get_terminal_size().columns or 100
    return min(max(width - fixed, min_flex), max_flex)


def print_table(songs, quality):
    flex = table_width(fixed=25, min_flex=54, max_flex=86)
    w_name, w_singer, w_album = flex * 40 // 100, flex * 24 // 100, flex * 36 // 100
    print()
    print(pad("#", 4) + "  " + pad(t("歌名", "Song"), w_name) + pad(t("歌手", "Artist"), w_singer)
          + pad(t("专辑", "Album"), w_album) + pad(t("时长", "Time"), 6) + pad(t("大小", "Size"), 8) + t("备注", "Notes"))
    print("-" * (flex + 26))
    size_key = quality if quality in QUALITIES else "128"
    for i, s in enumerate(songs, 1):
        size = human_size(s.sizes.get(size_key)) if s.sizes.get(size_key) else "-"
        print(pad(str(i), 4) + "  " + pad(truncate(s.name, w_name - 1), w_name)
              + pad(truncate(t("、", ", ").join(s.singers), w_singer - 1), w_singer)
              + pad(truncate(s.album, w_album - 1), w_album)
              + pad(fmt_time(s.interval), 6) + pad(size, 8) + ("VIP" if s.vip else ""))


def print_album_table(albums):
    flex = table_width(fixed=18, min_flex=40, max_flex=100)
    w_name, w_singer = flex * 55 // 100, flex * 45 // 100
    print()
    print(pad("#", 4) + "  " + pad(t("专辑", "Album"), w_name) + pad(t("歌手", "Artist"), w_singer) + t("发行", "Released"))
    print("-" * (flex + 18))
    for i, a in enumerate(albums, 1):
        print(pad(str(i), 4) + "  " + pad(truncate(a.name, w_name - 1), w_name)
              + pad(truncate(a.singer, w_singer - 1), w_singer) + a.date)


def banner(output):
    """交互模式开头的那几行说明。"""
    bar = "=" * 53
    return t(f"""
{bar}
   QQ音乐 搜索下载小工具
   输入关键词 -> 选序号 -> 下载到 {output}
   搜整张专辑：关键词前加「专辑 」，如：专辑 叶惠美
   仅供个人学习试听使用，请支持正版
{bar}""", f"""
{bar}
   QQ Music Downloader
   Type a keyword -> pick numbers -> download to {output}
   Whole albums: prefix the keyword with "album ", e.g. album 叶惠美
   For personal study and sampling only - please support the artists
{bar}""")


# ---------------------------------------------------------------- 流程

def parse_query(text, album=False):
    """解析关键词前缀：「专辑 xxx」/「album xxx」搜专辑，「歌曲 xxx」/「song xxx」搜单曲。返回 (类型, 关键词)。"""
    m = re.match(r"(?:(专辑|album)\s+(.+)|(歌曲|song)\s+(.+))", text.strip(), re.I)
    if m:
        return ("album", m.group(2).strip()) if m.group(1) else ("song", m.group(4).strip())
    return ("album" if album else "song"), text.strip()


def parse_selection(text, count):
    """把 "1,3-5 7" 解析成序号列表（去重、限定在 1..count 内）；看不懂时返回 []。"""
    text = text.strip().lower()
    if text in ("all", "a"):
        return list(range(1, count + 1))
    nums = []
    for tok in re.split(r"[\s,，、]+", text):
        m = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", tok)
        if not m:
            return []
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        nums.extend(range(min(a, b), max(a, b) + 1))
    return sorted({n for n in nums if 1 <= n <= count})


def safe_filename(name, maxlen=120):
    """去掉 Windows 文件名里的非法字符（替换成全角，保持可读）。"""
    bad = {"<": "＜", ">": "＞", ":": "：", '"': "＂", "/": "／", "\\": "＼", "|": "｜", "?": "？", "*": "＊"}
    # 先压空白再过滤不可见字符：U+00A0 之类也算空白，但 isprintable() 对它们返回 False
    name = re.sub(r"\s+", " ", name)
    name = "".join(bad.get(c, c) for c in name if c.isprintable())
    name = name.strip().rstrip(". ")
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
    if name.split(".")[0].upper() in reserved:
        name = "_" + name
    while name and disp_width(name) > maxlen:
        name = name[:-1]
    return name.rstrip(". ") or t("未命名", "Untitled")


def save_lyrics(api, song, dest_dir, stem):
    """按 -l 选项保存歌词。"""
    try:
        text = api.lyrics(song)
    except ApiError as e:
        print(t(f"  × 歌词获取失败: {e}", f"  × Failed to get lyrics: {e}"))
        return
    if not text.strip():
        print(t("  - 这首歌没有歌词", "  - This song has no lyrics"))
        return
    timed = bool(LRC_TIMESTAMP.search(text))
    path = os.path.join(dest_dir, stem + (".lrc" if timed else ".txt"))
    if os.path.exists(path):
        print(t(f"  - 歌词已存在: {path}", f"  - Lyrics already exist: {path}"))
        return
    try:
        with open(path, "w", encoding="utf-8-sig", newline="\n") as fh:
            fh.write(text.replace("\r\n", "\n"))
    except OSError as e:
        print(t(f"  × 歌词保存失败: {e}", f"  × Failed to save lyrics: {e}"))
    else:
        print(t(f"  √ 歌词 -> {path}", f"  √ Lyrics -> {path}")
              + ("" if timed else t("（没有时间轴，存为纯文本）", " (no timestamps, saved as plain text)")))


class SongResult:
    """download_song 的返回值：ok 为真表示下好了（或者文件本来就在）。

    没下好时 reason 是原因代号："vip" 需要 VIP 账号、"unlicensed" 可能无版权或已下架、"url" 拿不到下载地址、
    "mkdir" 建不了保存目录、"download" 文件没下下来；detail 是具体说明，kind 是出错类别（见 ApiError）。
    """

    def __init__(self, ok, reason="", detail="", kind=""):
        self.ok, self.reason, self.detail, self.kind = ok, reason, detail, kind

    def __bool__(self):
        return self.ok


def download_song(api, song, args, dest_dir=None, stem=None, track=None):
    """下载一首歌（以及 -l / -c 要的歌词、封面），返回 SongResult，下好了为真。

    dest_dir / stem 可指定保存位置和文件名主干，track 为 (序号, 总数)；这三个在下载专辑时用。
    """
    print(f"\n→ {'[%d/%d] ' % track if track else ''}{song.title}" + ("  [VIP]" if song.vip else ""))
    try:
        candidates, sips = api.play_urls(song, args.quality)
    except ApiError as e:
        print(t(f"  × 获取下载地址失败: {e}", f"  × Failed to get the download URL: {e}"))
        return SongResult(False, "url", str(e), e.kind)
    if not candidates:
        reason = (t("VIP 歌曲需要登录 VIP 账号的 Cookie（见 --help）",
                    "VIP songs need the Cookie of a logged-in VIP account (see --help)")
                  if song.vip else t("可能无版权或已下架", "possibly unlicensed or taken down"))
        print(t("  × 拿不到下载地址：", "  × No download URL: ") + reason)
        return SongResult(False, "vip" if song.vip else "unlicensed")
    # auto 模式本来就允许降级，只在用户明确指定了音质时才提示
    if args.quality != "auto" and candidates[0][0] != args.quality:
        print(t(f"  ! {QUALITIES[args.quality][2]} 音质不可用，已降级为 {QUALITIES[candidates[0][0]][2]}",
                f"  ! {QUALITIES[args.quality][2]} not available, downgraded to {QUALITIES[candidates[0][0]][2]}"))
    try:
        os.makedirs(dest_dir or args.output, exist_ok=True)
    except OSError as e:
        print(t(f"  × 无法创建保存目录 {dest_dir or args.output}: {e}",
                f"  × Can't create the folder {dest_dir or args.output}: {e}"))
        return SongResult(False, "mkdir", str(e))
    dest_dir = dest_dir or args.output
    stem = safe_filename(stem or song.title)
    # 接口偶尔会给出 CDN 上并不存在的文件，所以某一档下载失败时继续试下一档
    last = None
    for quality, purl in candidates:
        dest = os.path.join(dest_dir, stem + QUALITIES[quality][1])
        if os.path.exists(dest):
            print(t(f"  - 文件已存在，跳过: {dest}", f"  - File already exists, skipped: {dest}"))
            break
        urls = [purl] if purl.startswith("http") else [urllib.parse.urljoin(sip, purl) for sip in sips]
        for url in urls:
            try:
                size = fetch(url, dest)
            except ApiError as e:
                last = e
                continue
            if sys.stdout.isatty():
                print()
            print(t(f"  √ 已保存 {human_size(size)} {QUALITIES[quality][2]} -> {dest}",
                    f"  √ Saved {human_size(size)} {QUALITIES[quality][2]} -> {dest}"))
            break
        else:
            continue
        break
    else:
        print(t(f"  × 下载失败: {last}", f"  × Download failed: {last}"))
        return SongResult(False, "download", str(last), last.kind)
    if args.cover:
        embed_cover(song, dest, track)
    if args.lyrics:
        save_lyrics(api, song, dest_dir, stem)
    return SongResult(True)


class AlbumResult:
    """download_album 的返回值。

    done / skipped 是下好的、按 -s 跳过的曲目数；failed 是没下下来的曲目，每项是 (歌曲, 原因代号, 说明, 出错类别)，
    代号和类别见 SongResult；error 是整张专辑没能开始下载的原因 (代号, 说明)，例如曲目列表拿不到。
    按真值判断时，没有任何失败才算真（命令行和图形界面只用到这一点）。
    """

    def __init__(self, done=0, failed=(), skipped=0, error=None):
        self.done, self.failed, self.skipped, self.error = done, list(failed), skipped, error

    def __bool__(self):
        return not self.failed and self.error is None


def download_album(api, album, args):
    """把整张专辑下载到「歌手 - 专辑名」子文件夹，曲目按序号命名；返回 AlbumResult。"""
    print(t(f"\n→ 专辑：{album.title}", f"\n→ Album: {album.title}")
          + (t(f"（{album.date}）", f" ({album.date})") if album.date else ""))
    try:
        tracks = api.album_tracks(album)
    except ApiError as e:
        print(t(f"  × 获取专辑曲目失败: {e}", f"  × Failed to get the track list: {e}"))
        return AlbumResult(error=("tracks", str(e)))
    if not tracks:
        print(t("  × 这张专辑没有曲目", "  × This album has no tracks"))
        return AlbumResult(error=("empty", ""))
    print_table(tracks, args.quality)
    # -s：VIP 曲目直接跳过，不去逐首请求。序号仍按专辑原顺序，所以文件名会留空号
    skipped = [track for track in tracks if args.skip_vip and track.vip]
    if skipped:
        if len(skipped) == len(tracks):
            print(t(f"  这张专辑的 {len(tracks)} 首曲目都是 VIP，按 -s 的要求全部跳过，没有下载任何文件",
                    f"  All {len(tracks)} tracks of this album are VIP, so per -s they were all skipped "
                    "and nothing was downloaded"))
            return AlbumResult(0, (), len(skipped))
        print(t(f"  按 -s 的要求跳过 {len(skipped)} 首 VIP 曲目：", f"  Skipped {len(skipped)} VIP tracks per -s: ")
              + t("、", ", ").join(track.name for track in skipped[:8])
              + (t(f" 等 {len(skipped)} 首", f" ({len(skipped)} in total)") if len(skipped) > 8 else ""))
    folder = os.path.join(args.output, safe_filename(album.title))
    failed, done = [], 0
    for i, song in enumerate(tracks, 1):
        if args.skip_vip and song.vip:
            continue
        result = download_song(api, song, args, dest_dir=folder, stem=f"{i:02d}. {song.title}",
                               track=(i, len(tracks)))
        done += bool(result)
        if not result:
            failed.append((song, result.reason, result.detail, result.kind))
        time.sleep(0.3)
    print(t(f"\n  专辑完成：成功 {done} 首，失败 {len(failed)} 首",
            f"\n  Album finished: {done} ok, {len(failed)} failed")
          + (t(f"，跳过 {len(skipped)} 首 VIP", f", {len(skipped)} VIP skipped") if skipped else "") + f" -> {folder}")
    if failed:
        print(t("  失败曲目：", "  Failed tracks: ") + t("、", ", ").join(song.title for song, *_ in failed))
        if not api.key and any(song.vip for song, *_ in failed):
            print(t("  提示：VIP 歌曲需要登录 VIP 账号的 Cookie（见 --help）",
                    "  Tip: VIP songs need the Cookie of a logged-in VIP account (see --help)"))
    return AlbumResult(done, failed, len(skipped))


def ask(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None


class Pager:
    """把接口的分页结果排成每页 PAGE_SIZE 条的显示页。

    开了 -s 时，一个显示页要凑满 20 首非 VIP 歌曲，所以不够会往后多拉几个接口页；拉下来的结果都留着，
    已经取过的页（往前翻或往后翻）不再发请求。
    """

    def __init__(self, api, args, kind, text):
        self.api, self.kind, self.text = api, kind, text
        self.skip = kind == "song" and args.skip_vip
        self.pages = {}        # 显示页码 -> (条目列表, 列表下方的说明文字或 None)
        self.hidden = 0        # 到目前为止按 -s 跳过的 VIP 总数
        self.pending = []      # 已经拉下来、还没排进显示页的条目
        self.next_api = 1      # 下一个要拉的接口页
        self.done = False      # 接口已经返回过空页，结果取完了
        self.vip_heavy = False # 这个关键词 VIP 很多，凑一页要往后查不少接口页
        self.facts = {}      # 显示页码 -> (跳过的 VIP 数, 查了的接口页数, 结果是否取完, 条目数)，说明文字由它生成

    @property
    def finished(self):
        """接口的结果是否已经全部排进显示页。"""
        return self.done and not self.pending

    def page(self, number):
        """第 number 个显示页，返回 (条目列表, 说明文字或 None)；还没排到的就往后取。"""
        while len(self.pages) < number and not self.finished:
            self._extend()
        return self.pages.get(number, ([], None))

    def _extend(self):
        """往后排一个显示页。"""
        number = len(self.pages) + 1
        if self.kind == "album":
            albums = self.api.search_albums(self.text, number)
            self.done = self.done or not albums
            self.pages[number] = (albums, None)
            return
        items, hidden, fetched = [], 0, 0
        try:
            # 已经拉回来的先排完；还要不要继续拉，看接口是否取完、有没有查到上限
            while len(items) < PAGE_SIZE and (self.pending or (not self.done and fetched < SCAN_PAGES)):
                if not self.pending:
                    # 第一页只拉一个接口页就够大多数关键词用；不够的话之后每次并发多拉几页
                    count = SCAN_WORKERS if fetched or self.vip_heavy else 1
                    if fetched:
                        self._status(t(f"正在跳过 VIP 往后找：已查 {fetched} 页，找到 {len(items)} 首…",
                                       f"Skipping VIP and looking further: {fetched} pages checked, {len(items)} found…"))
                    self.pending = self._pull(count)
                    fetched += count
                    continue               # 拉回来可能是空的（已经到底），交给循环条件判断
                song = self.pending.pop(0)
                if self.skip and song.vip:
                    hidden += 1
                else:
                    items.append(song)
        finally:
            self._status("")               # 中途出错或按 Ctrl+C 时也不要把状态行留在屏幕上
        self.hidden += hidden
        self.vip_heavy = fetched > 1
        self.facts[number] = (hidden, fetched, self.done, len(items))
        self.pages[number] = (items, self.note_text(number))

    def note_text(self, number):
        """第 number 个显示页下面那行说明，没有就返回 None。数字留在 self.facts 里，所以切换语言后能重新生成。"""
        hidden, fetched, done, shown = self.facts.get(number, (0, 0, True, PAGE_SIZE))
        note = None
        if hidden:
            note = t(f"开了 -s：跳过 {hidden} 首 VIP", f"-s on: {hidden} VIP songs skipped")
            if fetched > 1:
                note += t(f"，往后多查了 {fetched - 1} 页", f"; {fetched - 1} extra pages fetched")
        if shown < PAGE_SIZE:
            end = (t("后面没有更多结果了", "No more results") if done
                   else t(f"已经查了 {fetched} 页，先显示找到的，按 n 继续",
                          f"{fetched} pages checked so far - press n to load more"))
            note = note + t("；", "; ") + end if note else end
        return note

    def _pull(self, count):
        """拉接下来的 count 个接口页并按顺序拼成一个列表（count 大于 1 时并发）；遇到空页就说明结果取完了。"""
        nums = list(range(self.next_api, self.next_api + count))
        if count == 1:
            pages = [self.api.search(self.text, nums[0])]
        else:
            with ThreadPoolExecutor(count) as pool:
                pages = list(pool.map(lambda n: self.api.search(self.text, n), nums))
        self.next_api = nums[-1] + 1
        items = []
        for page in pages:
            if not page:
                self.done = True
                break
            items += page
        return items

    def _status(self, text):
        """在当前行刷新一条状态；输出不是终端时什么都不打印。"""
        if sys.stdout.isatty():
            sys.stdout.write("\r" + pad(text, 64))
            sys.stdout.flush()


def show_results(items, kind, text, page, quality, note=None):
    """打印「关键词 第 N 页」和对应的列表（歌曲或专辑）；note 是列表下面的一行说明。"""
    print(t(f"\n「{text}」第 {page} 页：", f'\n"{text}" - page {page}:'))
    if kind == "album":
        print_album_table(items)
    else:
        print_table(items, quality)
    if note:
        print(t(f"（{note}）", f"({note})"))


def nothing_found(pager, text):
    """第一页就没有可显示的结果时的提示。"""
    if pager.skip and pager.hidden:
        return t(f"没有搜到「{text}」里非 VIP 的歌曲（已按 -s 隐藏 {pager.hidden} 首 VIP）",
                 f'No non-VIP songs found for "{text}" ({pager.hidden} VIP songs hidden by -s)')
    return t(f"没有搜到「{text}」", f'Nothing found for "{text}"')


def run_direct(api, args, keyword):
    """命令行给了 -n / -f：搜第 -p 页，直接下载指定序号。"""
    selection = "1" if args.first else args.numbers
    kind, text = parse_query(keyword, args.album)
    pager, page = Pager(api, args, kind, text), max(args.page, 1)
    try:
        items, note = pager.page(page)
    except ApiError as e:
        print(t(f"搜索失败: {e}", f"Search failed: {e}"))
        return 1
    if not items:
        print(nothing_found(pager, text) if page == 1 else t(f"「{text}」没有第 {page} 页", f'"{text}" has no page {page}'))
        return 1
    show_results(items, kind, text, page, args.quality, note)
    nums = parse_selection(selection, len(items))
    if not nums:
        print(t(f"\n序号无效: {selection}（可写 1、1,3、3-6 或 all）",
                f'\nInvalid selection: {selection} (use 1, 1,3, 3-6 or all)'))
        return 2
    results = []
    for i in nums:
        if kind == "album":
            results.append(download_album(api, items[i - 1], args))
        else:
            results.append(download_song(api, items[i - 1], args))
        time.sleep(0.3)
    ok = sum(map(bool, results))
    if kind == "album":
        print(t(f"\n完成：共 {len(results)} 张专辑，其中 {len(results) - ok} 张有曲目未能下载",
                f"\nDone: {len(results)} album(s), {len(results) - ok} with tracks that failed to download"))
    else:
        print(t(f"\n完成：成功 {ok} 首，失败 {len(results) - ok} 首", f"\nDone: {ok} succeeded, {len(results) - ok} failed"))
    return 0 if ok == len(results) else 1


def run_interactive(api, args, keyword=None):
    """交互模式：关键词 -> 翻页 / 选序号 -> 下载，循环直到退出。"""
    print(banner(os.path.abspath(args.output)))
    while True:
        if keyword is None:
            keyword = ask(t("\n请输入歌名 / 歌手 / 专辑关键词（回车或 q 退出）: ",
                           "\nEnter a song / artist / album keyword (Enter or q to quit): "))
            if not keyword or keyword.lower() in ("q", "quit", "exit"):
                return 0
        kind, text = parse_query(keyword, args.album)
        pager, page = Pager(api, args, kind, text), max(args.page, 1)
        while True:
            try:
                items, note = pager.page(page)
            except ApiError as e:
                print(t(f"搜索失败: {e}", f"Search failed: {e}"))
                if page == 1:
                    break
                page -= 1          # 退回已经取到过的上一页，不用从头再搜
                continue
            if not items:
                if page > 1:
                    print(t("没有更多结果了", "No more results"))
                    page -= 1
                    continue
                print(nothing_found(pager, text))
                break
            show_results(items, kind, text, page, args.quality, note)
            sel = ask(t("输入序号下载（如 1 / 1,3-5 / all）  n=下一页  b=上一页  回车=新搜索  q=退出: ",
                        "Numbers to download (e.g. 1 / 1,3-5 / all)  n=next page  b=previous page  "
                        "Enter=new search  q=quit: "))
            if sel is None:
                return 0
            cmd = sel.lower()
            if cmd in ("q", "quit", "exit"):
                return 0
            if cmd == "":
                break
            if cmd in ("n", "next"):
                page += 1
                continue
            if cmd in ("b", "p"):
                page = max(1, page - 1)
                continue
            nums = parse_selection(sel, len(items))
            if not nums:
                print(t("  看不懂这个输入，请输入序号", "  Can\'t read that - please enter numbers"))
                continue
            for i in nums:
                if kind == "album":
                    download_album(api, items[i - 1], args)
                else:
                    download_song(api, items[i - 1], args)
                time.sleep(0.3)
        keyword = None


def argv_language(argv):
    """命令行里写了 --lang 就返回它的值，没写返回 None。建参数解析器之前要先知道语言，帮助信息才用对的语言。"""
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--lang="):
            return arg[len("--lang="):]
    return None


def build_parser(argv=None):
    chosen = argv_language(sys.argv[1:] if argv is None else argv)
    if chosen is not None:
        set_language(chosen)
    parser = argparse.ArgumentParser(
        description=t("QQ音乐搜索下载小工具", "QQ Music Downloader"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=t("Cookie 说明（下载 VIP 歌曲需要 VIP 账号）:\n"
                 "  浏览器登录 y.qq.com -> F12 -> Network -> 任一请求的 Request Headers 里\n"
                 "  复制整行 Cookie，存成脚本同目录下的 cookie.txt（自动读取），\n"
                 "  或用 --cookie-file 指定文件 / --cookie 直接传入。",
                 "Cookie (needed for VIP songs, with a VIP account):\n"
                 "  Log in to y.qq.com -> F12 -> Network -> open any request and find Cookie under\n"
                 "  Request Headers. Copy the whole line and save it as cookie.txt next to this\n"
                 "  script (loaded automatically), or pass --cookie-file / --cookie."),
    )
    parser.add_argument("keyword", nargs="*", help=t("搜索关键词；不填则进入交互模式", "Search keyword; leave it out for interactive mode"))
    parser.add_argument("-n", "--numbers", help=t("直接下载的序号，如 1,3-5 或 all；不填则搜索后手动选择",
                                                  "Numbers to download right away, e.g. 1,3-5 or all; leave it out to pick after searching"))
    parser.add_argument("-f", "--first", action="store_true", help=t("等价于 -n 1", "Same as -n 1"))
    parser.add_argument("-p", "--page", type=int, default=1,
                        help=t("搜索结果的页码，默认 1（开了 -s 时指过滤掉 VIP 之后的页码）",
                               "Page of search results, default 1 (with -s: the page number after VIP songs are filtered out)"))
    parser.add_argument("-q", "--quality", choices=["auto", "128", "320", "flac"], default="auto",
                        help=t("音质：auto（默认，优先 320k，拿不到降到 128k）/ 128 / 320 / flac",
                               "Audio quality: auto (default; prefers 320k, falls back to 128k) / 128 / 320 / flac"))
    parser.add_argument("-o", "--output", default="downloads", help=t("保存目录，默认 ./downloads", "Output folder, default ./downloads"))
    parser.add_argument("-l", "--lyrics", action="store_true", help=t("同时保存歌词（.lrc）", "Also save the lyrics (.lrc)"))
    parser.add_argument("-c", "--cover", action="store_true", help=t("把封面写进音频文件（MP3 / FLAC）", "Embed the cover in the audio file (MP3 / FLAC)"))
    parser.add_argument("-a", "--album", action="store_true",
                        help=t("搜索并下载整张专辑（也可以在关键词前加「专辑 」）",
                               'Search for and download whole albums (or prefix the keyword with "album ")'))
    parser.add_argument("-s", "--skip-vip", action="store_true",
                        help=t("无视 VIP 歌曲：搜索结果里不显示（会自动往后多查几页，凑满 20 首），下载专辑时直接跳过",
                               "Skip VIP songs: hide them from the results (extra pages are fetched to fill the list "
                               "back up to 20) and skip them when downloading albums"))
    parser.add_argument("--cookie", help=t("登录 Cookie 字符串", "Login Cookie string"))
    parser.add_argument("--cookie-file", help=t("保存 Cookie 的文本文件，默认读取脚本目录下的 cookie.txt",
                                                "Text file with the login Cookie; defaults to cookie.txt next to this script"))
    parser.add_argument("--lang", choices=("auto", "zh", "en"), default="auto",
                        help=t("界面语言：auto 跟随系统（默认）/ zh 中文 / en 英文",
                               "Interface language: auto follows the system (default) / zh Chinese / en English"))
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    set_language(args.lang)
    try:
        api = QQMusic(load_cookie(args))
    except OSError as e:
        print(t(f"读取 Cookie 文件失败: {e}", f"Failed to read the Cookie file: {e}"))
        return 2
    if api.key:
        print(t(f"已加载登录 Cookie（uin={api.uin}），可下载该账号有权限的歌曲",
                f"Login Cookie loaded (uin={api.uin}): songs this account can play can be downloaded"))
    if args.skip_vip:
        print(t("已开启 -s：搜索结果不显示 VIP 歌曲（自动往后多查几页，凑满 20 首），下载专辑时跳过 VIP 曲目",
                "-s is on: VIP songs are hidden from the results (extra pages are fetched to fill each page to 20) "
                "and skipped when downloading albums"))
    try:
        if args.keyword:
            keyword = " ".join(args.keyword)
            if args.numbers is None and not args.first:
                return run_interactive(api, args, keyword)
            return run_direct(api, args, keyword)
        return run_interactive(api, args)
    except KeyboardInterrupt:
        print(t("\n已取消", "\nCancelled"))
        return 130


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        # 双击运行时窗口会一闪而过，所以崩溃时停下来让人看到报错
        import traceback
        traceback.print_exc()
        if sys.stdin.isatty():
            ask(t("\n程序出错了，按回车键退出...", "\nSomething went wrong - press Enter to exit..."))
        sys.exit(1)
