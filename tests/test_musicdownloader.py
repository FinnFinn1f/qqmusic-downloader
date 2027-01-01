# -*- coding: utf-8 -*-
"""统一下载器的自动化测试：不访问真实网络，全部用假接口 / 本地 HTTP 服务验证。"""

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import musicdownloader as m  # noqa: E402


def args(**changes):
    values = dict(quality="auto", output="downloads", lyrics=False, cover=False, skip_vip=False,
                  platform="all", cookie=None, cookie_file=None, qq_cookie=None, qq_cookie_file=None,
                  netease_cookie=None, netease_cookie_file=None, album=False, first=False,
                  numbers=None, page=1, keyword=[])
    values.update(changes)
    return argparse.Namespace(**values)


def qq_song(name, singer="周杰伦", vip=False, album="", alias_live=False, size=1000):
    return m.qq.Song(mid=f"qq-{name}-{singer}", name=name, singers=[singer], album=album, vip=vip,
                     sizes={"128": size, "320": size, "flac": 0})


def ne_song(name, singer="周杰伦", vip=False, unavailable=False, alias=None, album="", size=1000):
    song = m.ne.Song(id=abs(hash((name, singer))) % 1000000, name=name, alias=alias or [], singers=[singer],
                     album=album, fee=1 if vip else 0, sizes={"128": size, "320": size, "flac": 0})
    song.vip = vip
    song.unavailable = unavailable
    return song


class FakeClient:
    """替代真实平台客户端：FakePager 从这个对象里取每一页的条目。"""

    def __init__(self, pages=None, notes=None, hidden=0, errors=None):
        self.pages = pages or {}
        self.notes = notes or {}
        self.hidden = hidden
        self.errors = errors or {}


class FakePager:
    """替代 qqmusic.Pager / netease.Pager。"""

    def __init__(self, client, args_, kind, text):
        self.client, self.kind = client, kind
        self.facts = {}
        self.finished = False
        self.hidden = getattr(client, "hidden", 0)

    def page(self, number):
        error = self.client.errors.get(number)
        if error is not None:
            raise error
        pages = self.client.pages
        items = list(pages.get(number, []))
        if number >= (max(pages) if pages else 0):
            self.finished = True
        self.facts[number] = (self.hidden, 1, self.finished, len(items))
        return items, self.note_text(number)

    def note_text(self, number):
        return self.client.notes.get(number)


class ChineseTestCase(unittest.TestCase):
    def setUp(self):
        m.set_language("zh")


