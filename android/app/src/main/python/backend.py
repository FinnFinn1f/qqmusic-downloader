"""手机界面用的接口层，安卓和 iOS 共用。

网页（安卓的 assets/ui/index.html，iOS 用的是同一个文件）只通过应用壳子的桥接调用 handle(方法名, 参数 JSON 字符串)，拿回结果 JSON 字符串。
搜索、下载这类耗时操作都交给后台线程，handle 立即返回；网页再用 poll 轮询结果，所以桥接线程从不会被网络请求占住。
搜索、下载、写标签的真正逻辑都在 qqmusic.py 里（构建时从仓库根目录拷进来），这里只做转接。

和系统打交道的只有两处，各平台各自实现：问系统语言、把下好的文件搬进用户能看到的目录。
安卓走 Chaquopy 的 Java 互操作（java.jclass，Saver.java 负责存文件），iOS 走壳子建好的 ios_host 模块（见 ios/ 目录）。

界面语言由设置里的 lang 决定（auto 跟随手机系统语言），交给 qqmusic.py 的 set_language()。
任务的状态和结果都存成语言无关的代号和数字，说明文字每次按当前语言生成，所以切换语言后「下载」页的旧任务也跟着变。
"""

import argparse
import json
import os
import queue
import shutil
import sys
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

import qqmusic as q

# 自动化测试用：应用带着环境变量 QQMUSIC_API_BASE 启动时（手机上的应用环境变量只有测试工具能设），把 QQ 音乐的各个接口地址
# 换成这个地址 + 原来的主机名和路径（通常是一个本地写的替身服务，见 ios/Scripts/mock_api.py）。平时没有这个变量，照常连 QQ 音乐
_MOCK = os.environ.get("QQMUSIC_API_BASE", "").rstrip("/")
if _MOCK:
    for _name in ("SEARCH_URL", "SUGGEST_URL", "API_URL", "ALBUM_INFO_URL", "CDN_FALLBACK", "COVER_URL", "COVER_URL_SMALL"):
        setattr(q, _name, _MOCK + "/" + getattr(q, _name).split("://", 1)[1])

try:
    from java import jclass          # Chaquopy 的 Java 互操作；在电脑上测试时用假的 java 模块顶替
except ImportError:
    jclass = None
try:
    import ios_host                  # iOS 的壳子启动 Python 时建好的模块：documents_dir、system_language()；别的环境里没有它
except ImportError:
    ios_host = None

VERSION = "1.1.0"
HOME = os.environ["HOME"]             # 应用私有目录（安卓上是 Chaquopy 设的环境变量，iOS 上由壳子设好），卸载应用时一并清掉
SETTINGS = os.path.join(HOME, "settings.json")
COOKIE = os.path.join(HOME, "cookie.txt")
STAGING = os.path.join(HOME, "staging")     # 先下到这里，写完标签再搬进「下载」目录
DEFAULTS = {"skip_vip": False, "lyrics": False, "cover": False, "quality": "auto", "lang": "auto"}
LANGS = ("auto", "zh", "en")
SONG_FIELDS = tuple(q.Song.__dataclass_fields__)
ALBUM_FIELDS = tuple(q.Album.__dataclass_fields__)
BUSY = ("queued", "running")          # 还没结束的任务状态
DONE = ("done", "partial", "failed", "stopped")
OFFLINE = ("network", "http", "cdn")  # ApiError 的类别里属于网络不通、链接失效的

_lock = threading.RLock()
_current = threading.local()          # 下载线程里标记「当前任务」：这个线程 print() 出来的内容不再转发
_jobs = {}                            # 搜索任务的号 -> 结果；被 poll 取走后就删掉
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
_search = {}                         # search_id -> q.Pager；只留最近一次搜索，换关键词后旧的翻页缓存就丢掉
_tasks = []                          # 下载队列，「下载」页显示的就是它
_queue = queue.Queue()
_worker = None
_stop = threading.Event()


# ---------------------------------------------------------------- 输出与进度

class _Tap:
    """顶替 sys.stdout / sys.stderr：下载线程里 print() 出来的内容丢掉（结果已经结构化了），别的线程的原样转发。"""

    def __init__(self, real):
        self.real = real

    def write(self, text):
        if getattr(_current, "task", None) is None:
            self.real.write(text)

    def flush(self):
        self.real.flush()

    def isatty(self):
        return False


