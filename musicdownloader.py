#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""音乐搜索下载器：QQ音乐 + 网易云音乐 二合一（只用 Python 标准库，需要 Python 3.8+）

用法示例:
    python musicdownloader.py                         交互模式：输入关键词 -> 同时搜索两个平台 -> 选序号下载
    python musicdownloader.py 晴天 -n 1,3-5            直接下载合并列表里的第 1、3、4、5 首
    python musicdownloader.py 晴天 -f                  直接下载合并列表里的第一首
    python musicdownloader.py 晴天 -f -s               跳过下不了的歌（VIP / 无版权）
    python musicdownloader.py 晴天 -l -c               保存歌词，并把封面写进音频文件
    python musicdownloader.py -a 叶惠美 -f             搜索专辑（两个平台都会搜）并下载第一张
    python musicdownloader.py 晴天 -q 320 -o D:\\Music  指定音质与保存目录
    python musicdownloader.py 晴天 --platform qq       只搜 QQ音乐（netease 表示只搜网易云）

搜索结果里每个平台各自按原版规则取 20 条（开了 -s 会自动往后多查几页凑满），
合并到一张表里，用「平台」一列标明来自 QQ音乐 还是 网易云音乐。
两个平台都有的歌都会显示出来（同名同歌手的行会排在一起），由你选序号决定下哪个平台。

Cookie 说明（下载高音质 / VIP 歌曲需要登录对应平台的 VIP 账号）:
    QQ音乐：浏览器登录 y.qq.com -> F12 -> Network -> 任一请求的 Request Headers 里复制整行 Cookie，
            存成脚本同目录下的 qq_cookie.txt；也可以用 --qq-cookie / --qq-cookie-file 指定。
    网易云：浏览器登录 music.163.com -> 同样复制整行 Cookie，
            存成脚本同目录下的 netease_cookie.txt；也可以用 --netease-cookie / --netease-cookie-file 指定。
    两个平台也可以各用各的 Cookie；旧的 cookie.txt 仍会自动读取并按内容分给对应平台。
    图形界面里点「Cookie 设置…」可以分别粘贴、保存、验证两个平台的登录状态。