class CookieTests(ChineseTestCase):
    def test_platform_cookie_files_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            m.save_cookies({"qq": " uin=o001234; qqmusic_key=KEY123 \n",
                            "netease": "MUSIC_U=NEKEY; os=pc"}, folder)
            self.assertEqual((Path(folder) / "qq_cookie.txt").read_text(encoding="utf-8"),
                             "uin=o001234; qqmusic_key=KEY123")
            cookies = m.load_cookies(args(), folder)
            self.assertEqual(cookies["qq"], "uin=o001234; qqmusic_key=KEY123")
            self.assertEqual(cookies["netease"], "MUSIC_U=NEKEY; os=pc")

    def test_legacy_cookie_is_routed_by_content(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy = Path(folder) / "cookie.txt"
            legacy.write_text("MUSIC_U=abc; __csrf=1", encoding="utf-8")
            cookies = m.load_cookies(args(), folder)
            self.assertEqual(cookies["netease"], "MUSIC_U=abc; __csrf=1")
            self.assertEqual(cookies["qq"], "")
            legacy.write_text("uin=o001234; qqmusic_key=qkey", encoding="utf-8")
            cookies = m.load_cookies(args(), folder)
            self.assertEqual(cookies["qq"], "uin=o001234; qqmusic_key=qkey")
            self.assertEqual(cookies["netease"], "")

    def test_platform_file_beats_legacy_and_empty_file_means_logged_out(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "cookie.txt").write_text("MUSIC_U=legacy; __csrf=1", encoding="utf-8")
            Path(folder, "netease_cookie.txt").write_text("", encoding="utf-8")
            cookies = m.load_cookies(args(), folder)
            self.assertEqual(cookies["netease"], "")
            Path(folder, "netease_cookie.txt").write_text("MUSIC_U=own", encoding="utf-8")
            self.assertEqual(m.load_cookies(args(), folder)["netease"], "MUSIC_U=own")

    def test_explicit_cookie_arguments_have_priority(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "qq_cookie.txt").write_text("uin=o1; qqmusic_key=file", encoding="utf-8")
            Path(folder, "cookie.txt").write_text("uin=o1; qqmusic_key=legacy", encoding="utf-8")
            cookies = m.load_cookies(args(cookie="uin=o2; qqmusic_key=generic",
                                          qq_cookie="uin=o3; qqmusic_key=explicit"), folder)
            self.assertEqual(cookies["qq"], "uin=o3; qqmusic_key=explicit")
            # 通用 --cookie 在平台专用参数没给时使用
            self.assertEqual(cookies["netease"], "uin=o2; qqmusic_key=generic")

    def test_cookie_platform_detection(self):
        self.assertEqual(m.cookie_platforms("uin=o123; qqmusic_key=k"), {"qq"})
        self.assertEqual(m.cookie_platforms("MUSIC_U=k; os=pc"), {"netease"})
        self.assertEqual(m.cookie_platforms("foo=bar"), {"qq", "netease"})
        self.assertEqual(m.cookie_platforms(""), set())

    def test_build_clients_parses_login_credentials(self):
        clients = m.build_clients({"qq": "uin=o001234; qqmusic_key=QQKEY", "netease": "MUSIC_U=NEKEY"})
        self.assertEqual(clients["qq"].key, "QQKEY")
        self.assertEqual(clients["qq"].uin, "1234")
        self.assertEqual(clients["netease"].key, "NEKEY")
        self.assertIn("MUSIC_U=NEKEY", clients["netease"].cookie)


class ParserTests(ChineseTestCase):
    def test_original_options_and_new_cookie_options_exist(self):
        parser = m.build_parser([])
        parsed = parser.parse_args([])
        self.assertEqual(parsed.platform, "all")
        self.assertEqual(parsed.quality, "auto")
        self.assertEqual(parsed.lang, "auto")
        for name in ("numbers", "first", "page", "output", "lyrics", "cover", "album", "skip_vip",
                     "cookie", "cookie_file", "qq_cookie", "qq_cookie_file", "netease_cookie",
                     "netease_cookie_file", "platform"):
            self.assertTrue(hasattr(parsed, name), name)
        parsed = parser.parse_args(["晴天", "--platform", "netease", "-q", "flac", "-n", "1,3-5",
                                    "-l", "-c", "-s", "--qq-cookie", "a", "--netease-cookie", "b"])
        self.assertEqual(parsed.keyword, ["晴天"])
        self.assertEqual((parsed.platform, parsed.quality, parsed.numbers), ("netease", "flac", "1,3-5"))
        self.assertTrue(parsed.lyrics and parsed.cover and parsed.skip_vip)
        self.assertEqual((parsed.qq_cookie, parsed.netease_cookie), ("a", "b"))


class MergeTests(ChineseTestCase):
    def make_pager(self, qq_client, ne_client, **changes):
        with patch.object(m.qq, "Pager", FakePager), patch.object(m.ne, "Pager", FakePager):
            return m.CombinedPager({"qq": qq_client, "netease": ne_client}, args(**changes), "song", "晴天")

    def test_both_platforms_are_shown_and_duplicates_are_kept(self):
        qq_items = [qq_song("晴天", album="叶惠美", vip=True), qq_song("七里香", album="七里香")]
        ne_items = [ne_song("晴天", album="叶惠美", vip=True), ne_song("稻香", vip=True)]
        pager = self.make_pager(FakeClient({1: qq_items}), FakeClient({1: ne_items}))
        items, note = pager.page(1)
        self.assertEqual(len(items), 4)
        self.assertEqual(Counter(item.platform for item in items), {"qq": 2, "netease": 2})
        self.assertTrue(all(isinstance(item, m.Track) for item in items))
        # 两个平台都有的《晴天》紧挨着出现，另一个平台的同页结果也全部保留
        self.assertEqual([(item.platform, item.name) for item in items],
                         [("qq", "晴天"), ("netease", "晴天"), ("qq", "七里香"), ("netease", "稻香")])
        self.assertIs(items[0].item, qq_items[0])
        self.assertIs(items[1].item, ne_items[0])
        self.assertIsNone(note)
        self.assertTrue(pager.finished)
        self.assertEqual(pager.page(2), ([], None))

    def test_pagination_advances_both_platforms(self):
        pager = self.make_pager(FakeClient({1: [qq_song("A")], 2: [qq_song("B")]}),
                                FakeClient({1: [ne_song("A")], 2: [ne_song("C")]}))
        first, _ = pager.page(1)
        self.assertEqual([(item.platform, item.name) for item in first], [("qq", "A"), ("netease", "A")])
        self.assertFalse(pager.finished)
        second, _ = pager.page(2)
        self.assertEqual([(item.platform, item.name) for item in second], [("qq", "B"), ("netease", "C")])
        self.assertTrue(pager.finished)

    def test_one_platform_failure_keeps_the_other_platform(self):
        pager = self.make_pager(FakeClient({1: [qq_song("晴天")]}),
                                FakeClient(errors={1: m.ne.ApiError("搜索太频繁", "ratelimit")}))
        items, note = pager.page(1)
        self.assertEqual([(item.platform, item.name) for item in items], [("qq", "晴天")])
        self.assertIn("网易云音乐 搜索失败", note)
        self.assertIn("搜索太频繁", note)
        self.assertTrue(pager.finished)

    def test_all_platforms_failing_raises(self):
        pager = self.make_pager(FakeClient(errors={1: m.qq.ApiError("qq 挂了")}),
                                FakeClient(errors={1: m.ne.ApiError("ne 挂了")}))
        with self.assertRaises(m.API_ERRORS):
            pager.page(1)

    def test_single_platform_filter(self):
        pager = self.make_pager(FakeClient({1: [qq_song("晴天")]}), FakeClient({1: [ne_song("晴天")]}),
                                platform="netease")
        # 手动传入平台列表也生效（GUI/CLI 由 selected_platforms 解析）
        with patch.object(m.qq, "Pager", FakePager), patch.object(m.ne, "Pager", FakePager):
            only_ne = m.CombinedPager({"qq": FakeClient({1: [qq_song("晴天")]}),
                                       "netease": FakeClient({1: [ne_song("晴天")]})},
                                      args(), "song", "晴天", platforms=["netease"])
        items, _ = only_ne.page(1)
        self.assertEqual([item.platform for item in items], ["netease"])
        self.assertEqual(m.selected_platforms(args(platform="qq")), ["qq"])
        self.assertEqual(m.selected_platforms(args()), ["qq", "netease"])
        self.assertEqual(len(pager.platforms), 2)

    def test_skip_vip_hidden_counts_and_notes_are_combined(self):
        pager = self.make_pager(FakeClient({1: [qq_song("免费")]}, hidden=5,
                                           notes={1: "开了 -s：跳过 5 首 VIP"}),
                                FakeClient({1: [ne_song("免费")]}, hidden=3,
                                           notes={1: "开了 -s：跳过 3 首下不了的歌"}),
                                skip_vip=True)
        items, note = pager.page(1)
        self.assertEqual(pager.hidden, 8)
        self.assertIn("QQ音乐：开了 -s：跳过 5 首 VIP", note)
        self.assertIn("网易云音乐：开了 -s：跳过 3 首下不了的歌", note)
        self.assertIn("8 首", m.nothing_found(pager, "晴天"))
        self.assertEqual([(item.platform, item.name) for item in items], [("qq", "免费"), ("netease", "免费")])

    def test_note_regenerates_in_new_language(self):
        pager = self.make_pager(FakeClient({1: [qq_song("A")]}, hidden=1,
                                           notes={1: "开了 -s：跳过 1 首 VIP"}),
                                FakeClient({1: [ne_song("A")]}), skip_vip=True)
        pager.page(1)
        self.assertIn("QQ音乐：开了 -s", pager.note_text(1))
        m.set_language("en")
        self.assertIn("QQ Music:", pager.note_text(1))

    def test_track_forwards_platform_fields(self):
        track = m.Track("netease", ne_song("晴天", alias=["Live"], vip=True, unavailable=False))
        self.assertEqual(m.display_name(track), "晴天（Live）")
        self.assertEqual(m.song_note(track), "VIP")
        self.assertTrue(track.vip)
        self.assertEqual(track.platform_name, "网易云音乐")
        self.assertEqual(m.song_note(m.Track("netease", ne_song("下架", unavailable=True))), "无版权")
        self.assertEqual(m.song_note(m.Track("qq", qq_song("晴天"))), "")


class RealPagerIntegrationTests(ChineseTestCase):
    def test_real_qq_and_netease_pagers_filter_skip_vip_and_merge(self):
        class FakeQQApi:
            def search(self, keyword, page):
                if page == 1:
                    return [qq_song(f"VIP{i}", vip=True) for i in range(5)] + \
                           [qq_song(f"免费{i}") for i in range(20)]
                return []

        class FakeNEApi:
            def search(self, keyword, page):
                if page == 1:
                    return [ne_song(f"NE下不了{i}", vip=True) for i in range(3)] + \
                           [ne_song(f"NE免费{i}") for i in range(20)]
                return []

            def finished(self, kind, keyword):
                return False

        pager = m.CombinedPager({"qq": FakeQQApi(), "netease": FakeNEApi()}, args(skip_vip=True),
                                "song", "测试")
        items, note = pager.page(1)
        self.assertEqual(Counter(item.platform for item in items), {"qq": 20, "netease": 20})
        self.assertFalse(any(item.vip for item in items))
        self.assertEqual(pager.hidden, 8)
        self.assertIn("QQ音乐：", note)
        self.assertIn("跳过 5 首 VIP", note)
        self.assertIn("网易云音乐：", note)
        self.assertIn("跳过 3 首下不了的歌", note)
        page2, note2 = pager.page(2)
        self.assertEqual(page2, [])
        self.assertTrue(pager.finished)
        self.assertTrue(note2)


class DisplayTests(ChineseTestCase):
    def test_table_shows_platform_column_for_both_platforms(self):
        tracks = [m.Track("qq", qq_song("晴天", album="叶惠美", vip=True)),
                  m.Track("netease", ne_song("晴天", album="叶惠美", vip=True)),
                  m.Track("netease", ne_song("稻香", album="魔杰座"))]
        with patch.dict(os.environ, {"COLUMNS": "160"}):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                m.print_table(tracks, "auto")
        output = buffer.getvalue()
        self.assertIn("平台", output)
        self.assertIn("QQ音乐", output)
        self.assertIn("网易云音乐", output)
        self.assertIn("晴天", output)
        self.assertIn("稻香", output)
        self.assertIn("VIP", output)

    def test_album_table_has_platform_column(self):
        tracks = [m.Track("qq", m.qq.Album(mid="a1", name="叶惠美", singer="周杰伦", date="2003-07-31")),
                  m.Track("netease", m.ne.Album(id=1, name="叶惠美", singer="周杰伦", date="2003-07-31"))]
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            m.print_album_table(tracks)
        self.assertIn("QQ音乐", buffer.getvalue())
        self.assertIn("网易云音乐", buffer.getvalue())


class DownloadDispatchTests(ChineseTestCase):
    def test_song_and_album_are_dispatched_to_the_right_platform(self):
        clients = {"qq": object(), "netease": object()}
        qq_track = m.Track("qq", qq_song("晴天"))
        ne_track = m.Track("netease", ne_song("晴天"))
        qq_album = m.Track("qq", m.qq.Album(mid="a", name="叶惠美", singer="周杰伦"))
        ne_album = m.Track("netease", m.ne.Album(id=1, name="叶惠美", singer="周杰伦"))
        with patch.object(m.qq, "download_song", return_value="qq-song") as d:
            self.assertEqual(m.download_item(clients, "song", qq_track, args()), "qq-song")
            d.assert_called_once_with(clients["qq"], qq_track.item, args())
        with patch.object(m.ne, "download_song", return_value="ne-song") as d:
            self.assertEqual(m.download_item(clients, "song", ne_track, args()), "ne-song")
            d.assert_called_once_with(clients["netease"], ne_track.item, args())
        with patch.object(m.qq, "download_album", return_value="qq-album") as d:
            self.assertEqual(m.download_item(clients, "album", qq_album, args()), "qq-album")
            d.assert_called_once_with(clients["qq"], qq_album.item, args())
        with patch.object(m.ne, "download_album", return_value="ne-album") as d:
            self.assertEqual(m.download_item(clients, "album", ne_album, args()), "ne-album")
            d.assert_called_once_with(clients["netease"], ne_album.item, args())


class CredentialTests(ChineseTestCase):
    def test_qq_cookie_is_sent_to_api_requests(self):
        client = m.build_clients({"qq": "uin=o001234; qqmusic_key=QQKEY", "netease": ""})["qq"]
        captured = {}

        def fake_json(url, data=None, headers=None):
            captured.update(url=url, data=data, headers=headers)
            return {"req_0": {"data": {}}}

        with patch.object(m.qq, "_json", fake_json):
            client._api("music.test", "Do", {"x": 1})
        body = json.loads(captured["data"].decode("utf-8"))
        self.assertEqual(body["comm"]["authst"], "QQKEY")
        self.assertEqual(body["comm"]["uin"], "1234")
        self.assertIn("qqmusic_key=QQKEY", captured["headers"]["Cookie"])

    def test_netease_cookie_is_sent_and_account_nickname_is_read(self):
        client = m.build_clients({"qq": "", "netease": "MUSIC_U=NEKEY; os=pc"})["netease"]
        captured = {}

        def fake_post(url, headers, form):
            captured.update(url=url, headers=headers, form=form)
            return {"code": 200, "profile": {"nickname": "测试账号"}}

        with patch.object(m.ne, "_post", fake_post):
            self.assertEqual(client.account(), "测试账号")
        self.assertIn("MUSIC_U=NEKEY", captured["headers"]["Cookie"])

    def test_saved_cookies_are_loaded_then_used_by_clients(self):
        with tempfile.TemporaryDirectory() as folder:
            m.save_cookies({"qq": "uin=o007; qqmusic_key=QK", "netease": "MUSIC_U=NK"}, folder)
            clients = m.build_clients(m.load_cookies(args(), folder))
            self.assertEqual((clients["qq"].uin, clients["qq"].key), ("7", "QK"))
            self.assertEqual(clients["netease"].key, "NK")


AUDIO_BYTES = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" + bytes(range(64)) * 4
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/cover"):
            body, ctype = JPEG_BYTES, "image/jpeg"
        else:
            body, ctype = AUDIO_BYTES, "audio/mpeg"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *unused):
        pass


