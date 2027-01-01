# QQ音乐搜索下载小工具（桌面合并版另支持网易云音乐）

**简体中文** | [English](README.en.md)

一个 Python 小工具：搜索歌曲或专辑，选个序号就能下载，可选保存歌词、把封面写进音频文件。带图形界面（`qqmusic_gui.pyw`）和命令行（`qqmusic.py`）两种用法，另有一个能直接装到手机上的安卓版、一个 iOS 版，还有一个不用安装的网页版（也能装成用户脚本）。

仓库里还有一个**桌面合并版**（`musicdownloader_gui.pyw` / `musicdownloader.py`）：一个搜索框同时搜索 QQ音乐 和 网易云音乐，结果标明平台，两个平台各用各的登录 Cookie。它直接复用同一份 `qqmusic.py`，只有电脑版；本页讲的是 QQ音乐 单平台的用法（含安卓 / iOS / 网页版），合并版见[桌面合并版](#桌面合并版qq音乐--网易云音乐)一节和 [MUSICDOWNLOADER.md](MUSICDOWNLOADER.md)。

- **零依赖**：只用 Python 标准库，不用 `pip install` 任何东西
- **单曲 / 整张专辑**都可以下
- **歌词、封面**按需保存，封面直接写进音频文件里
- 支持音质选择、翻页、断点跳过（已下载的自动跳过），下载中途断线会从断点接着下
- **图形界面**：双击 `qqmusic_gui.pyw` 就能打开窗口，不想敲命令行用它
- **桌面合并版**：`musicdownloader_gui.pyw` / `musicdownloader.py`，一个搜索框同时搜 QQ音乐 和 网易云音乐，结果标明平台，见[桌面合并版](#桌面合并版qq音乐--网易云音乐)
- **安卓版**：一个 `.apk` 装到手机上就能用，文件存进手机的「下载/qqmusic」目录，见[安卓版](#安卓版)
- **iOS 版**：和安卓版是同一个界面、同一套逻辑。Releases 里有安装包，装之前要用自己的 Apple ID 签一下，见[iOS 版](#ios-版)
- **网页版 / 用户脚本**：手机、电脑的浏览器打开一个网页就能用，不用安装、不用签名；装成用户脚本还能用浏览器里登录的账号，见[网页版与用户脚本](#网页版与用户脚本)
- **中英双语**：界面默认跟随系统语言（中文系统显示中文，其余显示英文），图形界面、安卓版、iOS 版和网页版里都可以随时切换

> 仅供个人学习试听使用，请支持正版。VIP 歌曲需要你自己账号的登录 Cookie，且能否下载取决于该账号的权限。

## 环境要求

Python 3.8 或更高版本（Windows / macOS / Linux 均可）。Windows 上双击 `qqmusic.py` 会直接进入交互模式。

图形界面用的是 Python 自带的 tkinter：Windows / macOS 的官方安装包都带；个别 Linux 发行版把它拆成了单独的包（Debian / Ubuntu：`sudo apt install python3-tk`）。

## 图形界面

不想敲命令行，双击 `qqmusic_gui.pyw` 就行（Windows 上不会带出黑色控制台窗口；也可以运行 `python qqmusic_gui.pyw`）。

- 输入关键词回车搜索，选「歌曲」或「专辑」，用「上一页 / 下一页」翻页
- **双击某一行**直接下载；或者选中多行（按住 `Ctrl` / `Shift`，`Ctrl+A` 全选）后点「下载选中」，也可以「下载本页全部」
- 上面的开关和命令行选项一一对应：无视 VIP 歌曲（`-s`）、保存歌词（`-l`）、封面写进文件（`-c`）、音质（`-q`）、保存目录（`-o`）
- 搜索和下载都在后台进行，下载时可以继续搜索、接着往队列里加；下方是下载队列和日志，右下角能直接打开保存目录
- 「停止」会等当前这一项下完再停，队列里还没开始的取消
- 登录 Cookie 同样读脚本目录下的 `cookie.txt`，加载了的话标题栏会显示「已登录」
- 「语言」下拉框切换界面语言（跟随系统 / 简体中文 / English），选了立刻生效，并记在同目录的 `qqmusic_gui.json` 里，下次打开还是这个语言

`qqmusic_gui.pyw` 要和 `qqmusic.py` 放在同一个目录。启动时可以带命令行参数来预填，例如 `python qqmusic_gui.pyw 晴天 -s -o D:\Music` 会直接按这些选项搜出来（`-n` / `-f` / `-p` 只对命令行有意义，会被忽略）；`--lang zh` / `--lang en` 可以指定界面语言。

## 桌面合并版：QQ音乐 + 网易云音乐

仓库里还有一个把两个平台合在一起的桌面版：一个搜索框同时搜索 QQ音乐 和 网易云音乐，结果表里多一列「平台」，两个平台都有的歌排在一起，由你决定下哪一个；两个平台各用各的登录 Cookie（`qq_cookie.txt` / `netease_cookie.txt`，旧的 `cookie.txt` 仍然会自动读取）。

- 启动：双击 `musicdownloader_gui.pyw`（Windows 上也可以双击 `启动.bat`），或命令行 `python musicdownloader.py`。用法和参数与 `qqmusic.py` 一致，另外可以用 `--platform qq` / `--platform netease` 指定只搜一个平台
- QQ音乐 这一半直接复用上面的 `qqmusic.py`，网易云那一半在 `netease.py`；`musicdownloader.py`、界面文件和这两个后端要放在同一个目录
- 只有电脑版，没有对应的安卓 / iOS / 网页版；上面的单平台入口也原样保留，只想用 QQ音乐 的话照旧

完整的用法、两个平台的 Cookie 设置和常见问题见 [MUSICDOWNLOADER.md](MUSICDOWNLOADER.md)。

## 安卓版

不想开电脑，直接把安卓版装到手机上用。要求 **Android 10 及以上**。

### 安装

1. 到 [Releases](https://github.com/FinnFinn1f/qqmusic-downloader/releases) 下载 `qqmusic-downloader-版本号.apk`
2. 在手机上打开它（浏览器下载完直接点开，或从电脑传过去），按提示允许「安装未知来源应用」
3. 装完打开。安装包只申请联网权限，不需要存储权限，也没有广告和统计

### 用法

- 底下三个标签页：**搜索** / **下载** / **设置**
- 输入关键词搜歌曲或专辑，勾选后点「下载选中」；点一张专辑能看曲目，可以挑着下，也可以「下载整张」
- 「下载」页能看到每一项的进度，可以「停止」（当前这一项下完再停，排队中的取消）和「清除已结束」
- 设置里的开关和命令行选项一一对应：无视 VIP 歌曲（`-s`）、保存歌词（`-l`）、封面写进文件（`-c`）、音质（`-q`）
- 「界面语言」可以切换简体中文 / English，默认跟随手机系统语言，选了会记住；桌面图标的名字也跟着系统语言显示
- 文件保存在手机的 **「下载/qqmusic」** 目录，专辑各建一个文件夹；文件名、歌词、封面的规则和电脑版一样
- 要下 VIP 歌曲，同样在「设置」里粘贴自己账号的登录 Cookie。它只保存在应用自己的私有目录里，卸载应用时一并清掉，不会上传到任何地方

### 和电脑版的区别

- 下载队列只记在内存里：应用被系统结束时，没下完的需要重新加进队列（已经下好的文件都还在「下载」目录里）
- 所以一次下很多首的时候，尽量让应用留在前台。切到后台或锁屏之后，下载可能被系统中断
- 没有命令行交互模式、`-n` 这类序号参数和「打开保存目录」按钮，其余功能都在

### 自己构建

安卓版是用 [Chaquopy](https://chaquo.com/chaquopy/) 把同一个 `qqmusic.py` 打进安装包的，搜索、下载、写标签的逻辑完全共用，界面换成手机页面。工程在 `android/` 目录：

```bash
cd android
./gradlew assembleRelease          # Windows 上用 gradlew.bat assembleRelease
# 产物：android/app/build/outputs/apk/release/app-release.apk
```

需要 JDK 17 和 Android SDK（设好 `ANDROID_HOME` 环境变量，或在 `android/local.properties` 里写 `sdk.dir`）。没有配置签名文件时用的是调试签名，只适合自己装着玩；要正式签名，在 `android/keystore.properties` 里写 `storeFile` / `storePassword` / `keyAlias` / `keyPassword`（这个文件和密钥都不要提交）。`qqmusic.py` 由构建脚本从仓库根目录拷进安装包，仓库里的其他文件都不会被打进去。

## iOS 版

界面和功能与安卓版相同：同一个手机页面，同一个 Python 后端，搜索、下载、写标签用的也是同一份 `qqmusic.py`。要求 **iOS 15 及以上**。

> 这一版**只在模拟器里测过，没上过真机**。而且模拟器测试是在 GitHub 的服务器上跑的，那边在美国、QQ 音乐的接口不认它的地址，所以测试时对着的是一个照着 QQ 音乐接口写的本地替身（搜索、下载、存文件的整个过程都走了一遍，只是拿回来的歌是替身自己编的）。真实的搜索、下载逻辑和电脑版、安卓版是同一份代码。真机上遇到问题请提 issue。

### 安装

iOS 不像安卓那样点开一个文件就能装：应用必须用 Apple 账号签名，而这里没有开发者证书。所以 [Releases](https://github.com/FinnFinn1f/qqmusic-downloader/releases) 里的 `qqmusic-downloader-ios-v版本号.ipa` **只做了本地签名，不能直接装**，装之前用下面任意一个工具、配上自己的 Apple ID 把它重新签一遍：

| 工具 | 大致做法 | 需要电脑吗 |
| --- | --- | --- |
| [爱思助手](https://www.i4.cn/) | 用它的「IPA 签名」登录 Apple ID 给这个 `.ipa` 签名，再把签好的装到手机上 | 要（Windows / Mac） |
| [Sideloadly](https://sideloadly.io/) | 手机连上电脑，把 `.ipa` 拖进去，填 Apple ID，点 Start | 要（Windows / Mac） |
| [AltStore](https://altstore.io/) | 先把 AltStore 装到手机上，再用它打开这个 `.ipa` | 装的时候要；之后手机和电脑连着同一个 Wi-Fi 会自动续签 |

- 用普通 Apple ID（免费账号）签出来的应用 **7 天到期**，到期后重新签一次就行，应用和数据都还在；付费的开发者账号（每年 99 美元）签一次管一年
- 同一个免费账号最多同时装 3 个这样签名的应用
- 第一次签名安装后，到手机「设置 › 通用 › VPN 与设备管理」里信任这个开发者，应用才能打开
- 各个工具的具体步骤、对系统和 iTunes 的要求，以它们自己的说明为准

### 用法

和安卓版一样，只有两处不同：

- 文件保存在 **「文件」App › 我的 iPhone › QQ Music Downloader › qqmusic**（中文系统上应用名是「QQ音乐下载」），专辑各建一个文件夹，可以直接在「文件」App 里播放
- 切到后台或锁屏之后，系统只给半分钟左右的时间把手上这一项下完，之后应用被暂停，下载也停了；回到应用里会接着下。应用被系统彻底关掉的话，没下完的要重新加进队列（已经下好的文件都还在）

### 自己构建

需要一台 Mac 和 Xcode 16 或更新版本（自带 iOS 模拟器）。Python 运行时、应用图标都不在仓库里，由 `ios/Scripts/prepare.sh` 在构建前准备好：

```bash
sh ios/Scripts/prepare.sh                      # 下载 Python 运行时和 XcodeGen、拷源文件和页面、取 CA 证书、画图标
cd ios
.build/tools/xcodegen/bin/xcodegen generate    # 由 project.yml 生成 QQMusicDownloader.xcodeproj
open QQMusicDownloader.xcodeproj               # 选上自己的开发团队，装到手机或模拟器上
```

想在模拟器里实际操作一遍（和 GitHub Actions 里跑的是同一个脚本）：先启动接口替身 `python3 ios/Scripts/mock_api.py`，再在另一个终端里带上它的地址跑测试：

```bash
TEST_RUNNER_MOCK_API=http://127.0.0.1:8765 xcodebuild test -project ios/QQMusicDownloader.xcodeproj \
  -scheme QQMusicDownloader -destination 'platform=iOS Simulator,name=iPhone 16'
```

或者直接 `sh ios/Scripts/test.sh`，它会把这些连同启动模拟器、收集截图和日志、核对下载下来的文件一起做掉。连得上真实的 QQ 音乐时（比如在国内的网络上），测试里会多下载一首真的歌。

Releases 里的安装包是用 `sh ios/Scripts/build-ipa.sh` 编出来的（在上面生成好工程之后运行；产物在 `ios/dist/`，同样只有本地签名）。

工程由 [XcodeGen](https://github.com/yonaskolb/XcodeGen) 根据 `ios/project.yml` 生成，`.xcodeproj` 不进仓库。Python 用的是 [BeeWare 打包的 iOS 版 CPython](https://github.com/beeware/Python-Apple-support)，和命令行用的是同一个大版本；它自带的 OpenSSL 在 iOS 上找不到系统证书，所以应用里带了一份 Mozilla 的 CA 证书包（来自 [certifi](https://github.com/certifi/python-certifi)，MPL 2.0 许可）。

## 网页版与用户脚本

不想装 Python、也不想像 iOS 版那样签名，还可以用网页版：浏览器打开一个网页就能用，手机（包括 iPhone）和电脑都行，不用安装、不用签名、也不会过期。界面和安卓版是同一个，搜索、下载、写标签的逻辑照着 `qqmusic.py` 用 JavaScript 重写了一遍，存出来的文件和电脑版**逐字节一样**。

两种用法其实是同一个文件 `docs/qqmusic-downloader.user.js`（`docs/` 目录发布在 GitHub Pages 上）：

| | 网页版 | 用户脚本 |
| --- | --- | --- |
| 怎么用 | 浏览器直接打开 <https://finnfinn1f.github.io/qqmusic-downloader/> | 装进浏览器的「用户脚本管理器」，打开 [y.qq.com](https://y.qq.com/) 时页面右下角多一个「↓」按钮 |
| 搜索 | 用不查来源的接口（按歌词搜）再重新排序，结果和电脑版略有出入 | QQ 音乐自己的搜索接口，结果和电脑版一样 |
| VIP 歌曲 | 下不了（网页版没法登录） | 取决于这个浏览器里登录的 y.qq.com 账号有没有权限 |
| 封面写进文件 | 不行（封面图不开放给别的网站读） | 可以 |
| 歌词、音质、整张专辑打包 zip、无视 VIP、中英双语 | 都有 | 都有 |

### 用网页版

直接打开 <https://finnfinn1f.github.io/qqmusic-downloader/>。手机上可以用浏览器的「添加到主屏幕」，以后像 App 一样点开用。网页版不能登录，建议在「设置」里打开「无视 VIP 歌曲」。

### 装用户脚本

以 iPhone 上的 Safari 为例（免费，不用签名，不过期）：

1. 在 App Store 装免费的 [Userscripts](https://apps.apple.com/app/id1463298887)（要 iOS 15.1 及以上），打开一次，它会自己设好一个存脚本的目录
2. 到「设置 › Safari › 扩展」里打开 Userscripts，并允许它访问 y.qq.com
3. 用 Safari 打开 <https://finnfinn1f.github.io/qqmusic-downloader/qqmusic-downloader.user.js>，点地址栏左边的「aA」按钮（iPad 上是拼图图标），选 Userscripts，会出现安装提示，点一下装好
4. 打开 [y.qq.com](https://y.qq.com/)，点页面右下角的「↓」按钮就是界面（默认是收起的，只留这个按钮；界面里的「收起」能把它收回去）

电脑上的 Tampermonkey、Violentmonkey 这类管理器也一样：装好管理器，打开第 3 步那个网址，点「安装」。脚本更新以后，重新打开那个网址再装一遍就行。

### 和电脑版的区别

- 下好的文件是通过浏览器的「下载」交出来的：点任务上的「保存」，浏览器才存一个文件（iPhone 上进「下载」文件夹，在「文件」App 里看得到）。手机上一次只能存一个，所以每点一次「保存」存一个，按钮上写着「保存 第几个 / 共几个」
- 整张专辑默认打包成一个 zip（设置里可以关掉），zip 里的文件和电脑版一首一首存出来的一样
- 用户脚本用的是这个浏览器在 y.qq.com 的登录状态，不用粘贴 Cookie。界面上有一个「已登录 / 未登录」的标记；它只认页面脚本读得到的 Cookie，所以显示「未登录」也不一定真的没登录，以下载结果为准
- 搜索、取地址、下载、写标签全在浏览器里完成，文件不经过任何别的服务器；设置只存在这个浏览器里

> 这两种形态都是在电脑上的浏览器里实测的：网页版对着真实的接口从头到尾走了一遍；用户脚本是在真实的 y.qq.com 页面上、以未登录的状态测的。**用登录了的账号下 VIP 歌，以及在 iPhone 真机上的表现，都还没有实测过**，遇到问题请提 issue。另外网页版和安装脚本的网址放在 GitHub Pages 上，国内网络不一定能直接打开。

## 快速开始

命令行的用法（不想敲命令行，直接用上面的图形界面）。提示文字默认跟随系统语言，中文系统上是这样（英文系统上是英文；想固定用哪种语言，加 `--lang zh` 或 `--lang en`）：

```bash
python qqmusic.py
```

然后按提示操作：

```
请输入歌名 / 歌手 / 专辑关键词（回车或 q 退出）: 晴天

「晴天」第 1 页：
#     歌名                  歌手         专辑               时长  大小    备注
1     晴天                  周杰伦       叶惠美             04:29 4.1MB   VIP
5     晴天 (女声独唱版)     梅菜扣肉肉   晴天 (独唱版)      04:28 4.1MB
...

输入序号下载（如 1 / 1,3-5 / all）  n=下一页  b=上一页  回车=新搜索  q=退出: 5
```

| 在序号提示处输入 | 作用 |
| --- | --- |
| `5` | 下载第 5 个 |
| `1,3-5` | 下载第 1、3、4、5 个（逗号、空格、`、` 分隔均可） |
| `all` | 下载当前页全部 |
| `n` / `b` | 下一页 / 上一页 |
| 直接回车 | 换个关键词重新搜索 |
| `q` | 退出 |

## 命令行用法

```bash
python qqmusic.py [关键词] [选项]
```

| 选项 | 说明 |
| --- | --- |
| `keyword` | 搜索关键词，多个词用空格分隔；不填则进入交互模式 |
| `-n, --numbers` | 直接下载指定序号（如 `1`、`1,3-5`、`all`），不再询问 |
| `-f, --first` | 等价于 `-n 1`，直接下载第一个结果 |
| `-p, --page` | 搜索结果的页码，默认 `1`；开了 `-s` 时指过滤掉 VIP 之后的页码 |
| `-q, --quality` | 音质：`auto`（默认）/ `128` / `320` / `flac` |
| `-o, --output` | 保存目录，默认 `./downloads` |
| `-l, --lyrics` | 同时保存歌词 |
| `-c, --cover` | 把封面写进音频文件（MP3 / FLAC） |
| `-a, --album` | 搜索并下载整张专辑 |
| `-s, --skip-vip` | 无视 VIP 歌曲：搜索结果里不显示（自动往后多查几页，凑满 20 首），下载专辑时直接跳过 |
| `--cookie` / `--cookie-file` | 登录 Cookie，见下文 |
| `--lang` | 界面语言：`auto`（默认，跟随系统）/ `zh` 中文 / `en` 英文 |

示例：

```bash
python qqmusic.py 晴天                     # 搜索后手动选序号
python qqmusic.py 晴天 -f                  # 直接下载第一个结果
python qqmusic.py 晴天 -n 1,3-5            # 直接下载第 1、3、4、5 首
python qqmusic.py 晴天 -f -s               # 无视 VIP 歌曲，下载第一首能下载的
python qqmusic.py 晴天 -l -c               # 保存歌词，并把封面写进音频文件
python qqmusic.py 晴天 -q 320 -o D:\Music  # 指定音质和保存目录
```

退出码：`0` 全部成功，`1` 有下载失败，`2` 参数错误（如序号无效）。方便写脚本批量处理。

## 下载整张专辑

两种方式任选：

```bash
python qqmusic.py -a 叶惠美            # 用 -a 搜专辑
python qqmusic.py 专辑 叶惠美           # 或在关键词前加「专辑 」（写成 album 也行）
```

交互模式下同样可以在关键词前加「专辑 」；用了 `-a` 之后想搜单曲，可以加「歌曲 」前缀（或 `song `）。

```bash
python qqmusic.py -a 叶惠美 -f          # 直接下载搜到的第一张专辑
python qqmusic.py -a 周杰伦 -p 2        # 看周杰伦专辑的第 2 页
```

选好专辑后会先列出曲目（`VIP` 表示需要登录账号），然后逐首下载到以「歌手 - 专辑名」命名的子文件夹，文件按曲目序号命名。开了 `-c` 的话每首都带封面，并写入「第几首 / 共几首」的音轨号。

```
downloads/
└── 周杰伦 - 叶惠美/
    ├── 01. 周杰伦 - 以父之名.mp3
    ├── 01. 周杰伦 - 以父之名.lrc
    ├── 02. 周杰伦 - 懦夫.mp3
    └── ...
```

## 歌词和封面

加上 `-l` / `-c` 即可，两个选项相互独立，对单曲和专辑都生效。

| 内容 | 说明 |
| --- | --- |
| `歌手 - 歌名.lrc` | `-l`：带时间轴的歌词，播放器可直接加载 |
| `歌手 - 歌名.txt` | `-l`：接口只提供了没有时间轴的纯文本歌词时，存成 txt |
| 封面 | `-c`：直接写进音频文件，播放器里就能看到，不会另外生成图片文件 |

关于写进文件里的信息：

- QQ 音乐的音频本来就带歌名、歌手（多数还有专辑），这些会**原样保留**；缺专辑的用工具查到的信息补上
- 下载整张专辑时额外写入音轨号，播放器按顺序显示
- MP3 写成 ID3v2.3（带 BOM 的 UTF-16），中文在 Windows 和各种播放器里都不会乱码；FLAC 写成标准的 PICTURE 块
- 写入是先生成临时文件再替换，中途失败不会损坏已下载的音频
- 文件里已经有封面时会跳过，不重复下载、不重复写入

歌词按 UTF-8（带 BOM）保存，Windows 下的播放器不会乱码。

## 音质

| 值 | 说明 |
| --- | --- |
| `auto`（默认） | 优先 320k MP3，拿不到自动降到 128k，不额外提示 |
| `128` / `320` | 128k / 320k MP3；拿不到时自动降级并提示 |
| `flac` | 无损 FLAC，基本都需要 VIP 账号；拿不到时依次降到 320k、128k 并提示 |

某档音质的链接失效时会自动尝试下一档，不会直接失败。

## 无视 VIP 歌曲

没有 VIP 账号时，加上 `-s`（`--skip-vip`）就不用在一堆下不了的歌里挑了：

```bash
python qqmusic.py -s                 # 交互模式：列表里不显示 VIP 歌曲
python qqmusic.py 晴天 -f -s         # 直接下载第一首能下载的
python qqmusic.py -a 周杰伦 -s       # 下载专辑时跳过 VIP 曲目，只下能下的
```

- **搜歌**：VIP 歌曲从列表里隐藏，列表下方注明这一页跳过了几首。序号按隐藏后的列表算。
- **每页仍然凑满 20 首**：这一页不够时，工具会并发往后多查几页来补齐（最热的关键词实测 2 秒左右），不会留一个半空的列表，也不会因此误判成「没有更多结果」。序号和翻页（`n` / `b` / `-p`）都按过滤之后的页码算。
- 已经查过的页会留着，来回翻不会重复请求。
- 热门歌手排在前面的大多是 VIP，所以开了 `-s` 之后，列表会从翻唱、Live、Demo 这类版本里凑。这是按接口返回的顺序来的。
- **下载专辑**：VIP 曲目直接跳过，不会逐首去尝试再报错；汇总里会写「跳过 N 首 VIP」。曲目文件名仍按专辑原顺序编号，所以被跳过的曲目会留空号。
- 整张专辑都是 VIP 时不会下载任何文件，直接给出说明。
- 跳过的曲目不算失败，退出码仍为 `0`。
- 搜专辑的结果本身不带 VIP 标记，所以 `-s` 不会筛掉专辑，只在下载时跳过其中的 VIP 曲目。

登录了 VIP 账号（配置了 Cookie）时，`-s` 同样生效：只要加了就会跳过。

## VIP 歌曲与 Cookie

不登录时只能下载列表里**没有** `VIP` 标记的歌曲。要下载 VIP 歌曲，需要用你自己的 VIP 账号：

1. 在浏览器里登录 [y.qq.com](https://y.qq.com)
2. 按 `F12` 打开开发者工具，切到 **Network（网络）**，刷新页面
3. 随便点开一个发往 `y.qq.com` / `u.y.qq.com` 的请求，在 **Request Headers** 里找到 `Cookie:`，复制整行的值
4. 保存为脚本同目录下的 `cookie.txt`（自动读取），或用 `--cookie-file 路径` / `--cookie "..."` 指定

启动时看到 `已加载登录 Cookie（uin=...）` 就说明生效了。

> Cookie 等同于账号的登录凭证，不要发给别人或提交到代码仓库。它会过期，失效后工具会自动按未登录处理，重新复制一份即可。

## 保存位置与命名

| 内容 | 路径 |
| --- | --- |
| 单曲 | `downloads/歌手 - 歌名.mp3` |
| 专辑 | `downloads/歌手 - 专辑名/01. 歌手 - 歌名.mp3` |

- 歌名里的 `\ / : * ? " < > |` 等非法字符会替换成对应的全角字符
- 目标文件已存在时直接跳过，所以中途中断后重新运行即可续上
- 下载先写入 `.part` 临时文件，完成后才改名，不会留下半截的音频文件
- 下载中途断线时保留已经下好的部分，从断点接着下（最多重试 2 次），不会因为网络抖一下就整首重来

## 常见问题

**双击 `qqmusic_gui.pyw` 没有反应**
先在命令行里运行 `python qqmusic_gui.pyw` 看报错。双击没反应多半是 `.pyw` 没有关联到 Python（`pythonw.exe`）；提示没有 tkinter 见「环境要求」。
**以前下载的文件没有封面，怎么补？**
用同样的关键词重新运行一次并加上 `-c`。已存在的音频会跳过下载，只把封面写进去；歌词同理，加 `-l` 即可补。

**拿不到下载地址：VIP 歌曲需要登录……**
歌曲带 `VIP` 标记而你没有配置 Cookie，或者 Cookie 已失效。见「VIP 歌曲与 Cookie」一节；不想看到这类歌可以加 `-s` 直接跳过。

**拿不到下载地址：可能无版权或已下架**
这首歌在 QQ 音乐上已经没有可用的音频资源，换一个版本。

**某首下载失败：HTTP 403 / 下载中断**
多为链接过期或网络不稳。下载途中断开会自动从断点接着下，连着 3 次都没下完才会报错；这时换个网络再试，已下载的会跳过。403 多半是链接过期，重新运行一次会拿到新的链接。

**搜不到结果 / 搜索接口返回错误**
换个关键词试试。如果所有关键词都报错，多半是 QQ 音乐调整了接口，脚本需要跟着更新。

## 接口说明（维护用）

工具依赖以下 QQ 音乐网页端接口，它们经常变动，如果哪天失效可以从这里排查：

| 用途 | 接口 |
| --- | --- |
| 搜索单曲 | `c.y.qq.com/soso/fcgi-bin/search_for_qq_cp`（单页上限 30 条） |
| 搜索专辑 | `u.y.qq.com/cgi-bin/musicu.fcg` → `music.search.SearchCgiService` / `DoSearchForQQMusicLite`，`search_type=2` |
| 专辑曲目 | `c.y.qq.com/v8/fcg-bin/fcg_v8_album_info_cp.fcg?albummid=` |
| 歌曲详情（取 media_mid） | `music.pf_song_detail_svr` / `get_song_detail_yqq` |
| 取播放直链 | `vkey.GetVkeyServer` / `CgiGetVkey` |
| 歌词 | `music.musichallSong.PlayLyricInfo` / `GetPlayLyricInfo`（`lyric` 字段 base64 解码） |
| 封面 | `y.gtimg.cn/music/photo_new/T002R800x800M000{albummid}.jpg` |

## 免责声明

本工具仅供学习和研究使用，下载内容请勿用于商业用途或传播。所有音频、歌词、图片的版权归腾讯音乐及相应权利人所有。

## 许可证

代码以 [MIT 许可证](LICENSE) 开源。许可证只针对本工具的代码本身，不包含用它下载到的任何音频、歌词或图片。