仅供个人学习试听使用，请支持正版。
"""

import argparse
import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import netease as ne
import qqmusic as qq

# ---------------------------------------------------------------- 常量与平台

PLATFORMS = ("qq", "netease")
PLATFORM_NAMES = {
    "qq": ("QQ音乐", "QQ Music"),
    "netease": ("网易云音乐", "NetEase Cloud Music"),
}
PLATFORM_SHORT = {
    "qq": ("QQ音乐", "QQ Music"),
    "netease": ("网易云音乐", "NetEase"),
}
COOKIE_FILES = {"qq": "qq_cookie.txt", "netease": "netease_cookie.txt"}
LEGACY_COOKIE_FILE = "cookie.txt"
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# 两个后端的 ApiError 是各自独立的类，统一入口里同时捕获
API_ERRORS = (qq.ApiError, ne.ApiError)

# 原版共用的显示 / 解析工具直接复用，避免两份实现慢慢出现差异
disp_width = qq.disp_width
pad = qq.pad
truncate = qq.truncate
human_size = qq.human_size
fmt_time = qq.fmt_time
parse_query = qq.parse_query
parse_selection = qq.parse_selection
safe_filename = qq.safe_filename
argv_language = qq.argv_language


# ---------------------------------------------------------------- 界面语言


def set_language(lang):
    """两个平台后端的语言同时切换，界面、命令行和下载日志才会一致。"""
    qq.set_language(lang)
    ne.set_language(lang)


def language():
    """当前生效的语言："zh" 或 "en"。"""
    return qq.language()


def t(zh, en):
    """界面文案：按当前语言返回中文或英文。"""
    return zh if language() == "zh" else en


def platform_name(code):
    """平台全名：QQ音乐 / 网易云音乐。"""
    return t(*PLATFORM_NAMES[code])


def platform_short(code):
    """列表里的平台短名：QQ音乐 / 网易云音乐（英文 NetEase）。"""
    return t(*PLATFORM_SHORT[code])


def backend(code):
    """平台代码对应的后端模块。"""
    return qq if code == "qq" else ne


def selected_platforms(args):
    """--platform all|qq|netease 解析成平台代码列表。"""
    value = getattr(args, "platform", "all")
    return list(PLATFORMS) if value not in PLATFORMS else [value]


def size_key(quality):
    """列表里「大小」一列按哪一档算：auto 没有固定的档，按 128k 算。"""
    return quality if quality in qq.QUALITIES else "128"


# ---------------------------------------------------------------- Cookie


def cookie_path(code, base_dir=None):
    """平台自己的 Cookie 文件路径。"""
    return os.path.join(base_dir or APP_DIR, COOKIE_FILES[code])


def read_cookie_file(path):
    """读入整行 Cookie 文本。"""
    with open(path, encoding="utf-8-sig") as fh:
        return fh.read().strip()


def cookie_platforms(cookie):
    """看 Cookie 里有哪些特征字段，判断它属于哪个平台（用于兼容旧版共用的 cookie.txt）。"""
    names = set()
    for part in re.split(r"[;\s]+", cookie or ""):
        name, sep, _ = part.partition("=")
        if sep and name:
            names.add(name.strip())
    if not names:
        return set()
    qq_keys = names & {"qqmusic_key", "wxrefresh_token", "uin", "wxuin", "qm_keyst", "p_skey", "skey"}
    ne_keys = names & {"MUSIC_U", "MUSIC_A", "__csrf", "_ntes_nuid", "NMTID"}
    if qq_keys and not ne_keys:
        return {"qq"}
    if ne_keys and not qq_keys:
        return {"netease"}
    # 两个平台的字段都有，或者认不出来：两边都试着用，不匹配的平台不会因此变成已登录
    return set(PLATFORMS)


def load_cookies(args, base_dir=None):
    """按优先级取出两个平台各自的 Cookie，返回 {"qq": "...", "netease": "..."}。

    优先级：平台专用参数 > 通用 --cookie / --cookie-file > 平台专用文件
    (qq_cookie.txt / netease_cookie.txt) > 旧版共用的 cookie.txt（按内容分给对应平台）。
    平台专用文件存在但内容为空时，表示明确不登录该平台，不再回退到 cookie.txt。
    """
    base_dir = base_dir or APP_DIR
    generic = (getattr(args, "cookie", None) or "").strip()
    generic_file = getattr(args, "cookie_file", None)
    generic_text = None
    legacy_path = os.path.join(base_dir, LEGACY_COOKIE_FILE)
    legacy_exists = os.path.isfile(legacy_path)
    legacy_text = None
    result = {}
    for code in PLATFORMS:
        value = (getattr(args, code + "_cookie", None) or "").strip()
        path = getattr(args, code + "_cookie_file", None)
        own = os.path.join(base_dir, COOKIE_FILES[code])
        if value:
            result[code] = value
        elif path:
            result[code] = read_cookie_file(path)
        elif generic:
            result[code] = generic
        elif generic_file:
            if generic_text is None:
                generic_text = read_cookie_file(generic_file)
            result[code] = generic_text
        elif os.path.isfile(own):
            result[code] = read_cookie_file(own)
        elif legacy_exists:
            if legacy_text is None:
                legacy_text = read_cookie_file(legacy_path)
            result[code] = legacy_text if code in cookie_platforms(legacy_text) else ""
        else:
            result[code] = ""
    return result


def save_cookies(cookies, base_dir=None):
    """把两个平台的 Cookie 分别存进 qq_cookie.txt / netease_cookie.txt（空串表示清除登录）。"""
    base_dir = base_dir or APP_DIR
    for code in PLATFORMS:
        path = os.path.join(base_dir, COOKIE_FILES[code])
        text = " ".join((cookies.get(code) or "").split())
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise


def build_clients(cookies):
    """按 Cookie 建两个平台的接口对象。"""
    cookies = cookies or {}
    return {
        "qq": qq.QQMusic(cookies.get("qq", "")),
        "netease": ne.NetEase(cookies.get("netease", "")),
    }


# ---------------------------------------------------------------- 合并结果


class Track:
    """搜索结果里的一项：平台代码 + 平台自己的 Song / Album 对象。

    其他字段（name、label、singers、album、sizes、vip……）原样透传给平台对象，
    这样界面和命令行不用关心结果来自哪个平台，下载时再按 platform 交回对应后端。
    """

    __slots__ = ("platform", "item")

    def __init__(self, platform, item):
        self.platform = platform
        self.item = item

    def __getattr__(self, name):
        return getattr(self.item, name)

    @property
    def platform_name(self):
        return platform_name(self.platform)

    def __repr__(self):
        return f"<Track {self.platform} {self.item.title}>"


def display_name(track):
    """歌名（网易云带 Live 之类的补充说明）；列表里用。"""
    item = track.item if isinstance(track, Track) else track
    return getattr(item, "label", item.name)


def song_note(track):
    """「备注」一列：VIP / 无版权。"""
    item = track.item if isinstance(track, Track) else track
    if getattr(item, "unavailable", False):
        return t("无版权", "N/A")
    return "VIP" if getattr(item, "vip", False) else ""


_BRACKETS = re.compile(r"[\(（\[【].*?[\)）\]】]")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


def _norm_name(text):
    """把歌名 / 歌手名压成用于匹配的形状：忽略大小写、标点、空白和括号里的补充说明。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = _BRACKETS.sub("", text)
    return _NON_WORD.sub("", text)