def _on_progress(done, total):
    task = getattr(_current, "task", None)
    if task is not None:
        with _lock:
            task["done"], task["total"] = done, total


# ---------------------------------------------------------------- 设置与接口对象



def _fixed(key, value):
    """把设置值修成合法的：开关转成布尔，音质和语言不认识就回到 auto（旧版本的设置文件、手改坏的值都走得通）。"""
    if key == "quality":
        return value if value in ("auto",) + tuple(q.QUALITIES) else "auto"
    if key == "lang":
        return value if value in LANGS else "auto"
    return bool(value)


_settings = dict(DEFAULTS)
try:
    with open(SETTINGS, encoding="utf-8") as _fh:
        _settings.update({k: _fixed(k, v) for k, v in json.load(_fh).items() if k in DEFAULTS})
except (OSError, ValueError, AttributeError):
    pass
_api = None


def api():
    """按当前的 Cookie 文件建接口对象；Cookie 变了之后会重建。"""
    global _api
    with _lock:
        if _api is None:
            # 没有 Cookie 文件就按匿名处理。不传 cookie_file，免得它退回去读脚本目录下的 cookie.txt
            cookie = q.load_cookie(argparse.Namespace(cookie="", cookie_file=COOKIE)) if os.path.exists(COOKIE) else ""
            _api = q.QQMusic(cookie)
    return _api


def _apply_language():
    """让 qqmusic.py 按设置的语言出提示。"auto" 时跟着手机的系统语言：手机上没有 LANG 这类环境变量，安卓问 Java，iOS 问壳子。"""
    lang = _settings.get("lang", "auto")
    if lang == "auto":
        try:
            if jclass is not None:
                lang = str(jclass("java.util.Locale").getDefault().getLanguage()) or "auto"
            elif ios_host is not None:
                lang = str(ios_host.system_language() or "") or "auto"
        except Exception:
            lang = "auto"
    q.set_language(lang)


def _ns(**extra):
    """按设置拼出 qqmusic.py 里各个函数要的 args。"""
    ns = argparse.Namespace(output="", lyrics=_settings["lyrics"], cover=_settings["cover"],
                            skip_vip=_settings["skip_vip"], quality=_settings["quality"])
    for key, value in extra.items():
        setattr(ns, key, value)
    return ns


def _settings_public():
    return {**_settings, "ui": q.language(), "logged_in": bool(api().key), "cookie_saved": os.path.isfile(COOKIE)}


def _set_settings(args):
    global _api
    with _lock:
        for key in DEFAULTS:
            if key in args:
                _settings[key] = _fixed(key, args[key])
        _apply_language()
        with open(SETTINGS, "w", encoding="utf-8") as fh:
            json.dump(_settings, fh, ensure_ascii=False, indent=2)
        if "cookie" in args:
            text = str(args["cookie"]).strip()
            if text:
                with open(COOKIE, "w", encoding="utf-8") as fh:
                    fh.write(text)
            elif os.path.exists(COOKIE):
                os.remove(COOKIE)
            _api = None                  # 让下一个请求按新的 Cookie 重新建接口对象
    return _settings_public()


# ---------------------------------------------------------------- 后台任务

def _friendly(text):
    """把 Python 的网络报错换成普通人看得懂的话，原文留在括号里方便排查。"""
    text = str(text).replace("<urlopen error ", "").rstrip(">")
    low = text.lower()
    for words, zh, en in (
            (("no address associated with hostname", "name or service not known", "getaddrinfo failed",
              "name resolution", "nodename nor servname"), "域名解析失败", "Domain name lookup failed"),
            (("timed out", "timeout"), "连接超时", "Connection timed out"),
            (("network is unreachable", "no route to host", "network unreachable"), "网络不可用", "No network"),
            (("connection refused", "connection reset", "connection aborted", "remote end closed", "record layer failure",
              "unexpected eof", "ssleoferror"), "连接被中断", "Connection interrupted"),
            (("certificate", "ssl"), "安全连接失败", "Secure connection failed")):
        if any(w in low for w in words):
            return q.t(f"{zh}，请检查网络后重试（{text}）", f"{en} - check the connection and try again ({text})")
    return text


