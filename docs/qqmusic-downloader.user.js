// ==UserScript==
// @name         QQ音乐下载
// @name:en      QQ Music Downloader
// @namespace    https://github.com/FinnFinn1f/qqmusic-downloader
// @description  搜索、下载 QQ 音乐的歌曲和专辑：可选歌词、封面写进音频文件、整张专辑打包 zip。装成用户脚本后，用的是这个浏览器里登录的 y.qq.com 账号。
// @description:en Search and download songs and albums from QQ Music, with optional lyrics, cover art embedded in the audio, and albums packed into a zip. As a userscript it uses the account logged in to y.qq.com in this browser.
// @version      1.2.0
// @author       FinnFinn1F
// @license      MIT
// @homepageURL  https://github.com/FinnFinn1f/qqmusic-downloader
// @match        *://y.qq.com/*
// @match        *://*.y.qq.com/*
// @run-at       document-start
// @inject-into  content
// @noframes
// @grant        GM.setValue
// @grant        GM.getValue
// @connect      y.qq.com
// @connect      qq.com
// @connect      *.qq.com
// @connect      gtimg.cn
// @connect      *.gtimg.cn
// ==/UserScript==

// 这一个文件有两种用法，逻辑完全相同：
//   1. 用户脚本：装进浏览器的用户脚本管理器，打开 y.qq.com 时运行。页面本身就是 QQ 音乐，所以原搜索接口、
//      带登录身份的请求、读封面图都被接口放行。
//   2. 网页版：docs/index.html 直接加载本文件（docs 目录发布在 GitHub Pages 上）。只能用不查来源的接口（搜歌靠「按歌词搜」再重排），读不到封面，也不能登录。
// 界面挂在 Shadow DOM 里，QQ 音乐页面自己的样式影响不到它。