class LocalDownloadTests(ChineseTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_qq_download_saves_audio_lyrics_and_embedded_cover(self):
        class FakeQQApi:
            def play_urls(self, song, quality):
                return [("128", self.base + "/audio.mp3")], []

            def lyrics(self, song):
                return "[00:00.00]测试歌词"

        api = FakeQQApi()
        api.base = self.base
        with tempfile.TemporaryDirectory() as folder:
            song = qq_song("晴天", album="叶惠美")
            track = m.Track("qq", song)
            with patch.object(m.qq, "load_cover", return_value=JPEG_BYTES):
                with contextlib.redirect_stdout(io.StringIO()):
                    result = m.download_song({"qq": api}, track, args(output=folder, cover=True, lyrics=True))
            self.assertTrue(result)
            audio = Path(folder) / "周杰伦 - 晴天.mp3"
            lyrics = Path(folder) / "周杰伦 - 晴天.lrc"
            self.assertTrue(audio.is_file())
            self.assertTrue(lyrics.is_file())
            data = audio.read_bytes()
            self.assertTrue(data.startswith(b"ID3"))
            self.assertIn(b"APIC", data)
            self.assertIn(b"TIT2", data)
            self.assertIn("测试歌词", lyrics.read_text(encoding="utf-8-sig"))

    def test_netease_download_writes_tags_automatically(self):
        class FakeNEApi:
            def play_url(self, song, quality):
                return m.ne.Stream(self.base + "/audio.mp3", len(AUDIO_BYTES), 128000, "mp3", False)

            def lyrics(self, song):
                return ""

        api = FakeNEApi()
        api.base = self.base
        with tempfile.TemporaryDirectory() as folder:
            track = m.Track("netease", ne_song("晴天", album="叶惠美"))
            with contextlib.redirect_stdout(io.StringIO()):
                result = m.download_song({"netease": api}, track, args(output=folder))
            self.assertTrue(result)
            audio = Path(folder) / "周杰伦 - 晴天.mp3"
            self.assertTrue(audio.is_file())
            data = audio.read_bytes()
            self.assertTrue(data.startswith(b"ID3"))
            self.assertIn(b"TIT2", data)
            self.assertIn(b"TPE1", data)

    def test_netease_trial_clip_is_rejected_and_not_saved(self):
        class FakeNEApi:
            def play_url(self, song, quality):
                return m.ne.Stream(self.base + "/audio.mp3", len(AUDIO_BYTES), 128000, "mp3", True)

        api = FakeNEApi()
        api.base = self.base
        with tempfile.TemporaryDirectory() as folder:
            track = m.Track("netease", ne_song("晴天", vip=True))
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                result = m.download_song({"netease": api}, track, args(output=folder))
            self.assertFalse(result)
            self.assertEqual(result.reason, "vip")
            self.assertIn("VIP", buffer.getvalue())
            self.assertFalse(any(Path(folder).iterdir()))

    def test_existing_file_is_skipped_without_redownload(self):
        class FakeQQApi:
            def play_urls(self, song, quality):
                return [("128", "http://127.0.0.1:9/should-not-be-requested")], []

        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder) / "周杰伦 - 晴天.mp3"
            existing.write_bytes(b"already here")
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                result = m.download_song({"qq": FakeQQApi()}, m.Track("qq", qq_song("晴天")),
                                         args(output=folder))
            self.assertTrue(result)
            self.assertIn("文件已存在", buffer.getvalue())
            self.assertEqual(existing.read_bytes(), b"already here")


if __name__ == "__main__":
    unittest.main(verbosity=2)
