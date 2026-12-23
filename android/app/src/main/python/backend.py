"""安卓界面用的接口层。

网页（assets/ui/index.html）只通过 Java 桥接调用 handle(方法名, 参数 JSON 字符串)，拿回结果 JSON 字符串。
搜索、下载这类耗时操作都交给后台线程，handle 立即返回；网页再用 poll 轮询结果，所以桥接线程从不会被网络请求占住。
搜索、下载、写标签的真正逻辑都在 qqmusic.py 里（构建时从仓库根目录拷进来），这里只做转接。
"""

import argparse
import json
import os
import queue
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

import qqmusic as q

try:
    from java import jclass          # Chaquopy 的 Java 互操作；在电脑上测试时用假的 java 模块顶替
except ImportError:
    jclass = None

VERSION = "1.0.0"
HOME = os.environ["HOME"]             # 应用私有目录（Chaquopy 设的环境变量），卸载应用时一并清掉
SETTINGS = os.path.join(HOME, "settings.json")
COOKIE = os.path.join(HOME, "cookie.txt")
STAGING = os.path.join(HOME, "staging")     # 先下到这里，写完标签再搬进「下载」目录
DIR_NAME = "下载/qqmusic"
DEFAULTS = {"skip_vip": False, "lyrics": False, "cover": False, "quality": "auto"}
SONG_FIELDS = tuple(q.Song.__dataclass_fields__)
ALBUM_FIELDS = tuple(q.Album.__dataclass_fields__)
DONE_STATES = ("完成", "部分失败", "失败", "已停止")
BUSY_STATES = ("等待中", "下载中")

_lock = threading.RLock()
_current = threading.local()          # 下载线程的「当前任务」和它 print() 出来的内容
_jobs = {}                            # 搜索任务的号 -> 结果；被 poll 取走后就删掉
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
_search = {}                          # search_id -> q.Pager；只留最近一次搜索，换关键词后旧的翻页缓存就丢掉
_tasks = []                           # 下载队列，「下载」页显示的就是它
_queue = queue.Queue()
_worker = None
_stop = threading.Event()


# ---------------------------------------------------------------- 输出与进度

class _Tap:
    """顶替 sys.stdout / sys.stderr：下载线程里 print() 出来的行记进当前任务；别的线程的原样转发。"""

    def __init__(self, real):
        self.real, self._buffer, self._lock = real, "", threading.Lock()

    def write(self, text):
        with self._lock:
            self._buffer += text
            *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            into = getattr(_current, "lines", None)
            if into is not None:
                into.append(line)
            else:
                self.real.write(line + "\n")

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

_settings = dict(DEFAULTS)
try:
    with open(SETTINGS, encoding="utf-8") as _fh:
        _settings.update(json.load(_fh))
except (OSError, ValueError):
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


def _ns(**extra):
    """按设置拼出 qqmusic.py 里各个函数要的 args。"""
    ns = argparse.Namespace(output="", lyrics=_settings["lyrics"], cover=_settings["cover"],
                            skip_vip=_settings["skip_vip"], quality=_settings["quality"])
    for key, value in extra.items():
        setattr(ns, key, value)
    return ns


def _settings_public():
    return {**_settings, "logged_in": bool(api().key), "cookie_saved": os.path.isfile(COOKIE)}