def _artist_keys(item):
    keys = set()
    for singer in getattr(item, "singers", None) or []:
        key = _norm_name(singer)
        if key:
            keys.add(key)
    return keys


def _same_item(a, b, kind):
    """两个平台的条目是不是同一首歌 / 同一张专辑（只用于把重复的行排在一起，不用于删结果）。"""
    if _norm_name(getattr(a, "name", "")) != _norm_name(getattr(b, "name", "")):
        return False
    if kind == "album":
        sa, sb = _norm_name(getattr(a, "singer", "")), _norm_name(getattr(b, "singer", ""))
        return not sa or not sb or sa == sb or sa in sb or sb in sa
    aa, bb = _artist_keys(a), _artist_keys(b)
    if not aa or not bb:
        return True
    return any(x == y or x in y or y in x for x in aa for y in bb)


def merge_results(platforms, per_platform, kind):
    """把各平台同一页的结果合成一张列表；重复的歌两边都保留，命中的另一个平台版本紧跟在后面。"""
    codes = [code for code in platforms if per_platform.get(code)]
    if not codes:
        return []
    primary, others = codes[0], codes[1:]
    remaining = {code: list(per_platform[code]) for code in others}
    merged = []
    for item in per_platform[primary]:
        merged.append(Track(primary, item))
        for code in others:
            for index, other in enumerate(remaining[code]):
                if _same_item(item, other, kind):
                    merged.append(Track(code, remaining[code].pop(index)))
                    break
    for code in others:
        merged.extend(Track(code, item) for item in remaining[code])
    return merged


