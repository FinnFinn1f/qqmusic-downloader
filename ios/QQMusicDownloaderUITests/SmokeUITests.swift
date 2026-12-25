// 在模拟器里实际操作一遍应用：启动、搜索、下载、看「下载」页和「设置」页。每一步都截图，由 Scripts/collect.sh 从测试结果里导出。
// 界面语言靠启动参数固定成英文或中文，和电脑的系统语言无关。
//
// 前两个测试对着本地的接口替身做（Scripts/mock_api.py，地址在环境变量 MOCK_API 里；GitHub Actions 会设好）：
// QQ 音乐的接口不认美国服务器的地址，替身给出的内容又是固定的，所以结果可以逐项核对。应用存下来的文件由
// Scripts/check_downloads.py 核对，所以这里只看界面上的结果。
// 第三个测试连真实的 QQ 音乐：能连上就下载一首，连不上就跳过并写明原因。

import XCTest

final class SmokeUITests: XCTestCase {
    private var app: XCUIApplication!
    private var stub: String? { ProcessInfo.processInfo.environment["MOCK_API"] }

    override func setUpWithError() throws {
        continueAfterFailure = false
        app = XCUIApplication()
    }

    // MARK: - 工具

    private func snap(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    // 把界面上能看到的元素都打印进日志：出了问题时可以对着看哪个控件叫什么
    private func dump(_ stage: String) {
        print("==== UI tree: \(stage) ====")
        print(app.debugDescription)
    }

    // useStub 为真时，应用带着 QQMUSIC_API_BASE 启动，接口都打到替身上。
    // 键盘固定成英文的：中文系统的屏幕键盘是拼音输入法，测试敲进去的英文字母会被拼成汉字
    private func launch(_ language: String, _ locale: String, useStub: Bool) {
        app.launchArguments = ["-AppleLanguages", "(\(language))", "-AppleLocale", locale,
                               "-AppleKeyboards", "(\"en_US@sw=QWERTY;sw=QWERTY\")"]
        var environment = [String: String]()
        if useStub, let address = stub {
            environment["QQMUSIC_API_BASE"] = address
        }
        app.launchEnvironment = environment
        app.launch()
    }

    // 等后台（Python）起来：顶栏右边会出现「未登录」。第一次启动最慢（模拟器刚开、应用刚装），多等一会儿
    private func waitForBackend(_ notLoggedIn: String) {
        let ready = app.staticTexts[notLoggedIn].waitForExistence(timeout: 180)
        if !ready { dump("backend not ready") }
        XCTAssertTrue(ready, "The backend didn't come up")
    }

    // 底下的标签页。按钮的文字后面可能跟着数字角标，所以按开头匹配；同名的还有搜索框旁边的 Search、「下载整张」「下载选中」，
    // 其中总在屏幕最底下的那个才是标签页
    private func tab(_ label: String) -> XCUIElement {
        let sameName = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", label))
        return sameName.allElementsBoundByIndex.max { $0.frame.minY < $1.frame.minY } ?? sameName.firstMatch
    }

    // 歌曲行上和「设置」里的勾选框都是包在 <label> 里的复选框，iOS 的网页引擎把它们报成「开关」（Switch）：
    // 值是 0 / 1，名字是整行的文字（「设置」里就是开关旁边那句说明）
    private var switches: XCUIElementQuery { app.switches }

    private func isOn(_ control: XCUIElement) -> Bool {
        String(describing: control.value ?? "") == "1"
    }

    private func wait(_ query: XCUIElementQuery, count: Int, _ what: String, timeout: TimeInterval) {
        let expectation = XCTNSPredicateExpectation(predicate: NSPredicate(format: "count >= %d", count), object: query)
        let result = XCTWaiter().wait(for: [expectation], timeout: timeout)
        if result != .completed { dump(what) }
        XCTAssertEqual(result, .completed, what)
    }

    private func wait(_ element: XCUIElement, _ what: String, timeout: TimeInterval) {
        let shown = element.waitForExistence(timeout: timeout)
        if !shown { dump(what) }
        XCTAssertTrue(shown, what)
    }

    // 搜索框是 <input type=search>，WebKit 一般把它报成搜索框，个别系统报成文本框。
    // 敲完字按回车；提交后页面会让输入框失焦，键盘自己收起（它挡着屏幕下半截）。返回 false 是字没敲进去（见 type）
    @discardableResult
    private func search(_ text: String) -> Bool {
        let web = app.webViews.firstMatch
        let search = web.searchFields.firstMatch
        let field = search.waitForExistence(timeout: 10) ? search : web.textFields.firstMatch
        wait(field, "The search field didn't appear", timeout: 30)
        field.tap()
        // 先等键盘出来：慢的模拟器上这一下要好几秒
        let keyboard = app.keyboards.firstMatch
        let shown = keyboard.waitForExistence(timeout: 60)
        if !shown { dump("keyboard didn't come up") }
        guard shown, type(text, into: field) else { return false }
        field.typeText("\n")
        return true
    }

    // 往输入框里敲字，敲完和要敲的一致就返回 true。一次敲一个字母，每敲一个都等它真的出现在输入框里再敲下一个：
    // 慢的模拟器上敲进去的字会丢（整串连着敲更不行：回车会排在后面的字母前面被处理，页面提交、键盘收起，后面的字母就丢了）。
    // 敲乱了（多了、少了）就清空重来一遍
    @discardableResult
    private func type(_ text: String, into field: XCUIElement) -> Bool {
        outer: for round in 0...1 {
            if round == 1 { clear(field) }
            for index in text.indices {
                let wanted = String(text[...index])
                var attempts = 0
                while (field.value as? String ?? "") != wanted {
                    attempts += 1
                    if attempts > 3 {
                        print("==== round \(round + 1): the search field shows \"\(field.value ?? "")\" after typing \"\(wanted)\"")
                        continue outer
                    }
                    // 键盘可能已经收起来了（比如回车被提前处理）：点一下输入框让它再出来
                    if !app.keyboards.firstMatch.exists { field.tap() }
                    field.typeText(String(text[index]))
                    _ = XCTWaiter().wait(for: [XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", wanted),
                                                                             object: field)], timeout: 8)
                }
            }
            return true
        }
        return false
    }

