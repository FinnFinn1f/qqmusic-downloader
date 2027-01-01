# QQ Music Downloader (combined desktop edition also supports NetEase Cloud Music)

[简体中文](README.md) | **English**

A small Python tool that searches QQ Music for songs or albums and downloads them by number, with optional lyrics saving and cover-art embedding. It comes as a desktop GUI (`qqmusic_gui.pyw`), a command-line tool (`qqmusic.py`), an Android app, an iOS app, and a web version that needs no installation (it also works as a userscript).

The repo also contains a **combined desktop edition** (`musicdownloader_gui.pyw` / `musicdownloader.py`): one search box searches QQ Music and NetEase Cloud Music together, every result is labeled with its platform, and each platform keeps its own login Cookie. It reuses the same `qqmusic.py` and is desktop-only; this page covers the QQ-Music-only tools (including the Android / iOS / web versions) — see [Combined desktop edition](#combined-desktop-edition-qq-music-and-netease-cloud-music) below and [MUSICDOWNLOADER.md](MUSICDOWNLOADER.md) (Chinese) for the combined edition.

- **Zero dependencies**: Python standard library only, nothing to `pip install`
- **Single songs or whole albums**
- **Lyrics and cover art** on demand; covers are written straight into the audio file
- Quality selection, paging, skipping files you already have, and resuming interrupted downloads from where they stopped
- **Desktop GUI**: double-click `qqmusic_gui.pyw` to open a window, no command line needed
- **Combined desktop edition**: `musicdownloader_gui.pyw` / `musicdownloader.py`, one search box for QQ Music and NetEase Cloud Music with every result labeled by platform — see [Combined desktop edition](#combined-desktop-edition-qq-music-and-netease-cloud-music)
- **Android app**: one `.apk` to install on your phone; files land in the phone's `Download/qqmusic` folder — see [Android app](#android-app)
- **iOS app**: the same interface and logic as the Android app. There is a download in Releases, but you sign it with your own Apple ID before installing — see [iOS app](#ios-app)
- **Web version / userscript**: just open a web page, on a phone or a computer — nothing to install, no signing; installed as a userscript it can also use the account logged in to your browser — see [Web version and userscript](#web-version-and-userscript)
- **Chinese / English UI**: follows your system language by default (Chinese on a Chinese system, English elsewhere), and you can switch any time in the desktop GUI, the Android app, the iOS app and the web version

> For personal study and sampling only — please support the artists. VIP songs require the login Cookie of your own account, and whether they can be downloaded depends on that account's privileges.

## Requirements

Python 3.8 or newer (Windows / macOS / Linux). On Windows, double-clicking `qqmusic.py` starts the interactive mode.

The GUI uses Python's built-in tkinter. The official Windows / macOS installers include it; some Linux distributions ship it as a separate package (Debian / Ubuntu: `sudo apt install python3-tk`).

## Desktop GUI

Don't want to deal with the command line? Just double-click `qqmusic_gui.pyw` (on Windows this opens no console window; `python qqmusic_gui.pyw` works too).

- Type a keyword and press Enter to search, pick **Songs** or **Albums**, and page through results with **Previous / Next**
- **Double-click a row** to download it; or select several rows (hold `Ctrl` / `Shift`, `Ctrl+A` for all) and click **Download selected**. **Download this page** is there too
- The switches at the top map one-to-one onto the command-line options: skip VIP songs (`-s`), save lyrics (`-l`), embed cover art (`-c`), audio quality (`-q`), output folder (`-o`)
- Searching and downloading run in the background, so you can keep searching and adding to the queue while it downloads. The download queue and log sit below, and the button in the bottom-right corner opens the output folder
- **Stop** lets the current item finish and cancels the ones still waiting
- The login Cookie is read from `cookie.txt` next to the script, same as on the command line; the title bar shows "Logged in" when one is loaded
- The **Language** dropdown (System / 简体中文 / English) switches the interface language right away and remembers it in `qqmusic_gui.json` next to the script

Keep `qqmusic_gui.pyw` in the same folder as `qqmusic.py`. You can pass command-line options at startup to pre-fill them, e.g. `python qqmusic_gui.pyw 晴天 -s -o D:\Music` runs that search with those options right away (`-n` / `-f` / `-p` only make sense on the command line and are ignored); `--lang zh` / `--lang en` picks the interface language.

## Combined desktop edition (QQ Music and NetEase Cloud Music)

The repo also has a desktop edition that puts both platforms together: one search box searches QQ Music and NetEase Cloud Music at the same time, the result table gets an extra **Platform** column, versions of the same song on both platforms sit next to each other, and you pick which one to download. Each platform uses its own login Cookie (`qq_cookie.txt` / `netease_cookie.txt`; the old shared `cookie.txt` is still read automatically).

- Starting it: double-click `musicdownloader_gui.pyw` (on Windows `启动.bat` works too), or run `python musicdownloader.py`. Options are the same as `qqmusic.py`, plus `--platform qq` / `--platform netease` to search only one platform
- The QQ Music half reuses the `qqmusic.py` above; the NetEase half lives in `netease.py`. Keep `musicdownloader.py`, the GUI file and both backends in the same folder
- Desktop only — there is no matching Android / iOS / web version, and the QQ-Music-only tools above stay as they are

Full usage, Cookie setup for both platforms and troubleshooting are in [MUSICDOWNLOADER.md](MUSICDOWNLOADER.md) (Chinese).

## Android app

Rather skip the computer altogether? Install the Android app on your phone. Requires **Android 10 or newer**.

### Installing

1. Download `qqmusic-downloader-<version>.apk` from [Releases](https://github.com/FinnFinn1f/qqmusic-downloader/releases)
2. Open it on your phone (tap it in the browser once it has downloaded, or copy it over from your computer) and allow "install unknown apps" when asked
3. Open the app. It asks for the network permission only — no storage permission, no ads, no analytics

### Using it

- Three tabs at the bottom: **Search** / **Downloads** / **Settings**
- Type a keyword to search for songs or albums, tick what you want and tap **Download selected**. Tap an album to see its tracks and pick from them, or tap **Download album** to get the whole thing
- The Downloads tab shows each item's progress, with **Stop** (finishes the current item, cancels everything still queued) and **Clear finished**
- The settings mirror the command-line options: skip VIP songs (`-s`), save lyrics (`-l`), embed cover art (`-c`), audio quality (`-q`)
- **Language** switches between 简体中文 and English; "System" (the default) follows the phone's language, and the app's name under its icon follows the phone's language too
- Files are saved to the phone's **`Download/qqmusic`** folder, with one subfolder per album. File names, lyrics and covers follow the same rules as on desktop
- To download VIP songs, paste the login Cookie of your own account in Settings, just as on desktop. It is kept only in the app's private storage and removed when the app is uninstalled; it is never uploaded anywhere

### Differences from the desktop version

- The download queue lives in memory only: if the system kills the app, re-add whatever didn't finish (files that completed are still in the Download folder)
- So keep the app in the foreground when downloading a lot. Downloads may be interrupted once the app goes to the background or the screen locks
- There is no interactive command-line mode, no number arguments like `-n`, and no "open output folder" button. Everything else is there

### Building it yourself

The Android app packs the very same `qqmusic.py` with [Chaquopy](https://chaquo.com/chaquopy/), so the search, download and tagging logic is fully shared — only the interface is different, a mobile web page. The project lives in the `android/` folder:

```bash
cd android
./gradlew assembleRelease          # on Windows: gradlew.bat assembleRelease
# output: android/app/build/outputs/apk/release/app-release.apk
```

You need JDK 17 and the Android SDK (set the `ANDROID_HOME` environment variable, or put `sdk.dir` in `android/local.properties`). Without a signing configuration the build falls back to the debug key, which is fine for your own device but not for distribution; to sign properly, fill in `storeFile` / `storePassword` / `keyAlias` / `keyPassword` in `android/keystore.properties` (never commit that file or the key itself). `qqmusic.py` is copied in from the repository root by the build; nothing else from the repository ends up in the APK.

## iOS app

The same interface and features as the Android app: the same mobile page, the same Python backend, and the very same `qqmusic.py` for searching, downloading and tagging. Requires **iOS 15 or newer**.

> This build has **only been tested in the iOS Simulator, never on a real iPhone**. The simulator tests also run on GitHub's servers, which are in the US where QQ Music's API refuses the connection, so they are run against a local stand-in for QQ Music's API (the whole search → download → save flow is exercised; the songs just come from the stand-in). The real search and download code is the same file the desktop and Android versions use. If something goes wrong on a real device, please open an issue.

### Installing

iOS doesn't let you install a file the way Android does: apps must be signed with an Apple account, and there is no developer certificate here. So `qqmusic-downloader-ios-v<version>.ipa` in [Releases](https://github.com/FinnFinn1f/qqmusic-downloader/releases) **is only ad-hoc signed and can't be installed as is**. Re-sign it with your own Apple ID using any of these tools first:

| Tool | Roughly how | Computer needed? |
| --- | --- | --- |
| [i4 Tools (爱思助手)](https://www.i4.cn/) | Use its "IPA signing" feature with your Apple ID to sign the `.ipa`, then install the signed copy on the phone | Yes (Windows / Mac) |
| [Sideloadly](https://sideloadly.io/) | Connect the phone, drop the `.ipa` in, enter your Apple ID, click Start | Yes (Windows / Mac) |
| [AltStore](https://altstore.io/) | Install AltStore on the phone first, then open the `.ipa` with it | To install; after that it re-signs apps by itself while the phone and computer share a Wi-Fi network |

- Apps signed with an ordinary (free) Apple ID **expire after 7 days**. Just sign again when that happens — the app and its data stay where they are. With a paid developer account (US$99 a year) one signing lasts a year
- One free account can have at most 3 apps signed this way installed at a time
- After the first signed install, trust the developer under Settings › General › VPN & Device Management before the app will open
- For each tool's exact steps, and what it needs in the way of iTunes, refer to the tool's own instructions

### Using it

Same as the Android app, with two differences:

- Files are saved to **Files › On My iPhone › QQ Music Downloader › qqmusic** (the app is called "QQ音乐下载" on Chinese-language phones), with one subfolder per album, and you can play them straight from the Files app
- Once the app goes to the background or the screen locks, iOS only gives it about half a minute to finish the item in hand, then suspends it and the download stops; it carries on when you come back. If iOS kills the app altogether, re-add whatever didn't finish (completed files are still there)

### Building it yourself

You need a Mac with Xcode 16 or newer (it comes with the iOS Simulator). Neither the Python runtime nor the app icon is stored in this repo; `ios/Scripts/prepare.sh` gets them ready before the build:

```bash
sh ios/Scripts/prepare.sh                      # download the Python runtime and XcodeGen, copy the sources and the page, fetch the CA bundle, draw the icon
cd ios
.build/tools/xcodegen/bin/xcodegen generate    # turn project.yml into QQMusicDownloader.xcodeproj
open QQMusicDownloader.xcodeproj               # pick your development team, then run it on a phone or the simulator
```

To drive it once in the simulator yourself (the same thing GitHub Actions runs): start the API stand-in with `python3 ios/Scripts/mock_api.py`, then run the tests with its address:

```bash
TEST_RUNNER_MOCK_API=http://127.0.0.1:8765 xcodebuild test -project ios/QQMusicDownloader.xcodeproj \
  -scheme QQMusicDownloader -destination 'platform=iOS Simulator,name=iPhone 16'
```

Or just run `sh ios/Scripts/test.sh`, which does all of that plus booting the simulator, collecting screenshots and logs, and checking the downloaded files. When the real QQ Music can be reached (say, from a network in mainland China), the tests download one real song as well.

The package in Releases is built with `sh ios/Scripts/build-ipa.sh` (run it after generating the project as above; the result lands in `ios/dist/` and is likewise only ad-hoc signed).

The project is generated from `ios/project.yml` by [XcodeGen](https://github.com/yonaskolb/XcodeGen), so the `.xcodeproj` isn't in the repo. Python is the iOS build of CPython that [BeeWare packages](https://github.com/beeware/Python-Apple-support), the same major version as the command-line tool; the OpenSSL it comes with can't see the system's certificates on iOS, so the app ships a copy of the Mozilla CA bundle (from [certifi](https://github.com/certifi/python-certifi), MPL 2.0).

## Web version and userscript

If you'd rather not install Python or sign the iOS app, there is also a web version: open one page in a browser — on a phone (iPhone included) or a computer — and it just works, with nothing to install, no signing, and nothing that expires. The interface is the Android app's, and the search, download and tagging logic is a JavaScript port of `qqmusic.py`, so the files it saves are **byte-for-byte identical** to the desktop version's.

Both are the same file, `docs/qqmusic-downloader.user.js` (the `docs/` folder is what GitHub Pages publishes):

| | Web version | Userscript |
| --- | --- | --- |
| How | Just open <https://finnfinn1f.github.io/qqmusic-downloader/> | Install it in your browser's userscript manager; on [y.qq.com](https://y.qq.com/) a "↓" button appears in the bottom-right corner of the page |
| Search | Uses the endpoints that don't check the caller (a lyric search) and re-ranks the results, so they differ slightly from the desktop version | QQ Music's own search endpoint, same results as the desktop version |
| VIP songs | Not available (the web version can't log in) | Depends on whether the y.qq.com account logged in to this browser has the privilege |
| Cover art embedded in files | Not available (the cover images aren't readable from other sites) | Yes |
| Lyrics, quality, albums packed into a zip, skipping VIP, Chinese / English | All there | All there |

### Using the web version

Just open <https://finnfinn1f.github.io/qqmusic-downloader/>. On a phone, use the browser's "Add to Home Screen" and open it like an app from then on. The web version can't log in, so it's best to turn on "Skip VIP songs" in Settings.

### Installing the userscript

Using Safari on an iPhone as the example (free, no signing, doesn't expire):

1. Install the free [Userscripts](https://apps.apple.com/app/id1463298887) app from the App Store (needs iOS 15.1 or later) and open it once; it sets up a folder for scripts by itself
2. Go to Settings › Safari › Extensions, turn Userscripts on and allow it on y.qq.com
3. Open <https://finnfinn1f.github.io/qqmusic-downloader/qqmusic-downloader.user.js> in Safari, tap the "aA" button at the left of the address bar (the puzzle-piece icon on iPad), choose Userscripts, and an installation prompt appears — tap it to install
4. Open [y.qq.com](https://y.qq.com/) and tap the "↓" button in the bottom-right corner of the page (it starts collapsed to just that button; tap "Hide" to fold it back)

On a computer it's the same with a manager such as Tampermonkey or Violentmonkey: install the manager, open the URL from step 3 and click "Install". When the script is updated, open that URL again and install it once more.

### Differences from the desktop version

- Finished files are handed to the browser's downloads: tap "Save" on a task and the browser stores one file (on an iPhone it goes to the Downloads folder, visible in the Files app). A phone only stores one file per tap, so each tap of "Save" stores one, and the button reads "Save 1 of 2" and so on
- A whole album is packed into one zip by default (you can turn this off in Settings); the files inside are the same as what the desktop version saves one by one
- The userscript uses the y.qq.com login already in your browser, so there's no Cookie to paste. The interface has a "Logged in / Not logged in" indicator; it only sees cookies that page scripts can read, so "Not logged in" doesn't necessarily mean you aren't — go by whether the download succeeds
- Searching, getting file URLs, downloading and tagging all happen in the browser; files never pass through any other server, and settings are stored only in this browser

> Both forms were tested in a desktop browser on a PC: the web version end to end against the real endpoints, and the userscript on the real y.qq.com page while not logged in. **Downloading VIP songs with a logged-in account, and behaviour on a real iPhone, have not been tested** — if something goes wrong, please open an issue. The web page and the script URL are hosted on GitHub Pages, which isn't always reachable directly from mainland China.

## Quick start

On the command line (or just use the desktop GUI above). The prompts follow your system language — this is what you get on an English system (it's Chinese on a Chinese system; to force one, add `--lang zh` or `--lang en`):

```bash
python qqmusic.py
```

Then follow the prompts:

```
Enter a song / artist / album keyword (Enter or q to quit): 晴天

"晴天" - page 1:
#     Song                  Artist       Album              Time  Size    Notes
1     晴天                  周杰伦       叶惠美             04:29 4.1MB   VIP
4     晴天 (女声独唱版)     梅菜扣肉肉   晴天 (独唱版)      04:28 4.1MB
...

Numbers to download (e.g. 1 / 1,3-5 / all)  n=next page  b=previous page  Enter=new search  q=quit: 4
```

Song titles, artists and albums are shown exactly as QQ Music returns them, so they're mostly Chinese. `VIP` marks songs that need a logged-in VIP account.

| At the number prompt, type | Effect |
| --- | --- |
| `5` | Download #5 |
| `1,3-5` | Download #1, 3, 4 and 5 (commas, spaces or `、` all work as separators) |
| `all` | Download everything on the current page |
| `n` / `b` | Next / previous page |
| Just press Enter | Search for something else |
| `q` | Quit |

## Command line

```bash
python qqmusic.py [keyword] [options]
```

| Option | Description |
| --- | --- |
| `keyword` | Search keyword; separate several words with spaces. Leave it out for interactive mode |
| `-n, --numbers` | Download these numbers right away (e.g. `1`, `1,3-5`, `all`) without asking |
| `-f, --first` | Same as `-n 1`: download the first result |
| `-p, --page` | Page of search results, default `1`. With `-s`, this is the page number after VIP songs are filtered out |
| `-q, --quality` | Audio quality: `auto` (default) / `128` / `320` / `flac` |
| `-o, --output` | Output folder, default `./downloads` |
| `-l, --lyrics` | Also save the lyrics |
| `-c, --cover` | Write the cover into the audio file (MP3 / FLAC) |
| `-a, --album` | Search for and download whole albums |
| `-s, --skip-vip` | Skip VIP songs: hide them from the results (extra pages are fetched to fill the list back up to 20) and skip them when downloading albums |
| `--cookie` / `--cookie-file` | Login Cookie, see below |
| `--lang` | Interface language: `auto` (default, follows the system) / `zh` Chinese / `en` English |

Examples:

```bash
python qqmusic.py 晴天                     # search, then pick numbers by hand
python qqmusic.py 晴天 -f                  # download the first result
python qqmusic.py 晴天 -n 1,3-5            # download results 1, 3, 4 and 5
python qqmusic.py 晴天 -f -s               # skip VIP songs, download the first one that works
python qqmusic.py 晴天 -l -c               # save lyrics and embed the cover
python qqmusic.py 晴天 -q 320 -o D:\Music  # choose quality and output folder
```

Exit codes: `0` everything succeeded, `1` some download failed, `2` invalid arguments (such as a bad number). Handy for batch scripts.

## Downloading whole albums

Either way works:

```bash
python qqmusic.py -a 叶惠美            # search albums with -a
python qqmusic.py album 叶惠美          # or prefix the keyword with "album " (专辑 also works)
```

In interactive mode you can use the `album ` prefix as well. After using `-a`, add the `song ` (or `歌曲 `) prefix to search for songs again.

```bash
python qqmusic.py -a 叶惠美 -f          # download the first album found
python qqmusic.py -a 周杰伦 -p 2        # page 2 of 周杰伦's albums
```

Once you've chosen an album, its track list is shown first (`VIP` marks tracks that need a logged-in account). Each track is then downloaded into a subfolder named "artist - album", with files named by track number. With `-c` every track gets the cover embedded, plus its track number ("n of m").

```
downloads/
└── 周杰伦 - 叶惠美/
    ├── 01. 周杰伦 - 以父之名.mp3
    ├── 01. 周杰伦 - 以父之名.lrc
    ├── 02. 周杰伦 - 懦夫.mp3
    └── ...
```

## Lyrics and cover art

Just add `-l` / `-c`. The two are independent of each other and work for single songs and albums alike.

| Content | Description |
| --- | --- |
| `artist - song.lrc` | `-l`: time-synced lyrics that players can load directly |
| `artist - song.txt` | `-l`: when the API only provides plain lyrics without timestamps, saved as txt |
| Cover | `-c`: written straight into the audio file so players display it; no separate image file is created |

About what gets written into the file:

- QQ Music's audio already carries the title and artist (and usually the album); these are **left as they are**. A missing album is filled in from what the tool looked up
- When downloading an album, track numbers are added too, so players show the tracks in order
- MP3 is written as ID3v2.3 (UTF-16 with BOM), so Chinese displays correctly on Windows and in every player; FLAC gets a standard PICTURE block
- Tags are written to a temporary file first and then swapped in, so a failure part-way can't corrupt the downloaded audio
- If the file already has a cover it's left alone: no re-downloading, no duplicate tags

Lyrics are saved as UTF-8 with BOM, so Windows players won't garble the Chinese.

## Audio quality

| Value | Description |
| --- | --- |
| `auto` (default) | Prefers 320k MP3, silently falls back to 128k |
| `128` / `320` | 128k / 320k MP3; falls back automatically (with a notice) when unavailable |
| `flac` | Lossless FLAC — nearly always needs a VIP account; falls back to 320k, then 128k, with a notice |

If the link for one quality turns out to be dead, the next one is tried automatically instead of failing.

## Skipping VIP songs

Without a VIP account, add `-s` (`--skip-vip`) and you won't have to hunt through songs you can't download:

```bash
python qqmusic.py -s                 # interactive mode: VIP songs are hidden
python qqmusic.py 晴天 -f -s         # download the first one that can be downloaded
python qqmusic.py -a 周杰伦 -s       # when downloading an album, skip the VIP tracks and get the rest
```

- **Searching**: VIP songs are hidden from the list, and the note under the list says how many were skipped on that page. Numbers refer to the filtered list.
- **Every page is still filled to 20 songs**: when a page comes up short, the tool fetches several more pages in parallel to fill it (about 2 seconds for the hottest keywords in our tests). You never get a half-empty list, and it doesn't mistake this for "no more results" either. Numbers and paging (`n` / `b` / `-p`) all follow the filtered pages.
- Pages already fetched are kept, so flipping back and forth doesn't request them again.
- For popular artists the top results are mostly VIP, so with `-s` the list fills up with covers, live versions, demos and the like — in whatever order the API returns them.
- **Downloading albums**: VIP tracks are skipped outright instead of being tried one by one and failing; the summary ends with ", N VIP skipped" (`跳过 N 首 VIP` in Chinese). File names keep the album's original numbering, so skipped tracks leave gaps.
- If the whole album is VIP, nothing is downloaded and you get an explanation.
- Skipped tracks don't count as failures; the exit code is still `0`.
- Album search results don't carry a VIP flag, so `-s` never filters albums out; it only skips VIP tracks when downloading.

`-s` also applies when you're logged in to a VIP account (Cookie configured): whenever it's set, VIP songs are skipped.

## VIP songs and the Cookie

Without logging in you can only download songs that are **not** marked `VIP`. To download VIP songs you need your own VIP account:

1. Log in to [y.qq.com](https://y.qq.com) in a browser
2. Press `F12` to open the developer tools, switch to **Network**, and reload the page
3. Open any request to `y.qq.com` / `u.y.qq.com`, find `Cookie:` under **Request Headers**, and copy the whole value
4. Save it as `cookie.txt` next to the script (loaded automatically), or pass `--cookie-file path` / `--cookie "..."`

At startup, `Login Cookie loaded (uin=...)` (in Chinese: `已加载登录 Cookie（uin=...）`) means it's working.

> The Cookie is equivalent to your account's login credentials: don't give it to anyone or commit it to a repository. It expires; once it does, the tool automatically treats you as logged out and you simply copy a fresh one.

## Where files go and how they're named

| Content | Path |
| --- | --- |
| Single song | `downloads/artist - song.mp3` |
| Album | `downloads/artist - album/01. artist - song.mp3` |

- Characters that are illegal in file names (`\ / : * ? " < > |`) are replaced with their full-width equivalents
- If the target file already exists it's skipped, so after an interruption just run it again
- Downloads are written to a `.part` temporary file first and renamed once complete, so you never end up with half an audio file
- If the connection drops mid-download, the part already downloaded is kept and the download resumes from there (up to 2 retries), so a brief network blip no longer costs you the whole file

## FAQ

**Double-clicking `qqmusic_gui.pyw` does nothing**
Run `python qqmusic_gui.pyw` from a terminal to see the error. It's usually because `.pyw` isn't associated with Python (`pythonw.exe`); if it says tkinter is missing, see Requirements.

**How do I add covers to files I downloaded earlier?**
Run the same search again with `-c`. Existing audio files are skipped and only the cover is written; same for lyrics with `-l`.

**No download URL: VIP songs need the Cookie of a logged-in VIP account** (`拿不到下载地址：VIP 歌曲需要登录……` on a Chinese system)
The song is marked `VIP` and you have no Cookie configured, or your Cookie has expired. See "VIP songs and the Cookie" above; add `-s` if you'd rather not see such songs at all.

**No download URL: possibly unlicensed or taken down** (`拿不到下载地址：可能无版权或已下架`)
There's no audio available for this song on QQ Music any more; try another version.

**Download failed: HTTP 403 … / Download interrupted** (`下载失败` / `下载中断`)
Usually an expired link or an unstable network. An interrupted download resumes automatically from where it stopped and only fails after 3 attempts in a row; try a different network then — completed files are skipped. A 403 usually means the link expired; run it again to get a fresh one.

**No results / the search API returns an error**
Try another keyword. If every keyword fails, QQ Music has most likely changed its API and the script needs updating.

## API endpoints (for maintainers)

The tool relies on the following QQ Music web endpoints. They change often, so if something stops working one day, start here:

| Purpose | Endpoint |
| --- | --- |
| Song search | `c.y.qq.com/soso/fcgi-bin/search_for_qq_cp` (at most 30 per page) |
| Album search | `u.y.qq.com/cgi-bin/musicu.fcg` → `music.search.SearchCgiService` / `DoSearchForQQMusicLite`, `search_type=2` |
| Album tracks | `c.y.qq.com/v8/fcg-bin/fcg_v8_album_info_cp.fcg?albummid=` |
| Song details (media_mid) | `music.pf_song_detail_svr` / `get_song_detail_yqq` |
| Play URLs | `vkey.GetVkeyServer` / `CgiGetVkey` |
| Lyrics | `music.musichallSong.PlayLyricInfo` / `GetPlayLyricInfo` (`lyric` field, base64-decoded) |
| Cover art | `y.gtimg.cn/music/photo_new/T002R800x800M000{albummid}.jpg` |

## Disclaimer

This tool is for study and research only. Do not use downloaded content commercially or redistribute it. Copyright of all audio, lyrics and images belongs to Tencent Music and the respective rights holders.

## License

The code is open source under the [MIT license](LICENSE). The license covers only this tool's code, not any audio, lyrics or images downloaded with it.
