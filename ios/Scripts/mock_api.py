#!/usr/bin/env python3
"""QQ 音乐接口的本地替身，只在自动化测试里用。

GitHub 的服务器在美国，QQ 音乐的接口不认那边的地址（实测返回 HTTP 500），所以模拟器测试里把应用指到这里：
应用带着环境变量 QQMUSIC_API_BASE=<这里的地址> 启动，backend.py 就把所有接口地址换到这个地址下。
返回的内容照着 qqmusic.py 解析的字段来写；歌曲、歌词、图片都是现编的，音频是一段正弦波，不涉及任何真实的音乐。
真实接口长什么样见 README 的「接口说明」。

用法：python3 mock_api.py [端口，默认 8765]。每个请求往标准输出记一行。
"""
import base64
import json
import re
import struct
import sys
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ARTIST = "Mock Artist"
GUEST = "Guest Singer"
# 专辑：(mid, 名字, 歌手, 发行日期)
ALBUMS = [("mockalbum001", "Mock Album", ARTIST, "2024-01-01"),
          ("mockalbum002", "Second Album", GUEST, "2023-06-01")]
# 歌曲：(mid, 歌名, 歌手, 所在专辑的 mid, 时长秒, 是不是 VIP)，也是搜索结果里的顺序
SONGS = [("mocksong001", "Song One", [ARTIST], "mockalbum001", 210, False),
         ("mocksong002", "Song Two", [ARTIST, GUEST], "mockalbum001", 195, False),
         ("mocksong003", "Song Three", [ARTIST], "mockalbum001", 243, False),
         ("mocksong004", "Song Four", [ARTIST], "mockalbum002", 180, False),
         ("mocksong005", "Song Five", [ARTIST], "mockalbum002", 201, True),
         ("mocksong006", "Song Six", [GUEST], "mockalbum002", 167, True)]
# 歌词（带时间轴的 LRC，接口里是 base64）
LYRIC = "[00:00.00]This line is made up for the automated test\n[00:02.00]It is not a real song\n"

# 一秒钟 440 Hz 的正弦波：MPEG-2 Layer III，22050 Hz、单声道、32 kbps，41 帧。用 ffmpeg 生成后去掉 Info 帧：
#   ffmpeg -f lavfi -i "sine=frequency=440:duration=1" -ar 22050 -ac 1 -b:a 32k -map_metadata -1 -write_id3v1 0 tone.mp3
# 每首歌的音频就是把它重复若干遍（REPEATS 秒）
TONE = base64.b64decode("""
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
sn4bEX3xPbLv//NCxP8dQnYIKPlEuNyeg/fve30TQe1jduFB3k9wIpccUDLwvJa2oUbDacw3pRra
u+gutCrcPSWbJaNRCcj4VAJMA8AMwRwBTA3A9MAMBIwKwHDDWFwMUCBMw7xTTELCJMC8BUEgCGAs
//NAxOYVynoQAPiEuAGKQbgppS2wsCBQ41TgQ5Twx7uY+//49kf706i7/23nNevytv3f6IAwGBRp
pIAAYeFBiwKRAAhrXmSg8aAmBjspGFyJ+jqojBwPMcgQwQH/8DErwOG3A0IMWcT/80LE6Rb5WhQq
+sSUHDGvC/oGHEgMByHEkOTw+oN1wvuIYTRPGJl4s8UuLAQ8cY4kyaIMbfFKFEg4uA1J8ZgyLxeU
Xi8r+VExzCcYihOGhcMi9SL1Rl/5cNFFw0SLho5gaAQRQqokt37/80DE6RZAWkAfXhAAZIPAc+X/
1/5O//WqTEFNRaqqqkxBTUUzLjk5LjWqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq
qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqv/zQsTrJsnqbHWcoACqqqqqqqqqqqqqqqqqqqqq
qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq
qqqqqqqqqqqqqqqqqqqqqqqqqv/zQMSkAAADSAHAAACqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq
qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq
qqqqqqqqqqqq
""")
REPEATS = 6


def album(mid):
    return next(a for a in ALBUMS if a[0] == mid)


def media_mid(song):
    """拼资源文件名用的 media_mid：接口只在「歌曲详情」和「专辑曲目」里给，搜索结果里没有。"""
    return "media" + song[0][-3:]


def song_item(song, with_media):
    mid, name, singers, album_mid, seconds, vip = song
    item = {"songid": 1000 + int(mid[-3:]), "songmid": mid, "songname": name,
            "singer": [{"name": s} for s in singers], "albummid": album_mid, "albumname": album(album_mid)[1],
            "album": {"mid": album_mid, "name": album(album_mid)[1]},
            "interval": seconds, "pay": {"payplay": 1 if vip else 0},
            "size128": seconds * 16000, "size320": seconds * 40000}
    if with_media:
        item["strMediaMid"] = media_mid(song)
    return item


def audio(song):
    return TONE * REPEATS


def cover_png(rgb, size=64):
    """纯色方块 PNG：签名、IHDR、IDAT（每行开头一个「不过滤」的字节）、IEND。"""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    rows = (b"\x00" + bytes(rgb) * size) * size
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


COVERS = {"mockalbum001": cover_png((49, 194, 124)), "mockalbum002": cover_png((40, 168, 106))}


def search_songs(query):
    """search_for_qq_cp：关键词里带 mock 才有结果；第 2 页起没有了（所以「加载更多」到底了）。"""
    keyword = query.get("w", [""])[0]
    page = int(query.get("p", ["1"])[0])
    items = [] if page > 1 or "mock" not in keyword.lower() else [song_item(s, False) for s in SONGS]
    return {"code": 0, "data": {"song": {"list": items, "totalnum": len(SONGS)}}}