class CombinedPager:
    """同时从两个平台按页取结果，合成一个列表。

    每个平台仍用自己的 Pager：每页 20 条、-s 过滤、不够时往后多查几页、缓存已查过的页，
    这些原版行为都不变。一个平台搜索失败不影响另一个平台，失败原因会写在列表下方的说明里。
    """

    def __init__(self, clients, args, kind, text, platforms=None):
        self.clients = clients
        self.args = args
        self.kind = kind
        self.text = text
        self.platforms = [code for code in (platforms or PLATFORMS) if code in clients]
        self.skip = kind == "song" and bool(getattr(args, "skip_vip", False))
        self.pagers = {code: backend(code).Pager(clients[code], args, kind, text) for code in self.platforms}
        self.pages = {}        # 显示页码 -> (Track 列表, 占位)
        self.hidden = 0        # 开了 -s 时两个平台一共跳过了多少条
        self.failed = {}       # 平台代码 -> 失败说明（这次搜索里不再重试它）

    @property
    def finished(self):
        """两个平台的结果是否都已经排完（失败的平台按已结束算）。"""
        return all(code in self.failed or pager.finished for code, pager in self.pagers.items())

    def page(self, number):
        """第 number 个显示页，返回 (Track 列表, 说明文字或 None)。"""
        while len(self.pages) < number and not self.finished:
            self._extend(len(self.pages) + 1)
        if number not in self.pages:
            return [], None
        return self.pages[number][0], self.note_text(number)

    def _extend(self, number):
        active = [code for code in self.platforms if code not in self.failed]
        found, errors = {}, {}
        if len(active) == 1:
            code = active[0]
            try:
                found[code] = self.pagers[code].page(number)
            except API_ERRORS as e:
                errors[code] = e
        elif active:
            # 两个平台并发查，谁先回来都行，合并时仍按平台顺序取
            with ThreadPoolExecutor(max_workers=len(active)) as pool:
                futures = {pool.submit(self.pagers[code].page, number): code for code in active}
                for future, code in futures.items():
                    try:
                        found[code] = future.result()
                    except API_ERRORS as e:
                        errors[code] = e
        for code, error in errors.items():
            self.failed[code] = str(error)
        if active and not found and errors:      # 所有平台都失败了才向上报错
            raise next(iter(errors.values()))
        per_platform = {code: found[code][0] for code in self.platforms if code in found}
        tracks = merge_results(self.platforms, per_platform, self.kind)
        self.hidden = sum(getattr(pager, "hidden", 0) for pager in self.pagers.values())
        self.pages[number] = (tracks, None)

    def note_text(self, number):
        """列表下方那行说明：各平台的跳过 / 翻页说明，加上失败提示。每次按当前语言重新生成。"""
        parts = []
        for code in self.platforms:
            name = platform_name(code)
            if code in self.failed:
                parts.append(t(f"{name} 搜索失败：{self.failed[code]}",
                               f"{name} search failed: {self.failed[code]}"))
                continue
            try:
                note = self.pagers[code].note_text(number)
            except (AttributeError, KeyError):
                note = None
            if note:
                parts.append(t(f"{name}：{note}", f"{name}: {note}"))
        return t("；", "; ").join(parts) or None


def download_song(clients, track, args):
    """下载一首歌（含 -l / -c 要的歌词、封面），交回该平台的原版实现。"""
    return backend(track.platform).download_song(clients[track.platform], track.item, args)


def download_album(clients, track, args):
    """下载整张专辑，交回该平台的原版实现。"""
    return backend(track.platform).download_album(clients[track.platform], track.item, args)


def download_item(clients, kind, track, args):
    """按结果类型（song / album）和条目的平台分派下载。"""
    return download_album(clients, track, args) if kind == "album" else download_song(clients, track, args)


# ---------------------------------------------------------------- 显示


def print_table(tracks, quality):
    flex = qq.table_width(fixed=41, min_flex=54, max_flex=86)
    w_name, w_singer, w_album = flex * 40 // 100, flex * 24 // 100, flex * 36 // 100
    print()
    print(pad("#", 4) + "  " + pad(t("平台", "Platform"), 12) + pad(t("歌名", "Song"), w_name)
          + pad(t("歌手", "Artist"), w_singer) + pad(t("专辑", "Album"), w_album)
          + pad(t("时长", "Time"), 6) + pad(t("大小", "Size"), 8) + t("备注", "Notes"))
    print("-" * (flex + 41))
    key = size_key(quality)
    for i, track in enumerate(tracks, 1):
        size = human_size(track.sizes.get(key)) if track.sizes.get(key) else "-"
        print(pad(str(i), 4) + "  " + pad(platform_short(track.platform), 12)
              + pad(truncate(display_name(track), w_name - 1), w_name)
              + pad(truncate(t("、", ", ").join(track.singers), w_singer - 1), w_singer)
              + pad(truncate(track.album, w_album - 1), w_album)
              + pad(fmt_time(track.interval), 6) + pad(size, 8) + song_note(track))