def _job(fn):
    """把 fn 交给后台线程，立即返回任务号。"""
    job = uuid.uuid4().hex[:12]
    _jobs[job] = None

    def work():
        try:
            _jobs[job] = {"ok": True, "data": fn()}
        except Exception as e:
            traceback.print_exc(file=_REAL_ERR)
            _jobs[job] = {"ok": False, "error": _friendly(e) or type(e).__name__}

    _pool.submit(work)
    return job


def _start_search(args):
    text = str(args.get("text") or "").strip()
    if not text:
        return {"error": q.t("请输入关键词", "Type a keyword first")}
    kind = "album" if args.get("kind") == "album" else "song"
    search_id = uuid.uuid4().hex[:12]
    _search.clear()
    _search[search_id] = q.Pager(api(), _ns(), kind, text)
    return _get_page({"search_id": search_id, "page": 1})


def _page_note(pager, page):
    """列表下面那行说明。qqmusic.py 的说法是写给命令行的（-s、按 n），这里按手机上的说法重新组织。"""
    hidden, fetched, done, shown = pager.facts.get(page, (0, 0, True, q.PAGE_SIZE))
    parts = []
    if hidden:
        parts.append(q.t(f"已按设置跳过 {hidden} 首 VIP", f"{hidden} VIP songs skipped per the settings"))
        if fetched > 1:
            parts.append(q.t(f"往后多查了 {fetched - 1} 页", f"{fetched - 1} extra pages fetched"))
    if shown < q.PAGE_SIZE:
        parts.append(q.t("后面没有更多结果了", "No more results") if done
                     else q.t(f"已经查了 {fetched} 页，点「加载更多」继续",
                              f"{fetched} pages checked so far - tap \"Load more\" to continue"))
    return q.t("，", ", ").join(parts)


def _get_page(args):
    search_id = args.get("search_id")
    pager = _search.get(search_id)
    if pager is None:
        return {"error": q.t("这次的搜索结果已经不在了，请重新搜索", "These results are gone - please search again")}
    page = max(int(args.get("page") or 1), 1)

    def work():
        items, note = pager.page(page)
        empty = ""
        if not items:
            if page > 1:
                empty = q.t("没有更多结果了", "No more results")
            elif pager.skip and pager.hidden:
                empty = q.t(f"没有搜到「{pager.text}」里非 VIP 的歌曲（已按设置跳过 {pager.hidden} 首 VIP）",
                            f'No non-VIP songs found for "{pager.text}" ({pager.hidden} VIP songs skipped per the settings)')
            else:
                empty = q.t(f"没有搜到「{pager.text}」", f'Nothing found for "{pager.text}"')
        return {"page": page, "finished": pager.finished, "note": _page_note(pager, page), "empty": empty,
                "items": [{**asdict(item), "index": i} for i, item in enumerate(items, 1)]}

    return {"job": _job(work), "search_id": search_id, "page": page, "kind": pager.kind}


def _get_tracks(args):
    try:
        album = q.Album(**{k: v for k, v in (args.get("album") or {}).items() if k in ALBUM_FIELDS})
    except TypeError:                           # 必填的字段没给全
        album = None
    if album is None or not album.mid:
        return {"error": q.t("专辑信息不完整，请重新搜索", "Incomplete album info - please search again")}

    def work():
        tracks = api().album_tracks(album)
        return {"album": asdict(album), "items": [{**asdict(s), "index": i} for i, s in enumerate(tracks, 1)]}

    return {"job": _job(work)}


# ---------------------------------------------------------------- 下载队列

class _NoJava:
    """电脑上测试时顶替 Java 那边的 Saver。"""

    @staticmethod
    def saveToDownloads(*unused):
        return q.t("这个环境里没有安卓接口", "No Android API in this environment")


def _ios_save(src, name, subdir):
    """iOS：把下好的文件搬进「文件」App 里应用的 qqmusic 文件夹（应用的 Documents/qqmusic，专辑各建子文件夹）。
    同名的文件不覆盖，照安卓媒体库的样子加 (1)、(2)。返回值和 Saver.java 一样：成功是空串，失败是代号，冒号后面跟补充信息。"""
    root = str(getattr(ios_host, "documents_dir", "") or "")
    if not root:
        return "not_ready"
    if not os.path.isfile(src):
        return "missing:" + name
    folder = os.path.join(root, "qqmusic")
    if subdir:
        folder = os.path.join(folder, subdir)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return "create_failed:" + name
    stem, ext = os.path.splitext(name)
    target, n = os.path.join(folder, name), 1
    while os.path.lexists(target):
        n += 1
        target = os.path.join(folder, f"{stem} ({n}){ext}")
    try:
        shutil.move(src, target)
    except OSError as e:
        return f"io:{e}"
    return ""