(() => {
  'use strict';

  // ---------------------------------------------------------------- 常量
  const VERSION = '1.2.0';
  const HOST_ID = 'qqmusic-downloader-root';
  const STORE_KEY = 'qqmusic_downloader_';
  const MUSICU = 'https://u.y.qq.com/cgi-bin/musicu.fcg';
  const SEARCH = 'https://c.y.qq.com/soso/fcgi-bin/search_for_qq_cp';
  const SUGGEST = 'https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg';
  const ALBUM_INFO = 'https://c.y.qq.com/v8/fcg-bin/fcg_v8_album_info_cp.fcg';
  const CDN_FALLBACK = 'https://dl.stream.qqmusic.qq.com/';
  // 音质名 -> [资源文件名前缀, 扩展名, 展示名]，顺序即从高到低
  const QUALITIES = { flac: ['F000', '.flac', 'FLAC'], '320': ['M800', '.mp3', '320k'], '128': ['M500', '.mp3', '128k'] };
  const ALBUM_PAGE = 20;    // 搜专辑一页显示多少条（接口一页也就给这么多）
  const LRC_TIMESTAMP = /^\[\d{1,2}:\d{2}(?:[.:]\d{1,3})?\]/m;
  const FLAC_MAGIC = [0x66, 0x4C, 0x61, 0x43];

  // 页面本身就是 QQ 音乐（用户脚本）时，接口把它当自己人
  const ON_SITE = /(^|\.)y\.qq\.com$/.test(location.hostname);
  // 搜歌的结果是一条连续的流，「一页」就是一次向接口要到的条数（原搜索接口上限 30，按歌词搜一次给 40）
  const SONG_PULL = ON_SITE ? 30 : 40;
  // JSONP 的回调要挂在真正的 window 上（油猴的沙箱里 window 是包了一层的）
  const W = typeof unsafeWindow !== 'undefined' ? unsafeWindow : window;
  // 用户脚本管理器给的存储（设置跟着脚本走）；没有就用网页自己的 localStorage
  const gmStore = typeof GM !== 'undefined' && typeof GM.getValue === 'function' && typeof GM.setValue === 'function'
    ? { get: (key) => GM.getValue(key), set: (key, value) => GM.setValue(key, value) } : null;

  // ---------------------------------------------------------------- 文案（中英各一份）
  const T = {
    zh: {
      'title.app': 'QQ音乐下载', 'title.search': 'QQ音乐下载', 'title.tracks': '专辑曲目', 'title.downloads': '下载', 'title.settings': '设置',
      'aria.back': '返回', 'aria.collapse': '收起', 'aria.open': '打开下载工具',
      'ph.search': '歌名 / 歌手 / 专辑', 'search.go': '搜索',
      'kind.song': '歌曲', 'kind.album': '专辑',
      'hint.start': '输入关键词开始搜索。下好的文件通过浏览器的下载保存',
      'hint.startSite': '输入关键词开始搜索。下载 VIP 歌曲用的是这个浏览器在 y.qq.com 登录的账号',
      'hint.searching': '正在搜索…',
      'hint.albums': '「{kw}」第 {p} 页，{n} 张专辑。点一张可以看它的曲目',
      'hint.albums1': '「{kw}」第 {p} 页，只有 1 张专辑。点开可以看它的曲目',
      'hint.songs': '「{kw}」第 {p} 页，{n} 条。勾选后点「下载选中」',
      'hint.songs1': '「{kw}」第 {p} 页，只有 1 条。勾选后点「下载选中」',
      'hint.loaded': '已经加载 {n} 条', 'hint.noresult': '没有找到和「{kw}」相关的内容',
      'more.load': '加载更多', 'more.end': '已经到底了',
      'tracks.pickAll': '全选', 'tracks.downloadAll': '下载整张', 'tracks.loading': '正在取曲目…',
      'tracks.count': '{name} · {singer} · 共 {n} 首', 'tracks.count1': '{name} · {singer} · 共 1 首',
      'dl.hint': '下好的文件点「保存」后交给浏览器下载：手机上点一次存一个文件，整张专辑默认打包成一个 zip。',
      'dl.stop': '停止', 'dl.clear': '清除已结束',
      'save': '保存', 'saveProgress': '保存 {i}/{n}', 'saveAgain': '再存一遍',
      'set.skip': '无视 VIP 歌曲', 'set.vipNote': '（没有登录时建议打开）', 'set.vipNoteWeb': '（网页版没法登录，建议打开）',
      'set.lyrics': '保存歌词', 'set.cover': '封面写进音频文件', 'set.quality': '音质',
      'set.zip': '整张专辑打包成 zip', 'set.zipNote': '（关掉的话要一首一首点「保存」）',
      'set.lang': '界面语言 / Language', 'lang.auto': '跟随系统',
      'q.auto': '自动（优先 320k）', 'q.flac': 'FLAC 无损',
      'bar.download': '下载选中', 'bar.picked': '已选 {n} 首', 'bar.pick': '勾选要下载的歌曲',
      'tab.search': '搜索', 'tab.downloads': '下载', 'tab.settings': '设置',
      'state.queued': '等待中', 'state.running': '下载中', 'state.done': '完成',
      'state.partial': '部分失败', 'state.failed': '失败', 'state.stopped': '已停止',
      'tasks.empty': '还没有下载任务', 'list.empty': '这里什么都没有', 'join': '、',
      'login.yes': '已登录', 'login.no': '未登录',
      'toast.queuedSong': '已加入下载队列：{n} 首', 'toast.queuedSong1': '已加入下载队列：1 首',
      'toast.queuedAlbum': '已加入下载队列：{n} 张专辑', 'toast.queuedAlbum1': '已加入下载队列：1 张专辑',
      'toast.none': '没有可下载的条目', 'toast.stop': '已停止，没下完的不再继续', 'toast.saved': '已交给浏览器下载',
      'about': '网页版 v{v}', 'aboutSite': '用户脚本 v{v}', 'untitled': '未命名',
      'e.network': '网络错误，请稍后再试', 'e.timeout': '请求超时，请稍后再试', 'e.http': '服务器返回错误（{status}）',
      'e.api': '接口返回错误 (code={code})', 'e.badReply': '接口返回了无法解析的内容',
      'e.url': '获取下载地址失败：{msg}', 'e.download': '下载失败：{msg}', 'e.cdn': '下载链接失效',
      'e.empty': '下载内容为空', 'e.incomplete': '下载不完整（{size} / {total}）',
      'e.vip': 'VIP 歌曲需要登录 VIP 账号：网页版没法登录，要装成用户脚本并在 y.qq.com 登录',
      'e.vipSite': '这个浏览器里的 y.qq.com 账号下载不了这首 VIP 歌曲，先登录有权限的账号再试',
      'e.unlicensed': '可能无版权或已下架',
      'e.tracks': '获取专辑曲目失败：{msg}', 'e.emptyAlbum': '这张专辑没有曲目', 'e.search': '搜索失败：{msg}',
      'e.downgrade': '没有 {want}，已改用 {got}',
      'e.format': '不是 MP3 / FLAC，无法写入封面', 'e.flac': 'FLAC 文件结构异常', 'e.coverLarge': '封面太大，写不进标签',
      'note.cover': '封面已写入（{size}）', 'note.coverSkip': '文件里已有封面', 'note.coverFail': '封面没取到，没写入',
      'note.noCoverInfo': '没有封面信息', 'note.coverError': '写封面失败：{msg}',
      'note.noLyric': '这首歌没有歌词', 'note.plainLyric': '歌词没有时间轴，存成纯文本', 'note.lyricFail': '歌词没取到：{msg}',
      'album.done': '成功 {ok} 首', 'album.failed': '失败 {n} 首', 'album.skipped': '跳过 {n} 首 VIP', 'sep': '，',
      'album.failedList': '。没下下来的：{names}', 'album.reasons': '（{msg}）', 'album.zip': '，打包成了一个 zip',
      'album.progress': '正在下第 {i} / {n} 首',
    },
    en: {
      'title.app': 'QQ Music Downloader', 'title.search': 'QQ Music Downloader', 'title.tracks': 'Album tracks', 'title.downloads': 'Downloads', 'title.settings': 'Settings',
      'aria.back': 'Back', 'aria.collapse': 'Hide', 'aria.open': 'Open the downloader',
      'ph.search': 'Song / artist / album', 'search.go': 'Search',
      'kind.song': 'Songs', 'kind.album': 'Albums',
      'hint.start': "Type a keyword to search. Files are saved through your browser's downloads",
      'hint.startSite': 'Type a keyword to search. VIP songs use the account logged in to y.qq.com in this browser',
      'hint.searching': 'Searching…',
      'hint.albums': '"{kw}" - page {p}, {n} albums. Tap one to see its tracks',
      'hint.albums1': '"{kw}" - page {p}, 1 album. Tap it to see its tracks',
      'hint.songs': '"{kw}" - page {p}, {n} results. Tick the songs you want and tap "Download selected"',
      'hint.songs1': '"{kw}" - page {p}, 1 result. Tick it and tap "Download selected"',
      'hint.loaded': '{n} loaded so far', 'hint.noresult': 'Nothing found for "{kw}"',
      'more.load': 'Load more', 'more.end': "That's everything",
      'tracks.pickAll': 'Select all', 'tracks.downloadAll': 'Download album', 'tracks.loading': 'Loading tracks…',
      'tracks.count': '{name} · {singer} · {n} tracks', 'tracks.count1': '{name} · {singer} · 1 track',
      'dl.hint': 'Tap "Save" to hand a finished file to your browser\'s downloads. On a phone each tap stores one file; a whole album is packed into one zip by default.',
      'dl.stop': 'Stop', 'dl.clear': 'Clear finished',
      'save': 'Save', 'saveProgress': 'Save {i}/{n}', 'saveAgain': 'Save again',
      'set.skip': 'Skip VIP songs', 'set.vipNote': '(recommended when not logged in)', 'set.vipNoteWeb': "(the web version can't log in, so this is recommended)",
      'set.lyrics': 'Save lyrics', 'set.cover': 'Embed cover in audio files', 'set.quality': 'Quality',
      'set.zip': 'Pack whole albums into one zip', 'set.zipNote': '(if off, you tap "Save" once per file)',
      'set.lang': '界面语言 / Language', 'lang.auto': 'System',
      'q.auto': 'Auto (320k preferred)', 'q.flac': 'FLAC (lossless)',
      'bar.download': 'Download selected', 'bar.picked': '{n} selected', 'bar.pick': 'Tick the songs to download',
      'tab.search': 'Search', 'tab.downloads': 'Downloads', 'tab.settings': 'Settings',
      'state.queued': 'Queued', 'state.running': 'Downloading', 'state.done': 'Done',
      'state.partial': 'Partly failed', 'state.failed': 'Failed', 'state.stopped': 'Stopped',
      'tasks.empty': 'No downloads yet', 'list.empty': 'Nothing here', 'join': ', ',
      'login.yes': 'Logged in', 'login.no': 'Not logged in',
      'toast.queuedSong': 'Added to downloads: {n} songs', 'toast.queuedSong1': 'Added to downloads: 1 song',
      'toast.queuedAlbum': 'Added to downloads: {n} albums', 'toast.queuedAlbum1': 'Added to downloads: 1 album',
      'toast.none': 'Nothing to download', 'toast.stop': 'Stopped. Unfinished items were not continued', 'toast.saved': "Handed to your browser's downloads",
      'about': 'Web v{v}', 'aboutSite': 'Userscript v{v}', 'untitled': 'Untitled',
      'e.network': 'Network error, please try again later', 'e.timeout': 'The request timed out, please try again', 'e.http': 'Server error ({status})',
      'e.api': 'API error (code={code})', 'e.badReply': 'The API returned something unreadable',
      'e.url': "Couldn't get the download URL: {msg}", 'e.download': 'Download failed: {msg}', 'e.cdn': 'The download link expired',
      'e.empty': 'The download was empty', 'e.incomplete': 'Incomplete download ({size} / {total})',
      'e.vip': 'VIP songs need a logged-in VIP account. The web version can\'t log in: install it as a userscript and log in to y.qq.com',
      'e.vipSite': "This browser's y.qq.com account can't download this VIP song. Log in to an account with access first",
      'e.unlicensed': 'Possibly unlicensed or taken down',
      'e.tracks': "Couldn't load the tracks: {msg}", 'e.emptyAlbum': 'This album has no tracks', 'e.search': 'Search failed: {msg}',
      'e.downgrade': '{want} not available, using {got}',
      'e.format': "Not an MP3 / FLAC file, so the cover can't be written", 'e.flac': 'Unrecognized FLAC file structure', 'e.coverLarge': 'Cover image too large to fit in the tag',
      'note.cover': 'Cover embedded ({size})', 'note.coverSkip': 'File already has a cover', 'note.coverFail': 'No cover fetched, nothing was written',
      'note.noCoverInfo': 'No cover available', 'note.coverError': "Couldn't write the cover: {msg}",
      'note.noLyric': 'This song has no lyrics', 'note.plainLyric': 'Lyrics have no timestamps, saved as plain text', 'note.lyricFail': "Couldn't get the lyrics: {msg}",
      'album.done': '{ok} ok', 'album.failed': '{n} failed', 'album.skipped': '{n} VIP skipped', 'sep': ', ',
      'album.failedList': '. Not downloaded: {names}', 'album.reasons': ' ({msg})', 'album.zip': ', packed into one zip',
      'album.progress': 'Downloading track {i} of {n}',
    },
  };

  const systemLang = () => ((Array.isArray(navigator.languages) && navigator.languages.length ? navigator.languages[0] : navigator.language || 'zh')
    .toLowerCase().startsWith('zh') ? 'zh' : 'en');
  let lang = systemLang();
  const L = (key, args) => String(T[lang][key] ?? T.zh[key] ?? key)
    .replace(/\{(\w+)\}/g, (m, name) => (args && args[name] != null ? args[name] : m));

  // ---------------------------------------------------------------- 小工具
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const esc = (text) => String(text ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // 去掉搜索结果里的 <em> 高亮标签，并把空白（含不断行空格）压成单个普通空格
  const plain = (text) => String(text ?? '').replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim();
  const fmt = {
    time: (sec) => `${String(Math.floor((sec || 0) / 60)).padStart(2, '0')}:${String((sec || 0) % 60).padStart(2, '0')}`,
    size: (n) => (!n ? '-' : n < 1048576 ? `${Math.max(1, Math.round(n / 1024))}KB` : `${(n / 1048576).toFixed(1)}MB`),
  };
  // 显示宽度：中日韩的文字和表情算 2，其余算 1（和 qqmusic.py 的 disp_width 一个意思）
  const WIDE = /[\u1100-\u115F\u2E80-\uA4CF\uAC00-\uD7A3\uF900-\uFAFF\uFE30-\uFE4F\uFF00-\uFF60\uFFE0-\uFFE6\u{1F300}-\u{1FAFF}\u{20000}-\u{3FFFD}]/u;
  const dispWidth = (text) => { let n = 0; for (const c of text) n += WIDE.test(c) ? 2 : 1; return n; };
  // 和 Python 的 str.isprintable() 一个口径：控制字符、格式字符、私有区之类都去掉（空格除外）
  const UNPRINTABLE = /[\p{C}\p{Z}]/u;
  const RESERVED_NAME = /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)/i;

  /** 去掉文件名里的非法字符（替换成全角，保持可读）。手机上一个文件名最多 255 字节，所以比电脑版截得短一些。 */
  function safeFilename(name, maxlen = 80) {
    const bad = { '<': '＜', '>': '＞', ':': '：', '"': '＂', '/': '／', '\\': '＼', '|': '｜', '?': '？', '*': '＊' };
    name = String(name ?? '').replace(/\s+/g, ' ');
    name = Array.from(name).filter((c) => c === ' ' || !UNPRINTABLE.test(c)).map((c) => bad[c] || c).join('');
    name = name.trim().replace(/[. ]+$/, '');
    if (RESERVED_NAME.test(name)) name = '_' + name;
    let chars = Array.from(name);
    while (chars.length && dispWidth(chars.join('')) > maxlen) chars.pop();
    return chars.join('').replace(/[. ]+$/, '') || L('untitled');
  }

  class ApiError extends Error {
    // kind 是出错类别，给程序判断用："network" 网络不通或中途断开、"timeout" 超时、"http" 服务器返回错误状态码、
    // "cdn" 下载链接失效、"api" 接口报错、"aborted" 用户按了停止；没有就是空串
    constructor(message, kind = '') { super(message); this.kind = kind; }
  }
  const checkCode = (code) => { if (code !== undefined && code !== null && Number(code) !== 0) throw new ApiError(L('e.api', { code }), 'api'); };
  const queryString = (params) => Object.keys(params).map((k) => `${k}=${encodeURIComponent(params[k])}`).join('&');

  // ---------------------------------------------------------------- 接口
  // 网页版只能用 JSONP：musicu.fcg 和专辑曲目接口用 <script> 标签加载，回调名登记在 window 上。
  // 用户脚本运行在 QQ 音乐自己的页面里，接口对它返回了跨域许可，直接 fetch（要带上登录身份）。
  let callbackSeq = 0;
  function jsonp(url, param = 'callback') {
    return new Promise((resolve, reject) => {
      const name = `qmcb${++callbackSeq}`;
      const script = document.createElement('script');
      let timer = 0;
      const finish = (fn) => { clearTimeout(timer); delete W[name]; script.remove(); fn(); };
      W[name] = (data) => finish(() => resolve(data));
      script.onerror = () => finish(() => reject(new ApiError(L('e.network'), 'network')));
      script.src = `${url}${url.includes('?') ? '&' : '?'}${param}=${name}`;
      // 挂在 documentElement 下：有的页面会替换 body，挂在 body 上的脚本可能被一起弄丢
      (document.head || document.documentElement).appendChild(script);
      timer = setTimeout(() => finish(() => reject(new ApiError(L('e.timeout'), 'timeout'))), 20000);
    });
  }
  // 超时或断线时重试一次（和 qqmusic.py 的 _request 一样）
  async function retry(fn) {
    try { return await fn(); } catch (e) {
      if (e.kind !== 'network' && e.kind !== 'timeout') throw e;
      await sleep(1000);
      return fn();
    }
  }
  /** 取回一个网址的全部内容（响应头和正文一起计时，免得正文读到一半卡住）。超时或断线时重试一次（和 qqmusic.py 的 _request 一样）；attempts 传 1 就不重试。 */
  async function fetchAll(url, init = {}, timeout = 20000, attempts = 2) {
    for (let attempt = 0; ; attempt++) {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeout);
      try {
        const resp = await fetch(url, Object.assign({}, init, { signal: ctrl.signal }));
        if (!resp.ok) throw new ApiError(L('e.http', { status: resp.status }), 'http');
        return new Uint8Array(await resp.arrayBuffer());
      } catch (e) {
        if (e instanceof ApiError) throw e;
        if (attempt + 1 >= attempts) throw new ApiError(ctrl.signal.aborted ? L('e.timeout') : L('e.network'), ctrl.signal.aborted ? 'timeout' : 'network');
      } finally { clearTimeout(timer); }
      await sleep(1000);
    }
  }
  const decode = (bytes) => new TextDecoder('utf-8').decode(bytes);
  async function fetchJson(url) {
    let text;
    try { text = decode(await fetchAll(url, { credentials: 'include' })); } catch (e) { throw e instanceof ApiError ? e : new ApiError(L('e.network'), 'network'); }
    try { return JSON.parse(text); } catch (e) { throw new ApiError(L('e.badReply'), 'api'); }
  }

  // 从页面的 Cookie 里取 (uin, 鉴权 key)，取不到（HttpOnly）就按匿名算：请求照样会自动带上 Cookie
  function readLogin() {
    if (!ON_SITE) return { uin: '0', key: '' };
    const jar = {};
    for (const part of String(document.cookie || '').split(/;\s*/)) {
      const i = part.indexOf('=');
      if (i > 0) jar[part.slice(0, i)] = part.slice(i + 1);
    }
    // uin 形如 o0123456789：o + 补零到 10 位的 QQ 号，要去掉前缀和前导零
    const uin = String(jar.wxuin || jar.uin || '').replace(/\D/g, '').replace(/^0+/, '');
    return { uin: uin || '0', key: jar.qqmusic_key || jar.wxrefresh_token || '' };
  }
  let login = readLogin();

  /** 调 musicu.fcg，返回 req_1.data。 */
  async function musicu(module, method, param) {
    const body = { comm: { uin: login.uin, format: 'json', ct: 19, cv: 0, authst: login.key }, loginUin: login.uin, req_1: { module, method, param } };
    let obj;
    if (ON_SITE) {
      try { obj = JSON.parse(decode(await fetchAll(MUSICU, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }))); }
      catch (e) { throw e instanceof ApiError ? e : new ApiError(L('e.badReply'), 'api'); }
    } else {
      // vkey 的 param 里 uin 必须是字符串 "0"
      obj = await retry(() => jsonp(`${MUSICU}?data=${encodeURIComponent(JSON.stringify(body))}`));
    }
    const res = (obj && obj.req_1) || {};
    checkCode(res.code !== undefined ? res.code : obj && obj.code);
    return res.data || {};
  }

  function parseSong(item) {
    let singers = Array.isArray(item.singer) ? item.singer : typeof item.singer === 'string' ? [{ name: item.singer }] : [];
    const album = item.album && typeof item.album === 'object' ? item.album : {};
    const info = item.file && typeof item.file === 'object' ? item.file : {};
    return {
      mid: item.songmid || item.mid || '',
      name: plain(item.songname || item.name || item.title),
      singers: singers.filter((s) => s && typeof s === 'object').map((s) => plain(s.name)).filter(Boolean),
      album: plain(album.name || album.title || item.albumname),
      interval: Number(item.interval) || 0,
      sizes: { '128': item.size128 || info.size_128mp3 || 0, '320': item.size320 || info.size_320mp3 || 0, flac: item.sizeflac || info.size_flac || 0 },
      // 原接口的字段叫 payplay，按歌词搜的结果里叫 pay_play
      vip: !!((item.pay || {}).payplay || (item.pay || {}).pay_play),
      album_mid: item.albummid || album.mid || '',
      media_mid: item.strMediaMid || info.media_mid || '',
    };
  }
  const parseAlbum = (item) => ({ mid: item.albummid || '', name: plain(item.name), singer: plain(item.singer), date: String(item.publish_date || '').trim() });
  const songTitle = (song) => [song.singers.join('、'), song.name].filter(Boolean).join(' - ');
  const albumTitle = (album) => [album.singer, album.name].filter(Boolean).join(' - ');

  /** 搜单曲的第 page 页。用户脚本里用原搜索接口（结果和电脑版一样）；网页版用「按歌词搜」再把歌名、歌手命中的排到前面。 */
  async function searchSongs(keyword, page) {
    if (ON_SITE) {
      const query = { g_tk: 5381, uin: login.uin, format: 'json', inCharset: 'utf-8', outCharset: 'utf-8', notice: 0, platform: 'h5',
        needNewCode: 1, w: keyword, zhidaqu: 1, catZhida: 1, t: 0, flag: 1, ie: 'utf-8', sem: 1, aggr: 0,
        perpage: SONG_PULL, n: SONG_PULL, p: page, remoteplace: 'txt.mqq.all' };
      const obj = await fetchJson(`${SEARCH}?${queryString(query)}`);
      checkCode(obj.code);
      let items = ((obj.data || {}).song || {}).list || [];
      if (!items.length && page === 1) {      // 主接口没结果时退回到联想接口
        const fallback = await fetchJson(`${SUGGEST}?${queryString({ key: keyword, format: 'json', inCharset: 'utf-8', outCharset: 'utf-8' })}`);
        items = ((fallback.data || {}).song || {}).itemlist || [];
      }
      return items.filter((it) => it && typeof it === 'object').map(parseSong);
    }
    const data = await musicu('music.search.SearchCgiService', 'DoSearchForQQMusicLite', { query: keyword, search_type: 7, num_per_page: SONG_PULL, page_num: page });
    // 按歌词搜的结果里 name 是不带版本名的歌名，title 才是搜索页上显示的那个（带高亮标签，带「(Live)」「(深情版)」这类版本名）。
    // 电脑版用的是原搜索接口，歌名就是后者：这里也取它，两边显示的、存出来的文件名才一样
    return rankSongs(((data.body || {}).item_song || []).filter((it) => it && typeof it === 'object')
      .map((it) => parseSong(Object.assign({}, it, { songname: plain(it.title) || it.name }))), keyword);
  }
  /** 「按歌词搜」的结果里混着只命中了歌词的歌：歌名、歌手命中的排前面，其余保持原来的先后顺序。 */
  function rankSongs(songs, keyword) {
    const tokens = keyword.toLowerCase().split(/\s+/).filter(Boolean);
    const score = (song) => {
      let n = 0;
      for (const token of tokens) {
        if (song.name.toLowerCase().includes(token)) n += 4;
        else if (song.singers.some((s) => s.toLowerCase().includes(token))) n += 2;
        else if (song.album.toLowerCase().includes(token)) n += 1;
      }
      return n;
    };
    return songs.map((song, i) => ({ song, i, n: score(song) })).sort((a, b) => b.n - a.n || a.i - b.i).map((x) => x.song);
  }
  async function searchAlbums(keyword, page) {
    const data = await musicu('music.search.SearchCgiService', 'DoSearchForQQMusicLite', { query: keyword, search_type: 2, num_per_page: ALBUM_PAGE, page_num: page });
    const seen = new Set(), albums = [];
    for (const item of (data.body || {}).item_album || []) {
      const album = parseAlbum(item);
      if (album.mid && !seen.has(album.mid)) { seen.add(album.mid); albums.push(album); }
    }
    return albums;
  }
  /** 专辑的全部曲目（曲目自带 media_mid，下载时不用再逐首查详情）。 */
  async function albumTracks(albumMid) {
    const tracks = [];
    for (;;) {
      const offset = tracks.length;
      const query = queryString({ albummid: albumMid, song_begin: offset, g_tk: 5381, format: 'json', inCharset: 'utf8', outCharset: 'utf-8',
        notice: 0, platform: 'yqq', needNewCode: 0 });
      const obj = ON_SITE ? await fetchJson(`${ALBUM_INFO}?${query}`) : await retry(() => jsonp(`${ALBUM_INFO}?${query}`, 'jsonpCallback'));
      checkCode(obj.code);
      const data = obj.data || {};
      // 翻页时如果服务端没理会 song_begin（回显的偏移和请求的不一致），宁缺毋滥也不要重复曲目
      if (offset && data.song_begin !== undefined && Number(data.song_begin) !== offset) return tracks;
      const batch = (data.list || []).filter((it) => it && typeof it === 'object').map(parseSong);
      tracks.push(...batch);
      if (!batch.length || tracks.length >= Number(data.total_song_num || 0)) return tracks;
    }
  }
  /** 拼资源文件名要用的 media_mid；查不到时退化用 song.mid。 */
  async function mediaMid(song) {
    if (song.media_mid) return song.media_mid;
    try {
      const data = await musicu('music.pf_song_detail_svr', 'get_song_detail_yqq', { song_mid: song.mid });
      return (((data.track_info || {}).file) || {}).media_mid || song.mid;
    } catch (e) { return song.mid; }
  }
  /** 音质名 -> 按优先级要尝试的音质；auto 优先 320k，拿不到再降到 128k。 */
  function qualityCandidates(quality) {
    const chain = Object.keys(QUALITIES);
    return quality === 'auto' ? ['320', '128'] : chain.slice(chain.indexOf(quality));
  }
  /** 返回 [[音质名, purl], ...] 按优先级排序, [CDN 前缀...]；拿不到时地址列表为空。 */
  async function playUrls(song, quality) {
    const wanted = qualityCandidates(quality), media = await mediaMid(song);
    const names = wanted.map((q) => QUALITIES[q][0] + media + QUALITIES[q][1]);
    const data = await musicu('vkey.GetVkeyServer', 'CgiGetVkey', {
      filename: names, guid: String(Math.floor(1000000000 + Math.random() * 8999999999)), songmid: names.map(() => song.mid),
      songtype: names.map(() => 0), uin: login.uin, loginflag: 1, platform: '20',
    });
    const purls = new Map((data.midurlinfo || []).filter((it) => it && typeof it === 'object').map((it) => [it.filename, String(it.purl || '').trim()]));
    return [
      wanted.map((q, i) => [q, purls.get(names[i])]).filter(([, purl]) => purl),
      (data.sip || []).filter(Boolean).map((sip) => sip.replace(/^http:\/\//, 'https://')),
    ];
  }
  /** 歌词文本（通常是带时间轴的 LRC）；没有歌词时返回空串。 */
  async function lyrics(song) {
    const data = await musicu('music.musichallSong.PlayLyricInfo', 'GetPlayLyricInfo', { songMID: song.mid, crypt: 0, lrc_t: 0, qrc_t: 0, roman_t: 0, trans_t: 0 });
    let text = data.lyric || '';
    try { text = new TextDecoder('utf-8').decode(Uint8Array.from(atob(text.replace(/\s+/g, '')), (c) => c.charCodeAt(0))).replace(/^\uFEFF/, ''); } catch (e) { /* 个别情况下直接就是明文 */ }
    return text.trim();
  }

  const coverUrl = (albumMid, size) => `https://y.gtimg.cn/music/photo_new/T002R${size}x${size}M000${albumMid}.jpg?max_age=2592000`;
  const coverCache = new Map();
  /** 封面图片的字节；同一张专辑只取一次。拿不到返回 null（网页版读不到封面：接口没给它跨域许可）。
   *  封面只是锦上添花，所以有时限：两档尺寸（800、300）加起来最多等 10 秒，第一档最多 8 秒，超时不重试——网络不顺时宁可没有封面，也不能让一首歌卡上一分钟。 */
  async function loadCover(song) {
    if (!ON_SITE) return null;
    if (!coverCache.has(song.album_mid)) {
      const deadline = Date.now() + 10000;
      let image = null;
      for (const [size, limit] of [[800, 8000], [300, 10000]]) {
        const wait = Math.min(limit, deadline - Date.now());
        if (wait < 1000) break;
        try {
          const bytes = await fetchAll(coverUrl(song.album_mid, size), {}, wait, 1);
          image = { bytes, mime: imageMime(bytes) };
          break;
        } catch (e) { /* 这一档取不到就试下一档 */ }
      }
      coverCache.set(song.album_mid, image);
    }
    return coverCache.get(song.album_mid);
  }

  // ---------------------------------------------------------------- 下载
  const CRC_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c >>> 0;
    }
    return table;
  })();
  const crcUpdate = (crc, bytes) => { for (let i = 0; i < bytes.length; i++) crc = CRC_TABLE[(crc ^ bytes[i]) & 0xFF] ^ (crc >>> 8); return crc; };
  const crcOf = (bytes) => (crcUpdate(0xFFFFFFFF, bytes) ^ 0xFFFFFFFF) >>> 0;

  /** 下载一个音频文件，返回 { blob, size, crc }。中途断开时带着已下好的部分接着下（Range），最多重试 2 次。 */
  async function fetchAudio(url, onProgress, signal) {
    const chunks = [];
    let size = 0, crc = 0xFFFFFFFF;
    for (let attempt = 0; ; attempt++) {
      if (attempt) await sleep(1000);
      let error = '';
      try {
        const resp = await fetch(url, { headers: size ? { Range: `bytes=${size}-` } : {}, signal });
        const type = (resp.headers.get('content-type') || '').toLowerCase();
        if (!resp.ok) throw new ApiError(L('e.http', { status: resp.status }), 'http');
        if (type.includes('html') || type.includes('json')) throw new ApiError(L('e.cdn'), 'cdn');
        // 不支持续传的服务器会忽略 Range、回 200 和完整内容，那就从头下
        const resume = size > 0 && resp.status === 206;
        if (!resume) { chunks.length = 0; size = 0; crc = 0xFFFFFFFF; }
        const total = size + (Number(resp.headers.get('content-length')) || 0);
        if (resp.body && typeof resp.body.getReader === 'function') {
          const reader = resp.body.getReader();
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            chunks.push(value); size += value.byteLength; crc = crcUpdate(crc, value);
            if (onProgress) onProgress(size, total);
          }
        } else {
          const bytes = new Uint8Array(await resp.arrayBuffer());
          chunks.push(bytes); size = bytes.byteLength; crc = crcUpdate(crc, bytes);
          if (onProgress) onProgress(size, total);
        }
        if (!size) throw new ApiError(L('e.empty'), 'empty');
        if (total && size < total) error = L('e.incomplete', { size: fmt.size(size), total: fmt.size(total) });
      } catch (e) {
        if (e instanceof ApiError && e.kind !== 'network') throw e;
        if (signal.aborted) throw new ApiError('aborted', 'aborted');
        error = e instanceof ApiError ? e.message : L('e.network');
      }
      if (!error) return { blob: new Blob(chunks), size, crc: (crc ^ 0xFFFFFFFF) >>> 0 };
      if (attempt >= 2) throw new ApiError(error, 'network');
    }
  }

  // ---------------------------------------------------------------- 音频标签（把 qqmusic.py 里纯标准库的写法搬过来）
  const concat = (parts) => {
    const out = new Uint8Array(parts.reduce((n, part) => n + part.length, 0));
    let at = 0;
    for (const part of parts) { out.set(part, at); at += part.length; }
    return out;
  };
  const asciiBytes = (text) => Uint8Array.from(text, (c) => c.charCodeAt(0));
  const ascii = (bytes, start, end) => String.fromCharCode(...bytes.subarray(start, end));
  const u32be = (n) => new Uint8Array([n >>> 24, n >>> 16 & 255, n >>> 8 & 255, n & 255]);
  const u32le = (n) => new Uint8Array([n & 255, n >>> 8 & 255, n >>> 16 & 255, n >>> 24]);
  const syncsafe = (b, i) => (b[i] & 0x7F) << 21 | (b[i + 1] & 0x7F) << 14 | (b[i + 2] & 0x7F) << 7 | b[i + 3] & 0x7F;
  const syncsafeBytes = (n) => new Uint8Array([(n >>> 21) & 0x7F, (n >>> 14) & 0x7F, (n >>> 7) & 0x7F, n & 0x7F]);
  const bytesStart = (bytes, magic) => magic.every((c, i) => bytes[i] === c);
  const headBytes = async (blob, length) => new Uint8Array(await blob.slice(0, length).arrayBuffer());

  function imageMime(bytes) {
    if (bytesStart(bytes, [0x89, 0x50, 0x4E, 0x47])) return 'image/png';
    if (bytesStart(bytes, [0xFF, 0xD8, 0xFF])) return 'image/jpeg';
    if (ascii(bytes, 0, 4) === 'GIF8') return 'image/gif';
    return 'image/jpeg';
  }
  // ID3v2.3 文本编码 1：带 BOM 的 UTF-16LE，中文在各家播放器里都不会乱码
  function textFrame(id, text) {
    const units = [];
    for (let i = 0; i < text.length; i++) units.push(text.charCodeAt(i) & 255, text.charCodeAt(i) >>> 8);
    const payload = concat([new Uint8Array([1, 0xFF, 0xFE]), new Uint8Array(units)]);
    return concat([asciiBytes(id), u32be(payload.length), new Uint8Array([0, 0]), payload]);
  }
  function apicFrame(image) {
    const payload = concat([new Uint8Array([1]), asciiBytes(image.mime), new Uint8Array([0, 3, 0xFF, 0xFE, 0, 0]), image.bytes]);
    return concat([asciiBytes('APIC'), u32be(payload.length), new Uint8Array([0, 0]), payload]);
  }
  /** 文件开头的 ID3v2 标签头：返回 { version, total }；没有标签，或标签带了扩展头 / 反同步时返回 null。 */
  function readId3Header(head) {
    if (ascii(head, 0, 3) !== 'ID3' || (head[3] !== 3 && head[3] !== 4) || head[5] & 0xC0 || head.slice(6, 10).some((c) => c & 0x80)) return null;
    return { version: head[3], total: 10 + syncsafe(head, 6) };
  }
  /** 标签里的帧：{帧ID: 整帧字节}，只认 flags 为 0 的。 */
  function parseFrames(tag, version) {
    const frames = new Map();
    let pos = 10;
    while (pos + 10 <= tag.length) {
      const id = ascii(tag, pos, pos + 4);
      const size = version === 4 ? syncsafe(tag, pos + 4) : ((tag[pos + 4] << 24) >>> 0) + (tag[pos + 5] << 16) + (tag[pos + 6] << 8) + tag[pos + 7];
      if (!/^[A-Z0-9]{4}$/.test(id) || !(size > 0 && size <= tag.length - pos - 10) || tag[pos + 8] || tag[pos + 9]) break;
      frames.set(id, tag.subarray(pos, pos + 10 + size));
      pos += 10 + size;
    }
    return frames;
  }
  /** MP3：重建 ID3v2.3 标签。文件本来就带歌名 / 歌手 / 专辑，原样保留，缺的才补；封面写进 APIC 帧。 */
  function buildId3Tag(old, song, image, track) {
    const keep = old && old.version === 3 ? old.frames : new Map();    // v2.4 的帧可能用 UTF-8 编码，不能原样搬进 v2.3
    const frames = [];
    for (const [id, text] of [['TIT2', song.name], ['TPE1', song.singers.join('、')], ['TALB', song.album]]) frames.push(keep.has(id) ? keep.get(id) : text ? textFrame(id, text) : null);
    for (const [id, raw] of keep) if (!['TIT2', 'TPE1', 'TALB', 'TRCK', 'APIC'].includes(id)) frames.push(raw);
    frames.push(track ? textFrame('TRCK', `${track[0]}/${track[1]}`) : keep.get('TRCK') || null);
    frames.push(apicFrame(image));
    const body = concat(frames.filter(Boolean));
    if (body.length >= 1 << 28) throw new ApiError(L('e.coverLarge'), 'format');
    return concat([asciiBytes('ID3'), new Uint8Array([3, 0, 0]), syncsafeBytes(body.length), body]);
  }
  /** FLAC 的元数据块：返回 { offset: 音频起始位置, blocks: [[类型, 数据], ...] }；结构不对或数据还没读全时返回 null。 */
  function parseFlacBlocks(bytes) {
    if (!bytesStart(bytes, FLAC_MAGIC)) return null;
    const blocks = [];
    let offset = 4;
    for (;;) {
      if (offset + 4 > bytes.length) return null;
      const header = bytes[offset], size = bytes[offset + 1] << 16 | bytes[offset + 2] << 8 | bytes[offset + 3];
      if (offset + 4 + size > bytes.length) return null;
      blocks.push([header & 0x7F, bytes.subarray(offset + 4, offset + 4 + size)]);
      offset += 4 + size;
      if (header & 0x80) return { offset, blocks };
    }
  }
  async function readFlac(blob) {
    if (!bytesStart(await headBytes(blob, 4), FLAC_MAGIC)) return null;
    // 元数据块一般只有几百字节，先读 64 KB，不够再加倍
    for (let size = 65536; size <= 1 << 24; size *= 4) {
      const parsed = parseFlacBlocks(await headBytes(blob, size));
      if (parsed) return parsed;
    }
    return null;
  }
  /** FLAC：重写 VORBIS_COMMENT（歌曲信息）和 PICTURE（封面）两个块，其余块原样保留。 */
  function buildFlacHead(blocks, song, image, track) {
    if (!blocks.length || blocks[0][0] !== 0) throw new ApiError(L('e.flac'), 'format');
    const encoder = new TextEncoder();
    const comments = [['TITLE', song.name], ['ARTIST', song.singers.join('、')], ['ALBUM', song.album]];
    if (track) comments.push(['TRACKNUMBER', String(track[0])], ['TOTALTRACKS', String(track[1])]);
    const vendor = encoder.encode('qqmusic.py');     // 和电脑版写同一个名字，两边存出来的文件一模一样
    const lines = comments.filter(([, value]) => value).map(([key, value]) => encoder.encode(`${key}=${value}`));
    const vorbis = concat([u32le(vendor.length), vendor, u32le(lines.length), ...lines.map((line) => concat([u32le(line.length), line]))]);
    const mimeBytes = asciiBytes(image.mime);
    const picture = concat([new Uint8Array([0, 0, 0, 3]), u32be(mimeBytes.length), mimeBytes, new Uint8Array(20), u32be(image.bytes.length), image.bytes]);
    const kept = blocks.filter(([type]) => type !== 4 && type !== 6).concat([[4, vorbis], [6, picture]]);
    const parts = [new Uint8Array(FLAC_MAGIC)];
    kept.forEach(([type, data], i) => {
      parts.push(new Uint8Array([(i === kept.length - 1 ? 0x80 : 0) | type, data.length >> 16 & 255, data.length >> 8 & 255, data.length & 255]), data);
    });
    return concat(parts);
  }
  /** 把封面写进音频文件，顺带补齐歌曲信息，返回新的 Blob。track 为 [序号, 总数]。 */
  async function tagAudio(blob, song, image, track) {
    const first = await headBytes(blob, 10);
    if (bytesStart(first, FLAC_MAGIC)) {
      const parsed = await readFlac(blob);
      if (!parsed) throw new ApiError(L('e.flac'), 'format');
      return new Blob([buildFlacHead(parsed.blocks, song, image, track), blob.slice(parsed.offset)]);
    }
    const isMp3 = ascii(first, 0, 3) === 'ID3' || (first[0] === 0xFF && (first[1] & 0xE0) === 0xE0);
    if (!isMp3) throw new ApiError(L('e.format'), 'format');
    let header = ascii(first, 0, 3) === 'ID3' ? readId3Header(first) : null;
    if (header && header.total > blob.size) header = null;      // 标签说自己有这么长、文件却没那么长：当作没有标签
    const old = header ? { version: header.version, frames: parseFrames(await headBytes(blob, header.total), header.version) } : null;
    return new Blob([buildId3Tag(old, song, image, track), blob.slice(header ? header.total : 0)]);
  }
  async function hasEmbeddedCover(blob) {
    const first = await headBytes(blob, 10);
    if (bytesStart(first, FLAC_MAGIC)) { const parsed = await readFlac(blob); return !!parsed && parsed.blocks.some(([type]) => type === 6); }
    let header = ascii(first, 0, 3) === 'ID3' ? readId3Header(first) : null;
    if (header && header.total > blob.size) header = null;
    return !!header && parseFrames(await headBytes(blob, header.total), header.version).has('APIC');
  }

  // ---------------------------------------------------------------- zip（只打包不压缩：音频本来就压过了，这样又快又省内存）
  async function makeZip(entries) {
    const now = new Date();
    const time = now.getHours() << 11 | now.getMinutes() << 5 | now.getSeconds() >> 1;
    const date = (now.getFullYear() - 1980) << 9 | (now.getMonth() + 1) << 5 | now.getDate();
    const encoder = new TextEncoder();
    const parts = [], directory = [];
    let offset = 0;
    for (const entry of entries) {
      // 音频的 CRC 在下载时就顺手算好了（entry.crc），不用为了打包再把整个文件读一遍
      const crc = entry.crc === undefined ? crcOf(new Uint8Array(await entry.blob.arrayBuffer())) : entry.crc;
      const name = encoder.encode(entry.name), size = entry.blob.size;
      const local = new Uint8Array(30 + name.length), h = new DataView(local.buffer);
      h.setUint32(0, 0x04034B50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true);   // 0x0800：文件名是 UTF-8（中文名才不会乱码）
      h.setUint16(10, time, true); h.setUint16(12, date, true); h.setUint32(14, crc, true); h.setUint32(18, size, true); h.setUint32(22, size, true);
      h.setUint16(26, name.length, true); local.set(name, 30);
      parts.push(local, entry.blob);
      const central = new Uint8Array(46 + name.length), c = new DataView(central.buffer);
      c.setUint32(0, 0x02014B50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true);
      c.setUint16(12, time, true); c.setUint16(14, date, true); c.setUint32(16, crc, true); c.setUint32(20, size, true); c.setUint32(24, size, true);
      c.setUint16(28, name.length, true); c.setUint32(42, offset, true); central.set(name, 46);
      directory.push(central);
      offset += local.length + size;
    }
    const directorySize = directory.reduce((n, part) => n + part.length, 0);
    const end = new Uint8Array(22), e = new DataView(end.buffer);
    e.setUint32(0, 0x06054B50, true); e.setUint16(8, entries.length, true); e.setUint16(10, entries.length, true);
    e.setUint32(12, directorySize, true); e.setUint32(16, offset, true);
    return new Blob([...parts, ...directory, end], { type: 'application/zip' });
  }

  // ---------------------------------------------------------------- 设置
  // collapsed：在 QQ 音乐的页面上默认只留一个悬浮按钮，点开才是完整界面（不然一打开 QQ 音乐就被盖住了）
  const DEFAULTS = { skip_vip: false, lyrics: false, cover: false, quality: 'auto', lang: 'auto', zip: true, collapsed: true };
  const store = {
    async get(key) {
      if (gmStore) {
        try { const value = await gmStore.get(key); if (value !== undefined) return value; } catch (e) { /* 管理器没给这个权限，退回到 localStorage */ }
      }
      try { const raw = localStorage.getItem(STORE_KEY + key); return raw === null ? null : JSON.parse(raw); } catch (e) { return null; }
    },
    async set(key, value) {
      if (gmStore) {
        try { await gmStore.set(key, value); return; } catch (e) { /* 同上 */ }
      }
      try { localStorage.setItem(STORE_KEY + key, JSON.stringify(value)); } catch (e) { /* 存不了就只是这次不记住 */ }
    },
  };
  function cleanSettings(saved) {
    const settings = Object.assign({}, DEFAULTS);
    if (!saved || typeof saved !== 'object') saved = {};
    for (const key of ['skip_vip', 'lyrics', 'cover', 'zip', 'collapsed']) if (typeof saved[key] === 'boolean') settings[key] = saved[key];
    if (saved.quality === 'auto' || QUALITIES[saved.quality]) settings.quality = saved.quality;
    if (['auto', 'zh', 'en'].includes(saved.lang)) settings.lang = saved.lang;
    if (!ON_SITE) settings.collapsed = false;       // 网页版没有「收起」一说：一打开就是完整界面（没有存过设置时也一样）
    return settings;
  }

  // ---------------------------------------------------------------- 界面
  let host = null, root = null;
  const $ = (id) => root.getElementById(id);      // 界面都在 Shadow DOM 里，要在这个根下面按 id 找
  const state = {
    settings: cleanSettings(null), view: 'search',
    album: null, trackItems: [], trackPicked: new Set(),            // 当前打开的专辑和它的曲目
    hint: { key: 'hint.start', args: null, error: false },          // 搜索框下面那行说明
    tasks: [],
  };
  const search = { kind: 'song', text: '', seq: 0, page: 0, done: false, items: [], pages: new Map(), seen: new Set(), nextApi: 1, picked: new Set() };
  const queue = [];
  let running = false, stopRequested = false, taskSeq = 0;

  const CSS = `
  :host { position: fixed; inset: 0; z-index: 2147483647; display: block; color-scheme: light; }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  .app { display: flex; flex-direction: column; height: 100%; max-width: 560px; margin: 0 auto; position: relative; visibility: visible; opacity: 1;
         background: #f5f6f7; color: #222; font: 15px/1.4 system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; letter-spacing: normal;
         text-align: left; white-space: normal; cursor: auto; -webkit-user-select: auto; user-select: auto; -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  .hidden { display: none !important; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; margin: 0; cursor: pointer; }
  h1, p, ul { margin: 0; padding: 0; }
  ul { list-style: none; }
  input[type=checkbox] { appearance: none; -webkit-appearance: none; width: 22px; height: 22px; margin: 0; flex: none; font: inherit;
    border: 1.5px solid #c5c9cf; border-radius: 50%; background: #fff no-repeat center / 14px; }
  input[type=checkbox]:checked { border-color: #31c27c; background-color: #31c27c;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M3.5 8.5l3 3 6-7' fill='none' stroke='%23fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E"); }

  .topbar { display: flex; align-items: center; gap: 8px; padding: 10px 12px; background: #31c27c; color: #fff; }
  .topbar h1 { flex: 1; min-width: 0; font-size: 17px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .topbar .back, .topbar .collapse { flex: none; width: 32px; height: 32px; border-radius: 50%; font-size: 26px; line-height: 30px; }
  .topbar .back { margin-left: -6px; }
  .topbar .collapse { margin-right: -4px; font-size: 22px; }
  .chip { padding: 2px 8px; border-radius: 999px; font-size: 12px; background: rgba(255,255,255,.22); white-space: nowrap; }
  .chip.on { background: #fff; color: #28a86a; }

  main { flex: 1; overflow-y: auto; -webkit-overflow-scrolling: touch; overscroll-behavior: contain; }
  .view { padding: 10px 12px calc(16px + env(safe-area-inset-bottom)); }

  .searchbar { display: flex; gap: 8px; }
  .searchbar input { flex: 1; min-width: 0; height: 40px; padding: 0 12px; border: 0; border-radius: 20px; background: #fff;
    font: 16px/1 system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; color: inherit; outline: none; }   /* 16px：iOS 的网页引擎见到字号不到 16px 的输入框，一获得焦点就把整个页面放大 */
  .searchbar button { height: 40px; padding: 0 18px; border-radius: 20px; background: #fff; color: #28a86a; font-weight: 600; }
  .searchbar button:disabled { color: #8a8f99; }
  .segmented { display: flex; margin: 10px 0 2px; background: #e6e8ea; border-radius: 10px; padding: 3px; }
  .segmented button { flex: 1; height: 32px; border-radius: 8px; color: #8a8f99; }
  .segmented button.on { background: #fff; color: #222; font-weight: 600; }
  .hint { margin: 10px 2px 4px; color: #8a8f99; font-size: 13px; }
  .hint.error { color: #d93025; }

  .list { margin: 4px 0 0; background: #fff; border-radius: 12px; overflow: hidden; }
  .item { border-bottom: 1px solid #ececec; }
  .item:last-child { border-bottom: 0; }
  .item label, .item .row { display: flex; align-items: center; gap: 10px; min-height: 60px; padding: 8px 12px; }
  .item .text { flex: 1; min-width: 0; }
  .item .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .item .sub { margin-top: 2px; color: #8a8f99; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .item .meta { flex: none; text-align: right; color: #8a8f99; font-size: 12px; line-height: 1.5; }
  .item .arrow { flex: none; color: #8a8f99; font-size: 22px; }
  .tag { display: inline-block; margin-left: 6px; padding: 0 5px; border: 1px solid #e08700; border-radius: 4px; color: #e08700; font-size: 10px; line-height: 15px; vertical-align: 1px; }
  .empty { padding: 36px 12px; text-align: center; color: #8a8f99; }
  .more { display: block; width: 100%; height: 42px; margin-top: 10px; border-radius: 12px; background: #fff; color: #28a86a; }
  .more:disabled { color: #8a8f99; }

  .tracks-head { display: flex; align-items: center; gap: 10px; margin: 4px 0 8px; }
  .tracks-head .t { flex: 1; min-width: 0; font-size: 13px; line-height: 1.35; color: #8a8f99; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }   /* 英文按钮更宽：标题最多两行，不至于只剩「周杰…」 */
  .btn { height: 34px; padding: 0 14px; border-radius: 17px; background: #fff; color: #28a86a; font-weight: 600; }
  .btn.ghost { color: #8a8f99; }
  .btn:disabled { color: #8a8f99; opacity: .45; }
  .row-actions { display: flex; gap: 8px; margin: 8px 0 0; }

  .task { padding: 10px 12px; }
  .task .top { display: flex; align-items: baseline; gap: 8px; }
  .task .name { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .task .state { flex: none; font-size: 12px; color: #8a8f99; }
  .task .state.ok { color: #28a86a; }
  .task .state.bad { color: #d93025; }
  .task .msg { margin-top: 2px; color: #8a8f99; font-size: 12px; word-break: break-all; }
  .bar { height: 4px; margin-top: 6px; border-radius: 2px; background: #ececec; overflow: hidden; }
  .bar i { display: block; height: 100%; width: 0; background: #31c27c; transition: width .2s; }

  .setting { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 50px; padding: 8px 12px; background: #fff; border-bottom: 1px solid #ececec; }
  .setting:last-of-type { border-bottom: 0; }
  .setting > span { flex: 1; min-width: 0; }
  .setting select { height: 34px; max-width: 58%; padding: 0 8px; border: 1px solid #ececec; border-radius: 8px; background: #fff; font: inherit; color: inherit; }
  .setting .small { display: block; color: #8a8f99; font-size: 12px; }
  .about { margin-top: 16px; color: #8a8f99; font-size: 12px; text-align: center; }

  .actionbar { display: flex; align-items: center; gap: 12px; padding: 8px 12px; background: #fff; border-top: 1px solid #ececec; }
  .actionbar span { flex: 1; color: #8a8f99; font-size: 13px; }
  .actionbar .primary { height: 38px; padding: 0 20px; border-radius: 19px; background: #31c27c; color: #fff; font-weight: 600; white-space: nowrap; }
  .actionbar .primary:disabled { background: #e6e8ea; color: #8a8f99; }
  .tabs { display: flex; padding-bottom: env(safe-area-inset-bottom); background: #fff; border-top: 1px solid #ececec; }
  .tabs button { position: relative; flex: 1; height: 52px; color: #8a8f99; }
  .tabs button.on { color: #28a86a; font-weight: 600; }
  .badge { position: absolute; top: 6px; left: 50%; margin-left: 8px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 9px; background: #d93025; color: #fff; font-size: 11px; line-height: 18px; }

  .toast { position: absolute; left: 50%; bottom: 110px; max-width: 86vw; transform: translateX(-50%); padding: 10px 16px; border-radius: 10px;
           background: rgba(30,30,30,.9); color: #fff; font-size: 14px; white-space: pre-wrap; z-index: 9; }
  .fab { position: absolute; right: 16px; bottom: calc(24px + env(safe-area-inset-bottom)); width: 56px; height: 56px; border-radius: 50%;
         background: #31c27c; color: #fff; font-size: 26px; line-height: 56px; text-align: center; box-shadow: 0 4px 12px rgba(0,0,0,.25); pointer-events: auto; }
  :host(.collapsed) { pointer-events: none; }
  :host(.collapsed) .app { display: none; }
  `;

  const HTML = `
  <div class="app">
    <header class="topbar">
      <button id="back" class="back hidden" data-i18n-aria="aria.back">‹</button>
      <h1 id="title"></h1>
      <span id="login" class="chip hidden"></span>
      <button id="collapse" class="collapse hidden" data-i18n-aria="aria.collapse">—</button>
    </header>
    <main>
      <section id="view-search" class="view">
        <form id="search-form" class="searchbar" autocomplete="off">
          <input id="kw" type="search" data-i18n-ph="ph.search" autocomplete="off" enterkeyhint="search" autocapitalize="off" autocorrect="off" spellcheck="false">
          <button id="go" type="submit" data-i18n="search.go"></button>
        </form>
        <div class="segmented">
          <button type="button" data-kind="song" class="on" data-i18n="kind.song"></button>
          <button type="button" data-kind="album" data-i18n="kind.album"></button>
        </div>
        <p id="hint" class="hint"></p>
        <ul id="results" class="list hidden"></ul>
        <button id="more" class="more hidden"></button>
      </section>
      <section id="view-tracks" class="view hidden">
        <div class="tracks-head">
          <div id="tracks-title" class="t"></div>
          <button id="pick-all" class="btn ghost" data-i18n="tracks.pickAll"></button>
          <button id="download-album" class="btn" data-i18n="tracks.downloadAll"></button>
        </div>
        <ul id="tracks" class="list"></ul>
      </section>
      <section id="view-downloads" class="view hidden">
        <p id="dl-hint" class="hint"></p>
        <div class="row-actions" style="margin: 0 0 4px">
          <button id="stop" class="btn ghost" data-i18n="dl.stop"></button>
          <button id="clear" class="btn ghost" data-i18n="dl.clear"></button>
        </div>
        <ul id="tasks" class="list"></ul>
      </section>
      <section id="view-settings" class="view hidden">
        <label class="setting"><span><span data-i18n="set.skip"></span><small id="vip-note" class="small"></small></span><input type="checkbox" id="opt-skip"></label>
        <label class="setting"><span data-i18n="set.lyrics"></span><input type="checkbox" id="opt-lyrics"></label>
        <label class="setting" id="row-cover"><span data-i18n="set.cover"></span><input type="checkbox" id="opt-cover"></label>
        <label class="setting"><span data-i18n="set.quality"></span>
          <select id="opt-quality">
            <option value="auto" data-i18n="q.auto"></option>
            <option value="128">128k</option>
            <option value="320">320k</option>
            <option value="flac" data-i18n="q.flac"></option>
          </select>
        </label>
        <label class="setting" id="row-zip"><span><span data-i18n="set.zip"></span><small id="zip-note" class="small"></small></span><input type="checkbox" id="opt-zip"></label>
        <label class="setting"><span data-i18n="set.lang"></span>
          <select id="opt-lang">
            <option value="auto" data-i18n="lang.auto"></option>
            <option value="zh">简体中文</option>
            <option value="en">English</option>
          </select>
        </label>
        <div id="about" class="about"></div>
      </section>
    </main>
    <div id="actionbar" class="actionbar hidden"><span id="picked"></span><button id="download" class="primary" data-i18n="bar.download"></button></div>
    <nav class="tabs">
      <button data-view="search" class="on" data-i18n="tab.search"></button>
      <button data-view="downloads" data-i18n="tab.downloads"></button>
      <button data-view="settings" data-i18n="tab.settings"></button>
    </nav>
    <div id="toast" class="toast hidden"></div>
  </div>
  <button id="fab" class="fab hidden" data-i18n-aria="aria.open">↓</button>`;

  function buildUi() {
    host = document.createElement('div');
    host.id = HOST_ID;
    root = host.attachShadow({ mode: 'closed' });
    root.innerHTML = `<style>${CSS}</style>${HTML}`;
    (document.body || document.documentElement).appendChild(host);
    // QQ 音乐自己的脚本会重画页面：界面元素要是被弄掉了，再挂回去
    new MutationObserver(() => { if (!host.isConnected) (document.body || document.documentElement).appendChild(host); })
      .observe(document.documentElement, { childList: true });
  }

  let toastTimer = 0;
  function toast(text, long) {
    const el = $('toast');
    el.textContent = text;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), long ? 5000 : 2200);
  }

  // ---- 搜索结果 / 专辑曲目 ----
  function row(item, kind, picked) {
    const li = document.createElement('li');
    li.className = 'item';
    li.dataset.mid = item.mid;
    if (kind === 'album') {
      li.innerHTML = `<div class="row"><div class="text"><div class="name">${esc(item.name)}</div>
        <div class="sub">${esc(item.singer)}${item.date ? ' · ' + esc(item.date) : ''}</div></div><span class="arrow">›</span></div>`;
      li.querySelector('.row').onclick = () => openAlbum(item);
      return li;
    }
    const sizes = item.sizes, q = state.settings.quality;
    const size = sizes[q === 'auto' ? '320' : q] || sizes[q === 'auto' ? '128' : '320'] || sizes['128'];
    li.innerHTML = `<label><input type="checkbox"><div class="text"><div class="name">${esc(item.name)}${item.vip ? '<span class="tag">VIP</span>' : ''}</div>
      <div class="sub">${esc(item.singers.join(L('join')))}${item.album ? ' · ' + esc(item.album) : ''}</div></div>
      <div class="meta"><div>${fmt.time(item.interval)}</div><div>${fmt.size(size)}</div></div></label>`;
    const box = li.querySelector('input');
    box.onchange = () => { if (box.checked) picked.add(item.mid); else picked.delete(item.mid); updateBar(); };
    box.checked = picked.has(item.mid);
    return li;
  }
  function renderList(listEl, items, kind, picked, emptyText) {
    listEl.innerHTML = items.length ? '' : `<li class="empty">${esc(emptyText || L('list.empty'))}</li>`;
    for (const item of items) listEl.appendChild(row(item, kind, picked));
    listEl.classList.toggle('hidden', !items.length && !emptyText);
  }
  const currentItems = () => (state.view === 'tracks' ? state.trackItems : search.items);
  const currentPicked = () => (state.view === 'tracks' ? state.trackPicked : search.picked);
  function renderResults() { renderList($('results'), search.items, search.kind, search.picked); }
  function renderTracks() { renderList($('tracks'), state.trackItems, 'song', state.trackPicked); }
  function setHint(key, args, error) { state.hint = { key, args: args || null, error: !!error }; renderHint(); }
  function renderHint() { $('hint').textContent = L(state.hint.key, state.hint.args); $('hint').classList.toggle('error', state.hint.error); }
  function showTracksTitle() {
    const album = state.album, n = state.trackItems.length;
    $('tracks-title').textContent = n ? L(n === 1 ? 'tracks.count1' : 'tracks.count', { name: album.name, singer: album.singer, n }) : `${album.name} · ${album.singer}`;
  }
  function setBusy(busy) {
    $('go').disabled = busy;
    $('more').disabled = busy || search.done;
  }

  /** 取一页搜索结果并显示。第 1 页重新开始，之后的页往后追加。 */
  async function loadPage(number) {
    const seq = ++search.seq, kind = search.kind, text = search.text;
    setBusy(true);
    if (number === 1) setHint('hint.searching');
    try {
      let batch;
      if (kind === 'album') {
        if (!search.pages.has(number)) search.pages.set(number, await searchAlbums(text, number));
        if (seq !== search.seq) return;
        batch = search.pages.get(number);
        search.done = search.done || !batch.length;
        search.items = number === 1 ? batch : search.items.concat(batch);
      } else {
        batch = await fillSongs(number, seq);
        if (seq !== search.seq) return;
      }
      search.page = number;
      if (number === 1) search.picked.clear();
      renderResults();
      if (!batch.length) setHint(number === 1 ? 'hint.noresult' : 'hint.loaded', { kw: text, n: search.items.length }, number === 1);
      else if (number === 1) setHint(kind === 'album' ? (batch.length === 1 ? 'hint.albums1' : 'hint.albums') : (batch.length === 1 ? 'hint.songs1' : 'hint.songs'), { kw: text, p: number, n: batch.length });
      else setHint('hint.loaded', { n: search.items.length });
    } catch (e) {
      if (seq !== search.seq) return;
      if (number === 1) { search.items = []; search.picked.clear(); renderResults(); }
      setHint('e.search', { msg: e.message }, true);
    }
    $('results').classList.toggle('hidden', !search.items.length);
    $('more').classList.toggle('hidden', !search.items.length);
    $('more').disabled = search.done;
    $('more').textContent = search.done ? L('more.end') : L('more.load');
    setBusy(false);
    updateBar();
  }
  /** 歌曲的结果是一条连续的流：不够一页就接着向接口要（勾了「无视 VIP」时 VIP 歌曲不显示，一页可能要凑几批）。返回这一页的条目。 */
  async function fillSongs(number, seq) {
    const need = number * SONG_PULL;
    for (let pulls = 0; search.items.length < need && !search.done && pulls < 8; pulls++) {
      const batch = await searchSongs(search.text, search.nextApi);
      if (seq !== search.seq) return [];
      search.nextApi += 1;
      if (!batch.length) search.done = true;
      for (const song of batch) {
        if (song.mid && !search.seen.has(song.mid) && !(state.settings.skip_vip && song.vip)) { search.seen.add(song.mid); search.items.push(song); }
      }
    }
    return search.items.slice((number - 1) * SONG_PULL, number * SONG_PULL);
  }
  function startSearch(text) {
    Object.assign(search, { text, seq: search.seq + 1, page: 0, done: false, items: [], pages: new Map(), seen: new Set(), nextApi: 1 });
    search.picked.clear();
    renderResults();
    loadPage(1);
  }
  async function openAlbum(album) {
    state.album = album;
    state.trackItems = []; state.trackPicked.clear();
    showTracksTitle();
    renderList($('tracks'), [], 'song', state.trackPicked, L('tracks.loading'));
    showView('tracks');
    // 网页版里让浏览器的返回键能退回搜索结果（本地用 file:// 打开时浏览器不让改历史，那就只用界面上的返回按钮）
    if (!ON_SITE) { try { history.pushState({ qmdlTracks: true }, ''); } catch (e) { /* 忽略 */ } }
    try {
      const items = await albumTracks(album.mid);
      if (state.album !== album) return;
      state.trackItems = items;
      renderTracks();
      showTracksTitle();
    } catch (e) {
      if (state.album === album) renderList($('tracks'), [], 'song', state.trackPicked, L('e.tracks', { msg: e.message }));
    }
    updateBar();
  }
  function leaveAlbum() {
    if (state.view !== 'tracks') return;
    state.album = null; state.trackItems = []; state.trackPicked.clear();
    showView('search');
    updateBar();
  }

  // ---- 下载 ----
  function updateBar() {
    const n = currentPicked().size;
    $('picked').textContent = n ? L('bar.picked', { n }) : L('bar.pick');
    $('download').disabled = !n;
    // 专辑列表没有勾选框（点开看曲目再选），所以那一屏不显示这栏
    $('actionbar').classList.toggle('hidden', !(state.view === 'tracks' || (state.view === 'search' && search.kind !== 'album')));
  }
  function enqueue(kind, items) {
    if (!items.length) return toast(L('toast.none'));
    for (const item of items) {
      const task = { id: ++taskSeq, kind, item, title: kind === 'album' ? albumTitle(item) : songTitle(item), state: 'queued', message: '',
        done: 0, total: 0, files: [], saved: 0, ctrl: null, el: null };
      state.tasks.push(task);
      queue.push(task);
    }
    const one = items.length === 1;
    toast(L(kind === 'album' ? (one ? 'toast.queuedAlbum1' : 'toast.queuedAlbum') : (one ? 'toast.queuedSong1' : 'toast.queuedSong'), { n: items.length }));
    renderTasks();
    runQueue();
  }
  /** 下载队列：一个接一个地下，免得同时占着太多内存。 */
  async function runQueue() {
    if (running) return;
    running = true;
    while (queue.length) {
      const task = queue.shift();
      if (stopRequested) { task.state = 'stopped'; continue; }
      task.state = 'running';
      task.ctrl = new AbortController();
      renderTasks();
      try {
        if (task.kind === 'album') await runAlbum(task);
        else { await fetchSong(task.item, task, null); task.state = 'done'; }
      } catch (e) {
        task.state = e instanceof ApiError && e.kind === 'aborted' ? 'stopped' : 'failed';
        if (task.state === 'failed') task.message = (e && e.message) || String(e);
      }
      task.done = 0; task.total = 0;
      task.ctrl = null;
    }
    running = false;
    stopRequested = false;
    renderTasks();
  }
  // 进度和说明文字直接改已有的那一行，不重画整个列表（用户可能正要点「保存」）
  const progress = (task, done, total) => {
    task.done = done; task.total = total;
    if (task.el) task.el.querySelector('.bar i').style.width = (total ? Math.min(100, Math.floor(done * 100 / total)) : 0) + '%';
  };
  const setMessage = (task, text) => { task.message = text; if (task.el) task.el.querySelector('.msg').textContent = text; };
  /** 下一首歌：取地址 → 下载 →（按设置）写封面、取歌词。文件放进 task.files；拿不到就抛错。track 为 [序号, 总数]。 */
  async function fetchSong(song, task, track) {
    let candidates, sips;
    try { [candidates, sips] = await playUrls(song, state.settings.quality); } catch (e) { throw new ApiError(L('e.url', { msg: e.message })); }
    if (!candidates.length) throw new ApiError(L(song.vip ? (ON_SITE ? 'e.vipSite' : 'e.vip') : 'e.unlicensed'));
    // auto 模式本来就允许降级，只在明确指定了音质时提示
    const wanted = state.settings.quality;
    if (wanted !== 'auto' && candidates[0][0] !== wanted) setMessage(task, L('e.downgrade', { want: QUALITIES[wanted][2], got: QUALITIES[candidates[0][0]][2] }));
    // 接口偶尔会给出 CDN 上并不存在的文件，所以某一档下载失败时继续试下一档
    // 封面和音频同时取（封面有时限，见 loadCover）：网络不顺时谁慢谁先等着，不耽误另一个
    const cover = ON_SITE && state.settings.cover && song.album_mid ? loadCover(song) : null;
    let audio = null, quality = '', last = null;
    outer: for (const [name, purl] of candidates) {
      for (const sip of sips.concat(CDN_FALLBACK)) {
        try {
          audio = await fetchAudio(purl.startsWith('http') ? purl : sip + purl, (done, total) => progress(task, done, total), task.ctrl.signal);
          quality = name;
          break outer;
        } catch (e) { last = e; }
      }
    }
    if (!audio) throw new ApiError(L('e.download', { msg: (last && last.message) || '' }));
    const notes = [];
    let blob = audio.blob;
    if (state.settings.cover) {
      const image = cover ? await cover : null;
      if (!song.album_mid) notes.push(L('note.noCoverInfo'));
      else if (!image) notes.push(L('note.coverFail'));
      else if (await hasEmbeddedCover(blob)) notes.push(L('note.coverSkip'));
      else {
        try { blob = await tagAudio(blob, song, image, track); notes.push(L('note.cover', { size: fmt.size(image.bytes.length) })); } catch (e) { notes.push(L('note.coverError', { msg: e.message })); }
      }
    }
    const stem = safeFilename(track ? `${String(track[0]).padStart(2, '0')}. ${songTitle(song)}` : songTitle(song));
    // 下载时顺手算的 CRC 只对原始音频有效；写进封面以后文件变了，要打包时重新算（crc 留空）
    task.files.push({ name: stem + QUALITIES[quality][1], blob, crc: blob === audio.blob ? audio.crc : undefined });
    if (state.settings.lyrics) {
      try {
        const text = await lyrics(song);
        if (!text) notes.push(L('note.noLyric'));
        else {
          // 有时间轴的存成 .lrc；只有纯文本的存成 .txt。带 BOM、换行用 \n，和电脑版存出来的一样
          const timed = LRC_TIMESTAMP.test(text);
          task.files.push({ name: stem + (timed ? '.lrc' : '.txt'), blob: new Blob(['\uFEFF' + text.replace(/\r\n/g, '\n')], { type: 'text/plain;charset=utf-8' }) });
          if (!timed) notes.push(L('note.plainLyric'));
        }
      } catch (e) { notes.push(L('note.lyricFail', { msg: e.message })); }
    }
    setMessage(task, [`${QUALITIES[quality][2]} · ${fmt.size(audio.size)}`, ...notes].join(' · '));
  }
  /** 整张专辑：曲目按序号命名。某一首失败不影响后面的；按设置把整张打包成一个 zip。 */
  async function runAlbum(task) {
    const tracks = await albumTracks(task.item.mid);
    if (!tracks.length) throw new ApiError(L('e.emptyAlbum'));
    const skipped = state.settings.skip_vip ? tracks.filter((song) => song.vip).length : 0;
    const wanted = tracks.map((song, index) => [song, index]).filter(([song]) => !(state.settings.skip_vip && song.vip));
    const failed = [], reasons = new Set();
    let ok = 0;
    for (const [song, index] of wanted) {
      if (stopRequested) break;
      setMessage(task, L('album.progress', { i: ok + failed.length + 1, n: wanted.length }));
      try { await fetchSong(song, task, [index + 1, tracks.length]); ok += 1; } catch (e) {
        if (e instanceof ApiError && e.kind === 'aborted') break;
        failed.push(songTitle(song));
        reasons.add((e && e.message) || String(e));
      }
    }
    task.state = stopRequested ? 'stopped' : failed.length ? (ok ? 'partial' : 'failed') : 'done';
    const summary = [L('album.done', { ok })];
    if (failed.length) summary.push(L('album.failed', { n: failed.length }));
    if (skipped) summary.push(L('album.skipped', { n: skipped }));
    let message = summary.join(L('sep'));
    if (failed.length) message += L('album.failedList', { names: failed.slice(0, 5).join(L('join')) + (failed.length > 5 ? ' …' : '') });
    if (reasons.size) message += L('album.reasons', { msg: [...reasons].slice(0, 2).join('; ') });
    if (state.settings.zip && task.files.length) {
      const folder = safeFilename(albumTitle(task.item));
      task.files = [{ name: `${folder}.zip`, blob: await makeZip(task.files.map((file) => ({ name: `${folder}/${file.name}`, blob: file.blob, crc: file.crc }))) }];
      message += L('album.zip');
    }
    setMessage(task, message);
  }
  function taskRow(task) {
    const li = document.createElement('li');
    li.className = 'item task';
    const bad = task.state === 'failed' || task.state === 'partial';
    const n = task.files.length;
    // 一次点击浏览器只肯存一个文件（iPhone 上尤其如此），所以按「第几个 / 共几个」一个个存
    const label = !n ? '' : task.saved >= n ? L('saveAgain') : n === 1 ? L('save') : L('saveProgress', { i: task.saved + 1, n });
    li.innerHTML = `<div class="top"><div class="name">${esc(task.title)}</div>
      <span class="state ${bad ? 'bad' : task.state === 'done' ? 'ok' : ''}">${esc(L('state.' + task.state))}</span></div>
      <div class="msg"></div>${task.state === 'running' ? '<div class="bar"><i></i></div>' : ''}
      ${n ? '<div class="row-actions"><button class="btn save"></button></div>' : ''}`;
    li.querySelector('.msg').textContent = task.message;
    if (n) {
      const button = li.querySelector('.save');
      button.textContent = label;
      button.onclick = () => saveNext(task);
    }
    task.el = li;
    if (task.state === 'running') progress(task, task.done, task.total);
    return li;
  }
  function renderTasks() {
    const list = $('tasks');
    list.innerHTML = state.tasks.length ? '' : `<li class="empty">${esc(L('tasks.empty'))}</li>`;
    for (const task of state.tasks) list.appendChild(taskRow(task));
    $('stop').disabled = !state.tasks.some((task) => task.state === 'queued' || task.state === 'running');
    $('clear').disabled = !state.tasks.some((task) => task.state !== 'queued' && task.state !== 'running');
  }
  function saveNext(task) {
    const file = task.files[task.saved % task.files.length];
    const url = URL.createObjectURL(file.blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = file.name;
    root.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);   // 手机上下载要过一会儿才开始，太早收回地址会存不下来
    task.saved += 1;
    toast(L('toast.saved'));
    task.el.replaceWith(taskRow(task));
  }

  // ---- 语言、视图、设置 ----
  function renderLogin() {
    $('login').classList.toggle('hidden', !ON_SITE);
    if (!ON_SITE) return;
    login = readLogin();
    $('login').textContent = L(login.key ? 'login.yes' : 'login.no');
    $('login').classList.toggle('on', !!login.key);
  }
  function applyLang() {
    if (!ON_SITE) document.title = L('title.app');
    for (const el of root.querySelectorAll('[data-i18n]')) el.textContent = L(el.dataset.i18n);
    for (const el of root.querySelectorAll('[data-i18n-ph]')) el.placeholder = L(el.dataset.i18nPh);
    for (const el of root.querySelectorAll('[data-i18n-aria]')) el.setAttribute('aria-label', L(el.dataset.i18nAria));
    $('dl-hint').textContent = L('dl.hint');
    $('zip-note').textContent = L('set.zipNote');
    $('vip-note').textContent = L(ON_SITE ? 'set.vipNote' : 'set.vipNoteWeb');
    $('about').textContent = L(ON_SITE ? 'aboutSite' : 'about', { v: VERSION });
    $('collapse').classList.toggle('hidden', !ON_SITE);
    $('row-cover').classList.toggle('hidden', !ON_SITE);
    renderLogin();
    showTitle();
    renderHint();     // 文案都是按当前语言现取的，换了语言把界面重画一遍即可
    renderResults();
    renderTracks();
    renderTasks();
    updateBar();
  }
  function showTitle() { $('title').textContent = L('title.' + (state.view === 'tracks' ? 'tracks' : state.view)); }
  function showView(name) {
    state.view = name;
    for (const view of ['search', 'tracks', 'downloads', 'settings']) $('view-' + view).classList.toggle('hidden', view !== name);
    root.querySelectorAll('.tabs button').forEach((button) => button.classList.toggle('on', button.dataset.view === name || (name === 'tracks' && button.dataset.view === 'search')));
    $('back').classList.toggle('hidden', name !== 'tracks');
    // 离开曲目页时把浏览历史也对齐，免得返回键要多按一次（QQ 音乐自己的页面会管浏览历史，在它里面不动这个）
    if (name !== 'tracks' && !ON_SITE && history.state && history.state.qmdlTracks) history.back();
    showTitle();
    updateBar();      // 「下载选中」那一栏只在搜索和曲目页显示：换了页面要跟着显隐
  }
  function applySettings() {
    const s = state.settings;
    $('opt-skip').checked = s.skip_vip;
    $('opt-lyrics').checked = s.lyrics;
    $('opt-cover').checked = s.cover;
    $('opt-zip').checked = s.zip;
    $('opt-quality').value = s.quality;
    $('opt-lang').value = s.lang;
    host.classList.toggle('collapsed', s.collapsed);
    $('fab').classList.toggle('hidden', !s.collapsed);
    lang = s.lang === 'auto' ? systemLang() : s.lang;
    if (!ON_SITE) document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  }
  function saveSettings() {
    store.set('settings', state.settings);
    applySettings();
    applyLang();     // 音质、语言变了之后列表要重画（文件大小、歌手分隔符跟着变），这一步里已经重画了
  }

  function bindEvents() {
    $('search-form').onsubmit = (event) => {
      event.preventDefault();
      $('kw').blur();                                // 提交后把键盘收起来，好看到结果
      const text = $('kw').value.trim();
      if (text) startSearch(text);
    };
    root.querySelectorAll('.segmented button').forEach((button) => {
      button.onclick = () => {
        if (button.dataset.kind === search.kind) return;
        search.kind = button.dataset.kind;
        root.querySelectorAll('.segmented button').forEach((other) => other.classList.toggle('on', other === button));
        const text = $('kw').value.trim();
        if (text) startSearch(text); else { search.items = []; search.picked.clear(); renderResults(); setHint(ON_SITE ? 'hint.startSite' : 'hint.start'); }
        $('results').classList.toggle('hidden', !search.items.length);
        $('more').classList.toggle('hidden', !search.items.length);
        updateBar();
      };
    });
    $('more').onclick = () => loadPage(search.page + 1);
    $('download').onclick = () => enqueue('song', currentItems().filter((item) => currentPicked().has(item.mid)));
    $('pick-all').onclick = () => {
      const all = state.trackPicked.size === state.trackItems.length;
      state.trackPicked.clear();
      if (!all) for (const item of state.trackItems) state.trackPicked.add(item.mid);
      renderTracks();
      updateBar();
    };
    $('download-album').onclick = () => enqueue('album', [state.album]);
    $('back').onclick = () => {
      if (!ON_SITE && history.state && history.state.qmdlTracks) history.back(); else leaveAlbum();
    };
    if (!ON_SITE) window.addEventListener('popstate', leaveAlbum);
    $('stop').onclick = () => { stopRequested = true; const current = state.tasks.find((task) => task.state === 'running'); if (current) current.ctrl.abort(); toast(L('toast.stop')); };
    $('clear').onclick = () => { state.tasks = state.tasks.filter((task) => ['queued', 'running'].includes(task.state)); renderTasks(); };
    root.querySelectorAll('.tabs button').forEach((button) => { button.onclick = () => showView(button.dataset.view); });
    $('opt-skip').onchange = (event) => {
      state.settings.skip_vip = event.target.checked;
      saveSettings();
      const text = $('kw').value.trim();
      if (text && search.items.length) startSearch(text);     // 这个开关决定搜索结果里有没有 VIP
    };
    $('opt-lyrics').onchange = (event) => { state.settings.lyrics = event.target.checked; saveSettings(); };
    $('opt-cover').onchange = (event) => { state.settings.cover = event.target.checked; saveSettings(); };
    $('opt-zip').onchange = (event) => { state.settings.zip = event.target.checked; saveSettings(); };
    $('opt-quality').onchange = (event) => { state.settings.quality = event.target.value; saveSettings(); };
    $('opt-lang').onchange = (event) => { state.settings.lang = event.target.value; saveSettings(); };
    $('collapse').onclick = () => setCollapsed(true);
    $('fab').onclick = () => setCollapsed(false);
    document.addEventListener('visibilitychange', renderLogin);
    // 还有下了没保存的文件时，关掉或刷新页面要提醒一下（浏览器关掉后内存里的文件就没了；手机上多半不触发，桌面浏览器才有）
    window.addEventListener('beforeunload', (event) => {
      if (!state.tasks.some((task) => task.files.length && task.saved < task.files.length)) return;
      event.preventDefault();
      event.returnValue = '';
    });
  }
  function setCollapsed(collapsed) {
    state.settings.collapsed = ON_SITE && collapsed;
    store.set('settings', state.settings);
    applySettings();
  }

  async function main() {
    state.settings = cleanSettings(await store.get('settings'));
    lang = state.settings.lang === 'auto' ? systemLang() : state.settings.lang;
    buildUi();
    bindEvents();
    applySettings();
    applyLang();
    setHint(ON_SITE ? 'hint.startSite' : 'hint.start');
    setBusy(false);
    updateBar();
  }

  if (!document.getElementById(HOST_ID)) main().catch((e) => console.error('[QQ音乐下载] 启动失败:', e));
})();