def print_album_table(tracks):
    flex = qq.table_width(fixed=32, min_flex=40, max_flex=100)
    w_name, w_singer = flex * 55 // 100, flex * 45 // 100
    print()
    print(pad("#", 4) + "  " + pad(t("平台", "Platform"), 12) + pad(t("专辑", "Album"), w_name)
          + pad(t("歌手", "Artist"), w_singer) + t("发行", "Released"))
    print("-" * (flex + 32))
    for i, track in enumerate(tracks, 1):
        print(pad(str(i), 4) + "  " + pad(platform_short(track.platform), 12)
              + pad(truncate(track.name, w_name - 1), w_name)
              + pad(truncate(track.singer, w_singer - 1), w_singer) + track.date)


def list_platforms_title(names):
    return t(" + ", " + ").join(names)


def banner(output, platforms):
    """交互模式开头的那几行说明。"""
    bar = "=" * 60
    names = list_platforms_title(platform_name(code) for code in platforms)
    if language() == "zh":
        return f"""
{bar}
   音乐搜索下载器（{names}）
   输入关键词 -> 同时搜索两个平台 -> 按序号下载到 {output}
   结果里的「平台」一列标明歌曲来自哪里；两个平台都有的歌都会显示，由你选择
   搜整张专辑：关键词前加「专辑 」，如：专辑 叶惠美
   仅供个人学习试听使用，请支持正版
{bar}"""
    return f"""
{bar}
   Music Downloader ({names})
   Type a keyword -> search both platforms -> pick numbers -> download to {output}
   The Platform column shows where each result comes from; songs on both platforms are both listed
   Whole albums: prefix the keyword with "album ", e.g. album 叶惠美
   For personal study and sampling only - please support the artists
{bar}"""


# ---------------------------------------------------------------- 流程


def show_results(items, kind, text, page, quality, note=None):
    """打印「关键词 第 N 页」和合并后的列表（歌曲或专辑）；note 是列表下面的一行说明。"""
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
        return t(f"没有搜到「{text}」里能下载的歌曲（已跳过 {pager.hidden} 首下不了的歌）",
                 f'No downloadable songs found for "{text}" ({pager.hidden} songs you can\'t download skipped)')
    return t(f"没有搜到「{text}」", f'Nothing found for "{text}"')


def run_direct(clients, args, keyword, platforms):
    """命令行给了 -n / -f：搜第 -p 页，直接下载合并列表里指定序号的结果。"""
    selection = "1" if args.first else args.numbers
    kind, text = parse_query(keyword, args.album)
    pager, page = CombinedPager(clients, args, kind, text, platforms), max(args.page, 1)
    try:
        items, note = pager.page(page)
    except API_ERRORS as e:
        print(t(f"搜索失败: {e}", f"Search failed: {e}"))
        return 1
    if not items:
        if page == 1:
            print(nothing_found(pager, text))
        else:
            print(t(f"「{text}」没有第 {page} 页", f'"{text}" has no page {page}'))
        return 1
    show_results(items, kind, text, page, args.quality, note)
    nums = parse_selection(selection, len(items))
    if not nums:
        print(t(f"\n序号无效: {selection}（可写 1、1,3、3-6 或 all）",
                f'\nInvalid selection: {selection} (use 1, 1,3, 3-6 or all)'))
        return 2
    results = []
    for i in nums:
        results.append(download_item(clients, kind, items[i - 1], args))
        time.sleep(0.3)
    ok = sum(map(bool, results))
    if kind == "album":
        print(t(f"\n完成：共 {len(results)} 张专辑，其中 {len(results) - ok} 张有曲目未能下载",
                f"\nDone: {len(results)} album(s), {len(results) - ok} with tracks that failed to download"))
    else:
        print(t(f"\n完成：成功 {ok} 首，失败 {len(results) - ok} 首", f"\nDone: {ok} succeeded, {len(results) - ok} failed"))
    return 0 if ok == len(results) else 1