def _publish(path, subdir):
    """把下载好的一个文件搬进用户能看到的目录（安卓的「下载/qqmusic」，iOS 是「文件」App 里的 qqmusic 文件夹）；
    返回 (文件名, 出错原因)，成功时原因为空串。"""
    name = os.path.basename(path)
    if ios_host is not None:
        return name, _ios_save(path, name, subdir)
    # .lrc 不能报成 text/plain：媒体库会认为类型和后缀对不上，硬给文件名补上 .txt
    mime = ("audio/mpeg" if name.endswith(".mp3") else "audio/flac" if name.endswith(".flac") else
            "text/plain" if name.endswith(".txt") else "application/octet-stream")
    saver = jclass("com.finnfinn.qqmusic.Saver") if jclass else _NoJava
    return name, saver.saveToDownloads(path, name, mime, subdir)


def _find(task_id):
    with _lock:
        return next((t for t in _tasks if t["id"] == task_id), None)


def _set(task, **fields):
    with _lock:
        task.update(fields)


def _enqueue(args):
    kind = "album" if args.get("kind") == "album" else "song"
    fields = ALBUM_FIELDS if kind == "album" else SONG_FIELDS
    ids = []
    with _lock:
        for raw in args.get("items") or []:
            try:
                item = (q.Album if kind == "album" else q.Song)(**{k: raw[k] for k in fields if k in raw})
            except (TypeError, KeyError):
                continue                  # 字段不全的条目直接忽略
            task = {"id": uuid.uuid4().hex[:12], "kind": kind, "title": item.title, "state": "queued",
                    "done": 0, "total": 0, "result": None, "saved": [],
                    "item": {k: v for k, v in asdict(item).items() if k in fields}}
            _tasks.append(task)
            _queue.put(task["id"])
            ids.append(task["id"])
        _ensure_worker()
    return {"task_ids": ids}


def _ensure_worker():
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_work, name="download", daemon=True)
        _worker.start()


def _work():
    """后台线程：从队列里一项一项取出来下载。"""
    while True:
        task = _find(_queue.get())
        if task is None:
            continue
        if _stop.is_set():
            _set(task, state="stopped", result={"code": "stopped"})
            if _queue.empty():
                _stop.clear()
            continue
        _current.task = task
        _set(task, state="running")
        try:
            state, result, saved = _download(task)
        except Exception as e:
            traceback.print_exc(file=_REAL_ERR)
            state, result, saved = "failed", {"code": "error", "detail": _friendly(e) or type(e).__name__}, []
        finally:
            _current.task = None
        _set(task, state=state, result=result, saved=saved)
        time.sleep(0.3)


def _download(task):
    """下载一项并把文件搬进「下载」目录；返回 (状态, 结果, 保存下来的文件名)。结果里的代号见 _message。"""
    folder = os.path.join(STAGING, task["id"])
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    sub = ""                                  # 专辑在「下载」目录里的子文件夹
    try:
        if task["kind"] == "album":
            album = q.Album(**task["item"])
            result = q.download_album(api(), album, _ns(output=folder))
            sub = q.safe_filename(album.title)
            base = os.path.join(folder, sub)
            published = [_publish(os.path.join(base, name), sub) for name in sorted(os.listdir(base))] \
                if os.path.isdir(base) else []
        else:
            song = q.Song(**task["item"])
            result = q.download_song(api(), song, _ns(), dest_dir=folder)
            published = [_publish(os.path.join(folder, name), "") for name in sorted(os.listdir(folder))]
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    saved = [name for name, err in published if not err]
    errors = [(name, err) for name, err in published if err]
    if errors:
        return "failed", {"code": "save", "name": errors[0][0], "cause": errors[0][1]}, saved
    if task["kind"] == "song":
        return _song_result(result, saved)
    return _album_result(result, sub, saved)