    // 清空输入框：光标点到末尾（点输入框靠右的地方），再一个一个往前删。键盘收起来了的话，点一下也会再出来
    private func clear(_ field: XCUIElement) {
        let current = field.value as? String ?? ""
        field.coordinate(withNormalizedOffset: CGVector(dx: 0.98, dy: 0.5)).tap()
        // 空的输入框报出来的「值」是占位文字，那种情况没什么可删的
        for _ in 0..<(current == field.placeholderValue ? 0 : current.count) {
            field.typeText(XCUIKeyboardKey.delete.rawValue)
        }
    }

    // 「设置」里的开关按名字找，找不到就按顺序取（第 0 个是无视 VIP）
    private func setSwitch(_ label: String, index: Int, on: Bool) {
        let named = switches[label]
        let control = named.exists ? named : switches.element(boundBy: index)
        wait(control, "There's no \"\(label)\" switch in Settings", timeout: 10)
        if isOn(control) != on { control.tap() }
        XCTAssertEqual(isOn(control), on, "The \"\(label)\" switch didn't change")
    }

    // 键盘弹过之后页面不该被放大（输入框字号不到 16px 的话，iOS 的网页引擎会在它获得焦点时把整个页面放大，之后也不缩回去）。
    // 放大了的话顶栏右边那颗「未登录」会被挤出屏幕
    private func assertNotZoomed(_ notLoggedIn: String) {
        let chip = app.staticTexts[notLoggedIn]
        XCTAssertTrue(chip.exists)
        XCTAssertLessThanOrEqual(chip.frame.maxX, app.frame.maxX,
                                 "The page got zoomed in when the keyboard came up (its right edge is past the screen)")
    }

    // MARK: - 测试

    // 英文界面：搜出替身的 6 首歌，勾两首，在设置里打开「保存歌词」和「封面写进音频文件」，下载，看「下载」页和「设置」页
    func test1EnglishDownloadSongsFromTheStub() throws {
        try XCTSkipUnless(stub != nil, "Start Scripts/mock_api.py first and set MOCK_API to its address")
        launch("en", "en_US", useStub: true)
        waitForBackend("Not logged in")
        snap("01-launch-en")

        XCTAssertTrue(search("Mock Artist"), "Couldn't type into the search field")
        wait(switches, count: 6, "The search didn't return the stub's 6 songs", timeout: 90)
        XCTAssertTrue(app.staticTexts["Song One"].exists, "The first result isn't Song One")
        XCTAssertGreaterThanOrEqual(app.staticTexts.matching(NSPredicate(format: "label == %@", "VIP")).count, 2,
                                    "The two VIP songs aren't marked VIP")
        assertNotZoomed("Not logged in")
        snap("02-results-en")

        for index in 0...1 {
            let control = switches.element(boundBy: index)
            control.tap()
            XCTAssertTrue(isOn(control), "Row \(index + 1) didn't get ticked")
        }
        XCTAssertTrue(app.staticTexts["2 selected"].exists, "Two songs should be ticked")

        tab("Settings").tap()
        setSwitch("Save lyrics", index: 1, on: true)
        setSwitch("Embed cover in audio files", index: 2, on: true)
        wait(app.staticTexts["iOS v1.1.0 · Files are saved to qqmusic in the Files app"],
             "The About line in Settings isn't the iOS one", timeout: 10)
        snap("03-settings-en")

        tab("Search").tap()
        let download = app.buttons["Download selected"]
        wait(download, "The Download button isn't there", timeout: 10)
        XCTAssertTrue(download.isEnabled, "The two ticked songs weren't kept")
        download.tap()

        tab("Downloads").tap()
        let done = app.staticTexts.matching(NSPredicate(format: "label == %@", "Done"))
        wait(done, count: 2, "The two downloads didn't finish", timeout: 240)
        snap("04-downloads-en")
        XCTAssertFalse(app.staticTexts["Failed"].exists, "A download failed")
        let saved = app.staticTexts.matching(NSPredicate(format: "label == %@", "Saved 2 files to qqmusic in the Files app"))
        XCTAssertEqual(saved.count, 2, "Each song should report 2 saved files (the song and its lyrics)")
    }