def run_interactive(clients, args, keyword=None, platforms=None):
    """交互模式：关键词 -> 翻页 / 选序号 -> 下载，循环直到退出。"""
    platforms = platforms or list(PLATFORMS)
    print(banner(os.path.abspath(args.output), platforms))
    while True:
        if keyword is None:
            keyword = ask(t("\n请输入歌名 / 歌手 / 专辑关键词（回车或 q 退出）: ",
                            "\nEnter a song / artist / album keyword (Enter or q to quit): "))
            if not keyword or keyword.lower() in ("q", "quit", "exit"):
                return 0
        kind, text = parse_query(keyword, args.album)
        pager, page = CombinedPager(clients, args, kind, text, platforms), max(args.page, 1)
        while True:
            try:
                items, note = pager.page(page)
            except API_ERRORS as e:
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
                download_item(clients, kind, items[i - 1], args)
                time.sleep(0.3)
        keyword = None


def ask(prompt):
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None


# ---------------------------------------------------------------- 命令行


def build_parser(argv=None):
    chosen = argv_language(sys.argv[1:] if argv is None else argv)
    if chosen is not None:
        set_language(chosen)
    parser = argparse.ArgumentParser(
        description=t("音乐搜索下载器：同时搜索 QQ音乐 和 网易云音乐", "Music Downloader: search QQ Music and NetEase Cloud Music together"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=t("Cookie 说明（下载高音质 / VIP 歌曲需要对应平台的 VIP 账号）:\n"
                 "  QQ音乐：浏览器登录 y.qq.com -> F12 -> Network -> 任一请求的 Request Headers 里\n"
                 "          复制整行 Cookie，存成脚本同目录下的 qq_cookie.txt（或 --qq-cookie-file / --qq-cookie）；\n"
                 "  网易云：浏览器登录 music.163.com -> 同样复制整行 Cookie，\n"
                 "          存成脚本同目录下的 netease_cookie.txt（或 --netease-cookie-file / --netease-cookie）。\n"
                 "  图形界面里点「Cookie 设置…」可以分别粘贴、保存并查看两个平台的登录状态。",
                 "Cookie (needed for high-quality / VIP songs, with a VIP account on each platform):\n"
                 "  QQ Music: log in to y.qq.com -> F12 -> Network -> open any request and find Cookie under\n"
                 "            Request Headers. Save the whole line as qq_cookie.txt next to this script\n"
                 "            (or pass --qq-cookie-file / --qq-cookie).\n"
                 "  NetEase:  log in to music.163.com -> copy the whole Cookie the same way and save it as\n"
                 "            netease_cookie.txt (or pass --netease-cookie-file / --netease-cookie).\n"
                 "  In the GUI, click \"Cookie settings...\" to paste, save and check both cookies separately."),
    )
    parser.add_argument("keyword", nargs="*", help=t("搜索关键词；不填则进入交互模式", "Search keyword; leave it out for interactive mode"))
    parser.add_argument("-n", "--numbers", help=t("直接下载合并列表里的序号，如 1,3-5 或 all；不填则搜索后手动选择",
                                                  "Numbers in the merged list to download right away, e.g. 1,3-5 or all; leave it out to pick after searching"))
    parser.add_argument("-f", "--first", action="store_true", help=t("等价于 -n 1", "Same as -n 1"))
    parser.add_argument("-p", "--page", type=int, default=1,
                        help=t("搜索结果的页码，默认 1（开了 -s 时指过滤掉下不了的歌之后的页码）",
                               "Page of search results, default 1 (with -s: the page number after songs you can't download are filtered out)"))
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
                        help=t("跳过下不了的歌：QQ音乐 跳过 VIP，网易云音乐 跳过 VIP 和无版权；列表里不显示（会自动往后多查几页，凑满每页 20 首），下载专辑时直接跳过",
                               "Skip songs you can't download: VIP songs on QQ Music; VIP and unavailable songs on NetEase. "
                               "They are hidden from the results (extra pages are fetched to fill each page back up to 20) "
                               "and skipped when downloading albums"))
    parser.add_argument("--platform", choices=("all", "qq", "netease"), default="all",
                        help=t("搜索哪个平台：all（默认，两个都搜）/ qq（只搜 QQ音乐）/ netease（只搜网易云音乐）",
                               "Platform to search: all (default, both) / qq (QQ Music only) / netease (NetEase only)"))
    parser.add_argument("--cookie", help=t("通用登录 Cookie 字符串（两个平台都会尝试使用；建议按平台分别设置）",
                                           "Generic login Cookie string (tried on both platforms; prefer the per-platform options)"))
    parser.add_argument("--cookie-file", help=t("通用 Cookie 文件（两个平台都会尝试使用；建议按平台分别设置）",
                                                "Generic Cookie file (tried on both platforms; prefer the per-platform options)"))
    parser.add_argument("--qq-cookie", help=t("QQ音乐 登录 Cookie 字符串", "QQ Music login Cookie string"))
    parser.add_argument("--qq-cookie-file", help=t("QQ音乐 Cookie 文件，默认读取脚本目录下的 qq_cookie.txt",
                                                   "QQ Music Cookie file; defaults to qq_cookie.txt next to this script"))
    parser.add_argument("--netease-cookie", help=t("网易云音乐 登录 Cookie 字符串", "NetEase login Cookie string"))
    parser.add_argument("--netease-cookie-file", help=t("网易云音乐 Cookie 文件，默认读取脚本目录下的 netease_cookie.txt",
                                                        "NetEase Cookie file; defaults to netease_cookie.txt next to this script"))
    parser.add_argument("--lang", choices=("auto", "zh", "en"), default="auto",
                        help=t("界面语言：auto 跟随系统（默认）/ zh 中文 / en 英文",
                               "Interface language: auto follows the system (default) / zh Chinese / en English"))
    return parser