# Saver.java（安卓）和 _ios_save（iOS）返回的是语言无关的代号（见那里的注释），文字在这里按界面语言生成
SAVE_ERRORS = {
    "not_ready": ("应用还没初始化完", "the app isn't ready yet"),
    "missing": ("找不到下好的文件", "the downloaded file is missing"),
    "create_failed": (("没法在 qqmusic 文件夹里创建", "can't create it in the qqmusic folder") if ios_host is not None
                      else ("没法在「下载」目录里创建", "can't create it in the Downloads folder")),
    "open_failed": ("打不开输出流", "can't open the output stream"),
    "io": ("写入时出错", "write error"),
}


def _folder(sub=""):
    """下载目录的说法，随平台变：安卓是公开的「下载/qqmusic」，iOS 是「文件」App 里应用的 qqmusic 文件夹。sub 是专辑的子文件夹。"""
    if ios_host is not None:
        return q.t(f"「文件」App 的 qqmusic/{sub}" if sub else "「文件」App 的 qqmusic 文件夹",
                   f"qqmusic/{sub} in the Files app" if sub else "qqmusic in the Files app")
    return q.t(f"「下载/qqmusic/{sub}」", f"Download/qqmusic/{sub}")


def _save_target():
    return q.t("「文件」App", "the Files app") if ios_host is not None else q.t("「下载」目录", "the Downloads folder")


def _save_reason(cause):
    code, _, detail = cause.partition(":")
    zh, en = SAVE_ERRORS.get(code, (cause, cause))   # 没登记过的原因原样显示
    return q.t(zh, en) + (q.t(f"（{detail}）", f" ({detail})") if detail and code in SAVE_ERRORS else "")


def _song_result(result, saved):
    if result.ok:
        return ("done", {"code": "saved"}, saved) if saved else ("failed", {"code": "nothing"}, [])
    if result.reason == "download" and result.kind in OFFLINE:
        return "failed", {"code": result.kind}, []
    if result.reason == "vip":
        return "failed", {"code": "vip", "denied": bool(api().key)}, []
    return "failed", {"code": result.reason, "detail": result.detail}, []      # detail 是原始报错，_message 显示时再翻译


def _album_result(result, sub, saved):
    if result.error:
        return "failed", {"code": result.error[0], "detail": result.error[1]}, saved
    if result.skipped and not result.done and not result.failed:      # 整张都是 VIP，按设置全跳过了
        return "done", {"code": "skipped", "count": result.skipped}, saved
    if not result.failed:
        return "done", {"code": "album", "sub": sub, "done": result.done, "skipped": result.skipped}, saved
    return ("partial" if saved else "failed"), {
        "code": "album", "sub": sub, "done": result.done, "skipped": result.skipped, "failed": len(result.failed),
        "vip": sum(reason == "vip" for _, reason, _, _ in result.failed),
        "offline": sum(reason == "download" and kind in OFFLINE for _, reason, _, kind in result.failed),
        "denied": bool(api().key)}, saved


