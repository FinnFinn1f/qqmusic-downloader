#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""QQ音乐搜索下载小工具的图形界面（只用 Python 标准库自带的 tkinter，需要 Python 3.8+）

用法:
    双击本文件（.pyw 会用 pythonw 打开，没有黑色控制台窗口），或者命令行运行:
    python qqmusic_gui.pyw                      打开窗口
    python qqmusic_gui.pyw 晴天 -s -o D:\\Music   预填选项并直接搜索（参数和 qqmusic.py 通用）

qqmusic_gui.pyw 要和 qqmusic.py 放在同一个目录；登录 Cookie 同样读脚本目录下的 cookie.txt。
"""

import argparse
import os
import queue
import subprocess
import sys
import threading
import time
import traceback

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:        # 个别 Linux 发行版把 tkinter 拆成了单独的包
    tk = None

import qqmusic as q

TITLE = "QQ音乐搜索下载小工具"
QUALITY_VALUES = ("auto", "128", "320", "flac")       # 音质下拉框各个选项对应的 -q 取值
QUALITY_NAMES = ("自动", "128k", "320k", "FLAC")
COLUMNS = {                                          # (列 id, 表头, 宽度, 是否随窗口拉伸, 对齐)
    "song": (("number", "#", 40, False, "center"), ("name", "歌名", 240, True, "w"),
             ("singer", "歌手", 150, True, "w"), ("album", "专辑", 190, True, "w"),
             ("time", "时长", 60, False, "center"), ("size", "大小", 75, False, "center"),
             ("note", "备注", 55, False, "center")),
    "album": (("number", "#", 40, False, "center"), ("name", "专辑", 420, True, "w"),
              ("singer", "歌手", 250, True, "w"), ("date", "发行", 90, False, "center")),
}


def make_dpi_aware():
    """Windows 高分屏下让界面不发虚（之后所有尺寸都按 tk scaling 放大）。"""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass        # 老系统没有这个接口，退回系统自动放大


def alert(text, parent=None):
    """弹窗报错：用 pythonw 双击启动时没有控制台，出错只能靠弹窗让人看到。"""
    if tk is not None:
        root = parent or tk.Tk()
        if parent is None:
            root.withdraw()
        messagebox.showerror(TITLE, text, parent=root)
        if parent is None:
            root.destroy()
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, TITLE, 0x10)
    else:
        print(text, file=sys.__stderr__)


class LogWriter:
    """顶替 sys.stdout / sys.stderr：把 qqmusic.py 里 print() 出来的内容按行收进队列，界面线程定时取走显示。"""

    def __init__(self):
        self.lines = queue.Queue()
        self._buffer, self._lock = "", threading.Lock()

    def write(self, text):
        with self._lock:
            self._buffer += text
            *lines, self._buffer = self._buffer.split("\n")
        for line in lines:
            self.lines.put(line)

    def isatty(self):
        return False

    def flush(self):
        pass


class App:
    """主窗口。联网和下载都在后台线程里，线程只往 self.ui 丢事件，由 _poll 回到界面线程处理。"""

    def __init__(self, root, opts, log):
        self.root, self.opts, self.log_writer = root, opts, log
        self.scale = float(root.tk.call("tk", "scaling")) / (96 / 72)     # 高分屏下的缩放比例
        kind, text = q.parse_query(" ".join(opts.keyword), opts.album)
        self.api = q.QQMusic(q.load_cookie(opts))
        self.ui = queue.Queue()             # 后台线程 -> 界面线程
        self.tasks = queue.Queue()          # 待下载的 (类型, 条目, 参数, 队列里的行 id)
        self.pager, self.page_no, self.items = None, 0, []
        self.items_kind = kind              # 当前表格里放的是歌曲还是专辑
        self.searching, self.active, self.stop_flag = False, None, False
        self.again = False                 # 搜索还没回来时又改了关键词 / 选项：等它回来再搜一次
        self.progress = None                # 正在下载的文件：(已下载字节, 总字节)
        self.message = self.page_message = ""
        self.kind = tk.StringVar(value=kind)
        self._build()
        self.keyword.insert(0, text)
        if not text:
            self.message = "输入关键词后回车，或者点「搜索」"
            self._refresh_status()
        q.progress_callback = lambda done, total: setattr(self, "progress", (done, total))
        q.print_table = lambda *unused: None    # 界面里不打印整张曲目表，日志里逐首显示进度就够了
        threading.Thread(target=self._download_loop, daemon=True).start()
        self._timer = root.after(80, self._poll)     # 后台线程的事件靠它定时取回界面线程
        if text:
            root.after(100, self.search)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def px(self, size):
        return int(size * self.scale)

    # ---- 界面 ----

    def _build(self):
        root, px = self.root, self.px
        root.title(TITLE + ("  ·  已登录" if self.api.key else ""))
        # 高度按一页 20 首不用滚动就能看全来定，屏幕不够高就缩到屏幕内
        root.geometry(f"{px(1040)}x{min(px(800), root.winfo_screenheight() - px(90))}")
        root.minsize(px(880), px(560))
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=3)      # 搜索结果
        root.rowconfigure(4, weight=1)      # 下载队列 / 日志
        style = ttk.Style(root)
        style.configure("Treeview", rowheight=px(22))

        # 第一行：关键词、歌曲 / 专辑、搜索
        top = ttk.Frame(root, padding=(px(10), px(8), px(10), px(4)))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="关键词").grid(row=0, column=0, padx=(0, px(6)))
        self.keyword = ttk.Entry(top)
        self.keyword.grid(row=0, column=1, sticky="ew")
        self.keyword.bind("<Return>", lambda event: self.search())
        self.keyword.bind("<Control-a>", lambda event: self.keyword.selection_range(0, "end"))
        for col, label, value, padx in ((2, "歌曲", "song", px(10)), (3, "专辑", "album", px(2))):
            radio = ttk.Radiobutton(top, text=label, value=value, variable=self.kind, command=self.search)
            radio.grid(row=0, column=col, padx=(padx, 0))
        self.search_btn = ttk.Button(top, text="搜索", width=8, command=self.search)
        self.search_btn.grid(row=0, column=4, padx=(px(10), 0))

        # 第二行：和命令行选项一一对应的开关
        opts = ttk.Frame(root, padding=(px(10), 0, px(10), px(6)))
        opts.grid(row=1, column=0, sticky="ew")
        opts.columnconfigure(6, weight=1)
        self.skip_vip = tk.BooleanVar(value=self.opts.skip_vip)
        self.lyrics = tk.BooleanVar(value=self.opts.lyrics)
        self.cover = tk.BooleanVar(value=self.opts.cover)
        skip = ttk.Checkbutton(opts, text="无视 VIP 歌曲", variable=self.skip_vip, command=self.search)
        skip.grid(row=0, column=0, padx=(0, px(16)))
        ttk.Checkbutton(opts, text="保存歌词", variable=self.lyrics).grid(row=0, column=1, padx=(0, px(16)))
        ttk.Checkbutton(opts, text="封面写进文件", variable=self.cover).grid(row=0, column=2, padx=(0, px(16)))
        ttk.Label(opts, text="音质").grid(row=0, column=3, padx=(0, px(4)))
        self.quality = ttk.Combobox(opts, values=QUALITY_NAMES, state="readonly", width=6)
        self.quality.current(QUALITY_VALUES.index(self.opts.quality))
        self.quality.bind("<<ComboboxSelected>>", lambda event: self.render())
        self.quality.grid(row=0, column=4, padx=(0, px(16)))
        ttk.Label(opts, text="保存到").grid(row=0, column=5, padx=(0, px(4)))
        self.output = ttk.Entry(opts)
        self.output.insert(0, self.opts.output)
        self.output.grid(row=0, column=6, sticky="ew")
        ttk.Button(opts, text="浏览…", command=self.browse).grid(row=0, column=7, padx=(px(6), 0))

        # 搜索结果
        table = ttk.Frame(root)
        table.grid(row=2, column=0, sticky="nsew", padx=(px(10), 0))
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        # 自然高度设成一页 20 行：窗口拉开时多出来的空间按 3:1 分给结果表和下面的面板
        self.tree = ttk.Treeview(table, show="headings", selectmode="extended", height=20)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(px(4), 0))
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self._double_click)
        self.tree.bind("<Return>", lambda event: self.download_selected())
        self.tree.bind("<Control-a>", lambda event: self.tree.selection_set(self.tree.get_children()))
        self.render()

        # 翻页和下载按钮
        nav = ttk.Frame(root, padding=(px(10), px(6)))
        nav.grid(row=3, column=0, sticky="ew")
        nav.columnconfigure(2, weight=1)
        self.prev_btn = ttk.Button(nav, text="◀ 上一页", command=lambda: self.go(-1), state="disabled")
        self.prev_btn.grid(row=0, column=0)
        self.page_label = ttk.Label(nav, text="第 0 页", width=8, anchor="center")
        self.page_label.grid(row=0, column=1, padx=px(4))
        self.next_btn = ttk.Button(nav, text="下一页 ▶", command=lambda: self.go(1), state="disabled")
        self.next_btn.grid(row=0, column=2, sticky="w")
        self.note_label = ttk.Label(nav, text="", foreground="#666666", anchor="e")
        self.note_label.grid(row=0, column=3, sticky="e", padx=px(12))
        self.dl_btn = ttk.Button(nav, text="下载选中", command=self.download_selected, state="disabled")
        self.dl_btn.grid(row=0, column=4, padx=(0, px(6)))
        self.all_btn = ttk.Button(nav, text="下载本页全部", command=self.download_page, state="disabled")
        self.all_btn.grid(row=0, column=5)

        # 下载队列 + 日志
        pane = ttk.PanedWindow(root, orient="horizontal")
        pane.grid(row=4, column=0, sticky="nsew", padx=px(10), pady=(0, px(6)))
        tasks = ttk.Labelframe(pane, text="下载队列", padding=px(4))
        pane.add(tasks, weight=1)
        tasks.columnconfigure(0, weight=1)
        tasks.rowconfigure(0, weight=1)
        self.queue = ttk.Treeview(tasks, columns=("status", "name"), show="headings", selectmode="none", height=4)
        self.queue.heading("status", text="状态")
        self.queue.heading("name", text="内容")
        self.queue.column("status", width=px(70), minwidth=px(60), stretch=False, anchor="center")
        self.queue.column("name", width=px(300), stretch=True, anchor="w")
        self.queue.grid(row=0, column=0, sticky="nsew")
        for tag, color in (("busy", "#555555"), ("ok", "#1a7f37"), ("fail", "#c62828")):
            self.queue.tag_configure(tag, foreground=color)
        log = ttk.Labelframe(pane, text="日志", padding=px(4))
        pane.add(log, weight=1)
        log.columnconfigure(0, weight=1)
        log.rowconfigure(0, weight=1)
        self.log = tk.Text(log, height=4, wrap="word", state="disabled", relief="flat",
                           background="#fafafa", padx=px(4), pady=px(2), font=style.lookup("Treeview", "font"))
        self.log.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(log, orient="vertical", command=self.log.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scrollbar.set)
        root.after(50, lambda: pane.sashpos(0, px(520)))      # 等布局算完再定分栏位置

        # 状态栏：进度条、当前状态、停止、打开保存目录
        bar = ttk.Frame(root, padding=(px(10), 0, px(10), px(8)))
        bar.grid(row=5, column=0, sticky="ew")
        bar.columnconfigure(1, weight=1)
        self.progressbar = ttk.Progressbar(bar, length=px(150), maximum=100)
        self.progressbar.grid(row=0, column=0, padx=(0, px(10)))
        self.status_label = ttk.Label(bar, text="", anchor="w")
        self.status_label.grid(row=0, column=1, sticky="ew")
        self.stop_btn = ttk.Button(bar, text="停止", command=self.stop, state="disabled")
        self.stop_btn.grid(row=0, column=2, padx=(0, px(6)))
        ttk.Button(bar, text="打开保存目录", command=self.open_folder).grid(row=0, column=3)
        self.keyword.focus_set()

    def args(self):
        """按界面上的选项拼出 qqmusic.py 里各个函数要的 args。"""
        return argparse.Namespace(quality=QUALITY_VALUES[self.quality.current()],
                                  output=self.output.get().strip() or "downloads",
                                  lyrics=self.lyrics.get(), cover=self.cover.get(), skip_vip=self.skip_vip.get())

    def render(self):
        """把当前页的结果画到表格里（换音质时也重新画一次，大小那一列跟着变）。"""
        kind, quality = self.items_kind, self.args().quality
        self.tree.configure(columns=[column[0] for column in COLUMNS[kind]])
        for col, heading, width, stretch, anchor in COLUMNS[kind]:
            self.tree.heading(col, text=heading)
            self.tree.column(col, width=self.px(width), minwidth=self.px(40), stretch=stretch, anchor=anchor)
        self.tree.delete(*self.tree.get_children())
        for i, item in enumerate(self.items, 1):
            if kind == "song":
                size = q.human_size(item.sizes[quality]) if item.sizes.get(quality) else "-"
                row = (i, item.name, "、".join(item.singers), item.album, q.fmt_time(item.interval), size,
                       "VIP" if item.vip else "")
            else:
                row = (i, item.name, item.singer, item.date)
            self.tree.insert("", "end", iid=str(i), values=row)

    # ---- 搜索 ----

    def search(self):
        """用当前关键词和选项从头搜第 1 页。"""
        text = self.keyword.get().strip()
        if not text:
            return
        self.pager, self.items, self.items_kind = q.Pager(self.api, self.args(), self.kind.get(), text), [], self.kind.get()
        self.render()
        if self.searching:                 # 上一次还没回来：等它回来再搜，回来的旧结果会被丢弃
            self.again = True
            return
        self.load(1)

    def go(self, step):
        if not self.searching and self.pager:
            self.load(max(self.page_no + step, 1))

    def load(self, page):
        """显示第 page 页：已经取过的直接显示，否则去后台取。"""
        pager = self.pager
        if len(pager.pages) >= page or pager.finished:
            self._show_page(pager, page, *pager.page(page))
            return
        self.searching = True
        self.search_btn.configure(state="disabled", text="搜索中…")
        self.dl_btn.configure(state="disabled")
        self.all_btn.configure(state="disabled")
        self.message = f"正在搜索「{pager.text}」第 {page} 页…"
        self._refresh_status()
        threading.Thread(target=self._fetch, args=(pager, page), daemon=True).start()

    def _fetch(self, pager, page):
        try:
            items, note = pager.page(page)
            self.ui.put(("page", pager, page, items, note))
        except q.ApiError as e:
            self.ui.put(("message", f"搜索失败: {e}"))
        except Exception:
            traceback.print_exc()            # 进日志
            self.ui.put(("message", "搜索时出错了，详见日志"))
        finally:
            self.ui.put(("searched",))

    def _show_page(self, pager, page, items, note):
        if pager is not self.pager:
            return                          # 已经换了关键词，旧结果不要了
        self.page_no, self.items, self.items_kind = page, items, pager.kind
        self.render()
        self.page_label.configure(text=f"第 {page} 页")
        self.note_label.configure(text=note or "")
        self.prev_btn.configure(state="normal" if page > 1 else "disabled")
        self.next_btn.configure(state="disabled" if pager.finished else "normal")
        state = "normal" if items else "disabled"
        self.dl_btn.configure(state=state)
        self.all_btn.configure(state=state)
        if not items:
            self.page_message = q.nothing_found(pager, pager.text) if page == 1 else "没有更多结果了"
        else:
            self.page_message = f"「{pager.text}」第 {page} 页，共 {len(items)} 条。双击某一行，或选中后点「下载选中」"
            if not self.api.key and not self.skip_vip.get():
                self.page_message += "（没有登录 Cookie，标了 VIP 的下不了）"
        self.message = self.page_message

    # ---- 下载 ----

    def enqueue(self, items):
        """把条目排进下载队列；各个开关在排队时就固定下来，之后再改界面不影响它们。"""
        if not items:
            return
        kind, args = self.items_kind, self.args()
        for item in items:
            iid = self.queue.insert("", "end", values=("等待中", item.title))
            self.tasks.put((kind, item, args, iid))
        self.message = f"已加入下载队列：{len(items)} 项"
        self._refresh_status()

    def download_selected(self):
        if self.items:
            self.enqueue([self.items[int(iid) - 1] for iid in self.tree.selection()])

    def download_page(self):
        if self.items:
            self.enqueue(self.items)

    def _double_click(self, event):
        if self.tree.identify_row(event.y):       # 双击表头不算
            self.download_selected()

    def stop(self):
        self.stop_flag = True
        self.message = "当前这一项下完就停，队列里没开始的会取消"
        self._refresh_status()

    def _download_loop(self):
        """后台线程：从队列里一项一项取出来下载。"""
        while True:
            kind, item, args, iid = self.tasks.get()
            self.ui.put(("task", iid, "下载中"))
            try:
                download = q.download_album if kind == "album" else q.download_song
                ok = download(self.api, item, args)
            except Exception:
                traceback.print_exc()            # 进日志
                ok = False
            self.ui.put(("task", iid, "完成" if ok else "失败"))
            time.sleep(0.3)
            if self.stop_flag:
                self.stop_flag = False
                while True:
                    try:
                        iid = self.tasks.get_nowait()[3]
                    except queue.Empty:
                        break
                    self.ui.put(("task", iid, "已停止"))

    def browse(self):
        path = filedialog.askdirectory(parent=self.root, initialdir=self.output.get().strip() or None,
                                       mustexist=False)
        if path:
            self.output.delete(0, "end")
            self.output.insert(0, path)

    def open_folder(self):
        path = os.path.abspath(self.output.get().strip() or "downloads")
        try:
            os.makedirs(path, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        except OSError as e:
            messagebox.showerror(TITLE, f"打不开目录 {path}:\n{e}", parent=self.root)

    def close(self):
        waiting = sum(self.queue.set(iid, "status") in ("等待中", "下载中") for iid in self.queue.get_children())
        if waiting and not messagebox.askyesno(TITLE, f"还有 {waiting} 项没下完，确定退出吗？", parent=self.root):
            return
        self.root.after_cancel(self._timer)      # 不然窗口关掉后轮询还会再触发一次
        self.root.destroy()

    # ---- 后台线程的事件回到界面线程 ----

    def _poll(self):
        try:
            self._handle_events()
        except Exception:
            traceback.print_exc()            # 进日志；轮询不能因为一次出错就停掉
        finally:
            self._timer = self.root.after(80, self._poll)

    def _handle_events(self):
        """处理后台线程送来的事件和日志行，然后刷新状态栏。"""
        for _ in range(500):
            try:
                event = self.ui.get_nowait()
            except queue.Empty:
                break
            if event[0] == "page":
                self._show_page(*event[1:])
            elif event[0] == "message":
                self.message = event[1]
            elif event[0] == "searched":
                self.searching = False
                self.search_btn.configure(state="normal", text="搜索")
                if self.again:
                    self.again = False
                    self.load(1)
            elif event[0] == "task":
                _, iid, status = event
                tag = {"下载中": "busy", "完成": "ok", "失败": "fail"}.get(status)
                self.queue.item(iid, values=(status, self.queue.set(iid, "name")), tags=(tag,) if tag else ())
                self.queue.see(iid)
                if status == "下载中":
                    self.active, self.progress = iid, None
                elif self.active == iid:
                    self.active = None
                    self.message = (f"没下下来：{self.queue.set(iid, 'name')}（原因见日志）" if status == "失败"
                                    else self.page_message)
                elif status == "已停止":
                    self.message = "已停止：队列里没开始的任务都取消了"
        lines = []
        while len(lines) < 500:
            try:
                lines.append(self.log_writer.lines.get_nowait())
            except queue.Empty:
                break
        if lines:
            self._append_log(lines)
        self._refresh_status()

    def _append_log(self, lines):
        self.log.configure(state="normal")
        self.log.insert("end", "\n".join(lines) + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 2000:      # 太长就删掉最旧的
            self.log.delete("1.0", "end-1500l")
        self.log.configure(state="disabled")
        self.log.see("end")

    def _refresh_status(self):
        if self.active:
            name = self.queue.set(self.active, "name")
            done, total = self.progress or (0, 0)
            text = f"正在下载：{name}"
            if done:
                text += f"   {q.human_size(done)}" + (f" / {q.human_size(total)}   {min(done * 100 // total, 100)}%"
                                                     if total else "")
            if self.tasks.qsize():
                text += f"   （队列里还有 {self.tasks.qsize()} 项）"
            self.progressbar["value"] = done * 100 / total if total else 0
        else:
            text = self.message
            self.progressbar["value"] = 0
            if self.tasks.empty():
                self.stop_flag = False       # 空闲时清掉残留的停止标记（比如最后一项刚好下完时才点了停止）
        self.status_label.configure(text=text)
        self.stop_btn.configure(state="normal" if self.active or not self.tasks.empty() else "disabled")


def main(argv=None):
    opts = q.build_parser().parse_args(argv)
    if tk is None:
        alert("这个 Python 没有 tkinter，打不开图形界面。\n\n"
              "Windows / macOS：用官方安装包重装 Python 时勾选 tcl/tk\n"
              "Debian / Ubuntu：sudo apt install python3-tk")
        return 1
    make_dpi_aware()
    root = tk.Tk()
    log = LogWriter()
    # pythonw 下 sys.stdout / sys.stderr 是 None；换成日志队列后 qqmusic.py 里的 print() 都进日志框
    sys.stdout = sys.stderr = log
    try:
        App(root, opts, log)
    except Exception:
        alert(traceback.format_exc(), root)
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