def _set_settings(args):
    global _api
    with _lock:
        for key in DEFAULTS:
            if key in args:
                value = args[key]
                if key == "quality" and value not in ("auto",) + tuple(q.QUALITIES):
                    value = "auto"
                if key != "quality":
                    value = bool(value)
                _settings[key] = value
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
    for words, words_cn in (
            (("no address associated with hostname", "name or service not known", "getaddrinfo failed",
              "name resolution", "nodename nor servname"), "域名解析失败"),
            (("timed out", "timeout"), "连接超时"),
            (("network is unreachable", "no route to host", "network unreachable"), "网络不可用"),
            (("connection refused", "connection reset", "connection aborted", "remote end closed", "record layer failure",
              "unexpected eof", "ssleoferror"), "连接被中断"),
            (("certificate", "ssl"), "安全连接失败")):
        if any(w in low for w in words):
            return f"{words_cn}，请检查网络后重试（{text}）"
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
        return {"error": "请输入关键词"}
    kind = "album" if args.get("kind") == "album" else "song"
    search_id = uuid.uuid4().hex[:12]
    _search.clear()
    _search[search_id] = q.Pager(api(), _ns(), kind, text)
    return _get_page({"search_id": search_id, "page": 1})


def _get_page(args):
    search_id = args.get("search_id")
    pager = _search.get(search_id)
    if pager is None:
        return {"error": "这次的搜索结果已经不在了，请重新搜索"}
    page = max(int(args.get("page") or 1), 1)

    def work():
        items, note = pager.page(page)
        if items:
            empty = ""
        else:
            empty = q.nothing_found(pager, pager.text) if page == 1 else "没有更多结果了"
        return {"page": page, "finished": pager.finished, "note": _phone_text(note or ""), "empty": empty,
                "items": [{**asdict(item), "index": i} for i, item in enumerate(items, 1)]}

    return {"job": _job(work), "search_id": search_id, "page": page, "kind": pager.kind}


def _get_tracks(args):
    album = q.Album(**{k: v for k, v in (args.get("album") or {}).items() if k in ALBUM_FIELDS})
    if not album.mid:
        return {"error": "专辑信息不完整，请重新搜索"}

    def work():
        tracks = api().album_tracks(album)
        return {"album": asdict(album), "items": [{**asdict(s), "index": i} for i, s in enumerate(tracks, 1)]}

    return {"job": _job(work)}


# ---------------------------------------------------------------- 下载队列

class _NoJava:
    """电脑上测试时顶替 Java 那边的 Saver。"""

    @staticmethod
    def saveToDownloads(*unused):
        return "这个环境里没有安卓接口"