def print_login_status(clients, platforms):
    """启动时说明两个平台的 Cookie 是否加载成功（网易云会顺便查账号昵称 / 是否失效）。"""
    qq_client, ne_client = clients["qq"], clients["netease"]
    if "qq" in platforms and qq_client.key:
        print(t(f"已加载 QQ音乐 登录 Cookie（uin={qq_client.uin}），可下载该账号有权限的歌曲",
                f"QQ Music login Cookie loaded (uin={qq_client.uin}): songs this account can play can be downloaded"))
    if "netease" in platforms and ne_client.key:
        try:
            name = ne_client.account()
        except API_ERRORS as e:
            print(t(f"已加载 网易云音乐 登录 Cookie，但查不到账号信息（{e}）",
                    f"NetEase login Cookie loaded, but the account can't be checked ({e})"))
        else:
            print(t(f"已加载 网易云音乐 登录 Cookie（账号：{name}），可下载该账号有权限的歌曲",
                    f"NetEase login Cookie loaded (account: {name}): songs this account can play can be downloaded") if name
                  else t("网易云音乐 登录 Cookie 已失效，按未登录处理：重新复制一份即可（见 --help）",
                         "The NetEase login Cookie has expired, so you're treated as logged out - copy a fresh one (see --help)"))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser(argv).parse_args(argv)
    set_language(args.lang)
    platforms = selected_platforms(args)
    try:
        clients = build_clients(load_cookies(args))
    except OSError as e:
        print(t(f"读取 Cookie 文件失败: {e}", f"Failed to read the Cookie file: {e}"))
        return 2
    print_login_status(clients, platforms)
    if args.skip_vip:
        print(t("已开启 -s：搜索结果不显示下不了的歌曲（自动往后多查几页，凑满每页 20 首），下载专辑时跳过这些曲目",
                "-s is on: songs you can't download are hidden from the results (extra pages are fetched to fill each page to 20) "
                "and skipped when downloading albums"))
    try:
        if args.keyword:
            keyword = " ".join(args.keyword)
            if args.numbers is None and not args.first:
                return run_interactive(clients, args, keyword, platforms)
            return run_direct(clients, args, keyword, platforms)
        return run_interactive(clients, args, None, platforms)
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