    // 中文界面：搜专辑，点开一张，整张下载
    func test2ChineseDownloadAnAlbumFromTheStub() throws {
        try XCTSkipUnless(stub != nil, "Start Scripts/mock_api.py first and set MOCK_API to its address")
        launch("zh-Hans", "zh_CN", useStub: true)
        waitForBackend("未登录")
        XCTAssertTrue(tab("搜索").exists, "标签页不是中文")
        XCTAssertTrue(app.staticTexts["输入关键词开始搜索。文件保存在「文件」App 的 qqmusic 文件夹里"].exists, "提示文字不是 iOS 版的")
        snap("05-launch-zh")

        app.buttons["专辑"].tap()
        XCTAssertTrue(search("Mock Artist"), "Couldn't type into the search field")
        let album = app.staticTexts["Mock Album"]
        wait(album, "没搜到替身里的专辑", timeout: 90)
        assertNotZoomed("未登录")
        snap("06-albums-zh")
        album.tap()

        wait(app.buttons["下载整张"], "没进到专辑曲目页", timeout: 60)
        wait(switches, count: 3, "这张专辑应该有 3 首曲目", timeout: 30)
        XCTAssertTrue(app.staticTexts["Mock Album · Mock Artist · 共 3 首"].exists, "曲目页的标题不对")
        snap("07-tracks-zh")
        app.buttons["下载整张"].tap()

        tab("下载").tap()
        wait(app.staticTexts.matching(NSPredicate(format: "label == %@", "完成")), count: 1, "专辑没下完", timeout: 240)
        snap("08-downloads-zh")
        XCTAssertFalse(app.staticTexts["失败"].exists || app.staticTexts["部分失败"].exists, "专辑里有没下下来的曲目")
        XCTAssertTrue(app.staticTexts["专辑已保存到「文件」App 的 qqmusic/Mock Artist - Mock Album"].exists, "下载页上的说明不对")
    }

    // 连真实的 QQ 音乐：搜一首不是 VIP 的歌下载。这台机器所在的网络不让连（GitHub 的服务器在美国）就跳过。
    // 模拟器慢得敲不进字的时候也跳过：这是测试工具的事，不是应用的问题（前两个测试已经把打字走过一遍了）
    func test3RealQQMusicWhenItAnswers() throws {
        launch("en", "en_US", useStub: false)
        waitForBackend("Not logged in")

        if !search("Taylor Swift") { throw XCTSkip("Couldn't type into the search field on this run (the simulator was too slow)") }
        let first = switches.firstMatch
        if !first.waitForExistence(timeout: 90) {
            let failed = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH %@", "Search failed")).firstMatch
            throw XCTSkip("QQ Music didn't answer from this network: \(failed.exists ? failed.label : "no results")")
        }
        // 热门歌手前几页几乎全是 VIP，挨个找第一首没标 VIP 的
        var picked = false
        for index in 0..<min(Int(switches.count), 20) {
            let control = switches.element(boundBy: index)
            if !control.label.contains("VIP") {
                control.tap()
                picked = true
                break
            }
        }
        XCTAssertTrue(picked, "Every result on this page is VIP")
        app.buttons["Download selected"].tap()

        tab("Downloads").tap()
        let done = app.staticTexts["Done"], failed = app.staticTexts["Failed"]
        let finished = NSPredicate(format: "exists == true")
        XCTAssertNotEqual(XCTWaiter().wait(for: [XCTNSPredicateExpectation(predicate: finished, object: done),
                                                  XCTNSPredicateExpectation(predicate: finished, object: failed)],
                                         timeout: 240), .timedOut, "The download didn't finish")
        snap("09-real-download-en")
        XCTAssertTrue(done.exists, "The real download failed")
    }
}