def _publish(path, subdir):
    """把下载好的一个文件搬进「下载」目录；返回 (文件名, 出错原因)，成功时原因为空串。"""
    name = os.path.basename(path)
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
            task = {"id": uuid.uuid4().hex[:12], "kind": kind, "title": item.title, "state": "等待中",
                    "done": 0, "total": 0, "message": "", "saved": [],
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
            _set(task, state="已停止", message="已停止")
            if _queue.empty():
                _stop.clear()
            continue
        _current.task, _current.lines = task, []
        _set(task, state="下载中")
        try:
            _download(task)
        except Exception as e:
            _current.lines = None            # 让下面的报错进系统日志，而不是只进任务自己的记录
            traceback.print_exc(file=_REAL_ERR)
            _set(task, state="失败", message=_friendly(e) or type(e).__name__)
        finally:
            _current.task = _current.lines = None
        time.sleep(0.3)


def _phone_text(line):
    """qqmusic.py 的提示是写给命令行用户的（有 -s 参数、--help），这里换成手机上的说法。"""
    return (line.strip().lstrip("×!").strip()
            .replace("开了 -s：", "").replace("按 n 继续", "点「加载更多」继续")
            .replace("按 -s 的要求", "按设置").replace("（见 --help）", "").rstrip("，"))


def _download(task):
    folder = os.path.join(STAGING, task["id"])
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    sub = ""                                  # 专辑在「下载」目录里的子文件夹
    try:
        if task["kind"] == "album":
            album = q.Album(**task["item"])
            ok = q.download_album(api(), album, _ns(output=folder))
            sub = q.safe_filename(album.title)
            base = os.path.join(folder, sub)
            published = [_publish(os.path.join(base, name), sub) for name in sorted(os.listdir(base))] \
                if os.path.isdir(base) else []
        else:
            song = q.Song(**task["item"])
            ok = q.download_song(api(), song, _ns(), dest_dir=folder)
            published = [_publish(os.path.join(folder, name), "") for name in sorted(os.listdir(folder))]
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    saved = [name for name, err in published if not err]
    errors = [f"{name}：{err}" for name, err in published if err]
    if errors:
        _set(task, saved=saved, state="失败", message=f"保存到「下载」目录失败：{errors[0]}")
        return
    lines = _current.lines
    if ok:
        if not saved:
            nothing = next((_phone_text(ln) for ln in lines if "跳过" in ln and "都是 VIP" in ln), "没有下载到任何文件")
            _set(task, state="完成", message=nothing)
            return
        # 部分曲目是 VIP 被跳过时，qqmusic.py 会打印「按 -s 的要求跳过 3 首 VIP 曲目：……」
        skipped = next((m.group(1) for ln in lines if "跳过" in ln and "全部" not in ln
                        for m in [re.search(r"跳过 (\d+) 首 VIP", ln)] if m), "")
        _set(task, saved=saved, state="完成",
             message=f"已保存 {len(saved)} 个文件到「{DIR_NAME}{('/' + sub) if sub else ''}」"
                     + (f"（跳过 {skipped} 首 VIP）" if skipped else ""))
        return
    # qqmusic.py 打印的结果行，例如「× 拿不到下载地址：VIP 歌曲需要登录……」「专辑完成：成功 9 首，失败 2 首 -> 文件夹」
    detail = next((_phone_text(ln) for ln in reversed(lines) if ln.strip()[:1] in "×!"), "")
    if "下载中断" in detail or "下载不完整" in detail:
        detail = "网络不稳定，这一首试了几次都没下完，请换个网络再试"
    elif "VIP 歌曲需要登录" in detail and not api().key:
        detail += "，在「设置」里粘贴 Cookie"
    summary = next((ln.split("专辑完成：", 1)[1].split(" -> ")[0].strip() for ln in lines if "专辑完成：" in ln), "")
    _set(task, saved=saved, state="部分失败" if saved else "失败",
         message=f"{summary}（{detail}）" if summary and detail else summary or detail or "没下载下来")


def _stop_downloads(args):
    _stop.set()
    return {}


def _snapshot():
    """下载队列的当前状态，给界面显示用（不带条目本身）。"""
    with _lock:
        tasks = [{k: v for k, v in t.items() if k != "item"} for t in _tasks]
    return {"tasks": tasks, "active": any(t["state"] in BUSY_STATES for t in tasks)}


def _clear_tasks(args):
    with _lock:
        _tasks[:] = [t for t in _tasks if t["state"] not in DONE_STATES]
    return _snapshot()


# ---------------------------------------------------------------- 对外入口

def _poll(args):
    wanted = args.get("jobs") or []
    with _lock:
        jobs = {job: _jobs.pop(job) for job in wanted if _jobs.get(job) is not None}
    return {"jobs": jobs, **_snapshot()}


def _hello(args):
    return {"version": VERSION, "dir": DIR_NAME, "settings": _settings_public()}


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
            return _json({"ok": False, "error": f"后台没有「{method}」这个方法"})
        result = fn(json.loads(args_json or "{}"))
        return _json({"ok": "error" not in result, **result})
    except Exception:
        traceback.print_exc(file=_REAL_ERR)
        return _json({"ok": False, "error": "后台出错了：\n" + traceback.format_exc()[-1200:]})


# ---------------------------------------------------------------- 初始化

_REAL_ERR = sys.stderr
if not isinstance(sys.stdout, _Tap):
    sys.stdout, sys.stderr = _Tap(sys.stdout), _Tap(sys.stderr)
q.progress_callback = _on_progress
q.print_table = lambda *unused: None      # 整张曲目表用不上：界面里逐首显示进度就够了
os.makedirs(STAGING, exist_ok=True)