def _message(task):
    """任务下面那行说明，按当前语言生成。任务里只存语言无关的结果（代号和数字，见 _download），所以切换语言后旧任务也跟着换。"""
    result = task["result"]
    if result is None:
        return ""
    code, detail = result["code"], _friendly(result.get("detail", ""))
    folder = _folder()
    if code == "stopped":
        return q.t("已停止", "Stopped")
    if code == "saved":
        n = len(task["saved"])
        return q.t(f"已保存 {n} 个文件到{folder}", f"Saved {n} file{'' if n == 1 else 's'} to {folder}")
    if code == "skipped":
        return q.t("这张专辑的曲目都是 VIP，按设置全部跳过了，没有下载文件",
                   "Every track of this album is VIP, so per the settings they were all skipped - nothing was downloaded")
    if code == "album":
        where = _folder(result["sub"])
        if not result.get("failed"):
            return (q.t(f"专辑已保存到{where}", f"Album saved to {where}")
                    + (q.t(f"（跳过 {result['skipped']} 首 VIP）", f" ({result['skipped']} VIP skipped)")
                       if result["skipped"] else ""))
        text = q.t(f"成功 {result['done']} 首，失败 {result['failed']} 首", f"{result['done']} ok, {result['failed']} failed")
        if result["done"]:
            text += q.t(f"，已保存的在{where}", f" - the rest are in {where}")
        if result["vip"] and not result["denied"]:
            text += q.t("；VIP 曲目需要在「设置」里粘贴 VIP 账号的 Cookie",
                        " - VIP tracks need the Cookie of a VIP account (Settings)")
        elif result["offline"]:
            text += q.t("；有几首是网络不稳定没下完", " - some were cut off by a bad connection")
        return text
    if code == "vip":
        return (q.t("当前登录的账号没有这首歌的权限", "The logged-in account has no access to this song") if result["denied"]
                else q.t("VIP 歌曲，需要在「设置」里粘贴 VIP 账号的 Cookie",
                         "VIP song - paste the Cookie of a VIP account in Settings"))
    if code == "unlicensed":
        return q.t("可能无版权或已下架，换个版本试试", "Probably unlicensed or taken down - try another version")
    if code == "network":
        return q.t("网络不稳定，试了几次都没下完，换个网络再试试", "The connection kept dropping - try again on another network")
    if code in ("http", "cdn"):
        return q.t("下载链接失效了，重新下载一次就好", "The download link expired - download it again")
    if code == "url":
        return q.t(f"获取下载地址失败：{detail}", f"Couldn't get the download URL: {detail}")
    if code == "download":
        return q.t(f"没下载下来：{detail}", f"Download failed: {detail}")
    if code == "tracks":
        return q.t(f"获取专辑曲目失败：{detail}", f"Couldn't get the track list: {detail}")
    if code == "empty":
        return q.t("这张专辑没有曲目", "This album has no tracks")
    if code == "nothing":
        return q.t("没有下载到任何文件", "Nothing was downloaded")
    if code == "save":
        why = result["name"] + q.t("：", ": ") + _save_reason(result["cause"])
        return q.t(f"保存到{_save_target()}失败：{why}", f"Couldn't save to {_save_target()}: {why}")
    return q.t(f"出错了：{detail}", f"Something went wrong: {detail}")


def _stop_downloads(args):
    _stop.set()
    return {}


def _snapshot():
    """下载队列的当前状态，给界面显示用（不带条目本身）。"""
    with _lock:
        tasks = [{k: v for k, v in t.items() if k != "item"} for t in _tasks]
    for task in tasks:                    # 说明文字在锁外生成：读到的 result / saved 都是整体替换的，不会被改一半
        task["message"] = _message(task)
    return {"tasks": tasks, "active": any(t["state"] in BUSY for t in tasks)}


def _clear_tasks(args):
    with _lock:
        _tasks[:] = [t for t in _tasks if t["state"] not in DONE]
    return _snapshot()


# ---------------------------------------------------------------- 对外入口

def _poll(args):
    wanted = args.get("jobs") or []
    with _lock:
        jobs = {job: _jobs.pop(job) for job in wanted if _jobs.get(job) is not None}
    return {"jobs": jobs, **_snapshot()}


def _hello(args):
    _apply_language()                  # 「跟随系统」时每次打开页面都重新问一次：用户可能中途改了手机的系统语言
    return {"version": VERSION, "settings": _settings_public()}


METHODS = {
    "hello": _hello,
    "settings_set": _set_settings,
    "search": _start_search,
    "page": _get_page,
    "tracks": _get_tracks,
    "download": _enqueue,
    "stop": _stop_downloads,
    "tasks_clear": _clear_tasks,
    "poll": _poll,
}


def _json(obj):
    return json.dumps(obj, ensure_ascii=False)


def handle(method, args_json="{}"):
    """Java 桥接的唯一入口：返回 JSON 字符串，形如 {"ok": true / false, ...}。"""
    try:
        fn = METHODS.get(method)
        if fn is None:
            return _json({"ok": False, "error": q.t(f"后台没有「{method}」这个方法", f'The backend has no method "{method}"')})
        result = fn(json.loads(args_json or "{}"))
        return _json({"ok": "error" not in result, **result})
    except Exception:
        traceback.print_exc(file=_REAL_ERR)
        return _json({"ok": False, "error": q.t("后台出错了：\n", "Backend error:\n") + traceback.format_exc()[-1200:]})


# ---------------------------------------------------------------- 初始化

_REAL_ERR = sys.stderr
if not isinstance(sys.stdout, _Tap):
    sys.stdout, sys.stderr = _Tap(sys.stdout), _Tap(sys.stderr)
_apply_language()
q.progress_callback = _on_progress
q.print_table = lambda *unused: None      # 整张曲目表用不上：界面里逐首显示进度就够了
os.makedirs(STAGING, exist_ok=True)