def api_module(module, method, param):
    """musicu.fcg：按 req_0 的 module / method 分发，返回整个响应。"""
    if (module, method) == ("music.search.SearchCgiService", "DoSearchForQQMusicLite"):
        # 搜专辑。名字里的关键词带 <em> 高亮标签，工具会去掉
        page = int(param.get("page_num") or 1)
        query = str(param.get("query") or "")
        items = [] if page > 1 or param.get("search_type") != 2 or "mock" not in query.lower() else [
            {"albummid": mid, "name": name.replace("Mock", "<em>Mock</em>", 1),
             "singer": singer, "publish_date": date, "song_num": 0}
            for mid, name, singer, date in ALBUMS]
        return {"code": 0, "req_0": {"code": 0, "data": {"body": {"item_album": items}, "meta": {"sum": len(ALBUMS), "nextpage": 0}}}}

    if (module, method) == ("music.pf_song_detail_svr", "get_song_detail_yqq"):
        song = next((s for s in SONGS if s[0] == param.get("song_mid")), None)
        track = {"mid": song[0], "file": {"media_mid": media_mid(song)}} if song else {}
        return {"code": 0, "req_0": {"code": 0, "data": {"track_info": track}}}

    if (module, method) == ("vkey.GetVkeyServer", "CgiGetVkey"):
        # 取播放直链。文件名形如 M800media001.mp3（M800 是 320k、M500 是 128k），按顺序和 songmid 对应；
        # 匿名拿不到 VIP 歌的直链（purl 为空），这是 qqmusic.py 判断「需要 VIP」的依据
        files = param.get("filename") or []
        mids = param.get("songmid") or []
        info = []
        for name, mid in zip(files, mids):
            vip = next((s[5] for s in SONGS if s[0] == mid), True)
            info.append({"filename": name, "purl": "" if vip else name + "?vkey=mock", "resultcode": 0})
        return {"code": 0, "req_0": {"code": 0, "data": {"midurlinfo": info, "vkey": "mock", "loginflag": 1}}}

    if (module, method) == ("music.musichallSong.PlayLyricInfo", "GetPlayLyricInfo"):
        return {"code": 0, "req_0": {"code": 0, "data": {
            "lyric": base64.b64encode(LYRIC.encode("utf-8")).decode("ascii"), "trans": "", "qrc": ""}}}

    return {"code": 0, "req_0": {"code": 1000, "data": {}}}       # 别的模块一律当「不存在」


def album_info(query):
    """fcg_v8_album_info_cp.fcg：专辑的全部曲目（一次给全，自带 media_mid）。"""
    mid = query.get("albummid", [""])[0]
    tracks = [s for s in SONGS if s[3] == mid]
    return {"code": 0, "data": {"list": [song_item(s, True) for s in tracks], "total_song_num": len(tracks),
                                "song_begin": int(query.get("song_begin", ["0"])[0])}}


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return status, len(body)

    def json(self, obj):
        return self.send(200, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def route(self, method):
        """按路径分发，返回 (状态码, 字节数)。"""
        url = urlparse(self.path)
        path, query = url.path, parse_qs(url.query)
        if path == "/c.y.qq.com/soso/fcgi-bin/search_for_qq_cp":
            return self.json(search_songs(query))
        if path == "/c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg":
            return self.json({"code": 0, "data": {"song": {"itemlist": []}}})
        if path == "/u.y.qq.com/cgi-bin/musicu.fcg":
            length = int(self.headers.get("Content-Length") or 0)
            request = json.loads(self.rfile.read(length) or b"{}")
            req = request.get("req_0") or {}
            return self.json(api_module(req.get("module"), req.get("method"), req.get("param") or {}))
        if path == "/c.y.qq.com/v8/fcg-bin/fcg_v8_album_info_cp.fcg":
            return self.json(album_info(query))
        if path.startswith("/dl.stream.qqmusic.qq.com/"):
            # 音频。不支持断点续传（不理会 Range，回完整的 200），正好走 qqmusic.fetch 里「从头下」的那条路。
            # 文件名是 M800 或 M500 + media_mid + .mp3（320k 和 128k 两档给同一段音频）
            name = path.rsplit("/", 1)[-1]
            song = next((s for s in SONGS if re.fullmatch(r"M[58]00" + media_mid(s) + r"\.mp3", name)), None)
            return self.send(200, audio(song), "audio/mpeg") if song else self.send(404, b"no such file", "text/plain")
        cover = re.fullmatch(r"/y\.gtimg\.cn/music/photo_new/T002R(?:800x800|300x300)M000([a-z0-9]+)\.jpg", path)
        if cover and cover.group(1) in COVERS:
            return self.send(200, COVERS[cover.group(1)], "image/png")
        return self.send(404, b"not found: " + path.encode("utf-8"), "text/plain")

    def reply(self, method):
        try:
            status, size = self.route(method)
        except Exception as e:                    # 替身自己出错也要回个东西，别让连接悬着
            print("!! %s %s: %r" % (method, self.path[:160], e), flush=True)
            try:
                status, size = self.json({"code": -1, "error": repr(e)})
            except OSError:
                return
        print("%s %s %s -> %d, %d bytes%s" % (time.strftime("%H:%M:%S"), method, self.path[:200], status, size,
                                             " (Range asked)" if self.headers.get("Range") else ""), flush=True)

    def do_GET(self):
        self.reply("GET")

    def do_POST(self):
        self.reply("POST")

    def log_message(self, fmt, *args):            # 请求行由 reply 记，这里不重复
        pass


def serve(port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("QQ Music API stub on http://127.0.0.1:%d" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
