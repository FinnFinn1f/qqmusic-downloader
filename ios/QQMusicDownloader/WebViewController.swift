// 整个界面是一个网页（和安卓版用同一个 index.html），搜索、下载的逻辑都在 Python（backend.py）。
// 网页调用 NativeBridge.call(方法名, 参数 JSON 字符串)，经 prompt() 同步交给这里，再转给 backend.handle。

import UIKit
import WebKit

final class WebViewController: UIViewController, WKNavigationDelegate, WKUIDelegate {
    private var webView: WKWebView!
    private var page: URL?                 // 应用包里的 index.html
    private var pageLoaded = false         // 页面加载完成了
    private var reloads = 0                // 加载没成功、重新来的次数
    private var watchdog: DispatchWorkItem?
    private static let maxReloads = 3      // 页面是个本地文件，连着三次都没出来就不必再试了

    override func viewDidLoad() {
        super.viewDidLoad()
        // 和页面的顶栏同一种绿色：状态栏那一块和顶栏连成一片
        view.backgroundColor = UIColor(red: 0.192, green: 0.761, blue: 0.486, alpha: 1)

        let configuration = WKWebViewConfiguration()
        if let url = Bundle.main.url(forResource: "bridge", withExtension: "js"),
           let script = try? String(contentsOf: url, encoding: .utf8) {
            // 要在页面自己的脚本之前跑，页面一开头就会用到 window.NativePlatform
            configuration.userContentController.addUserScript(WKUserScript(source: script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = false
        webView.isOpaque = false
        webView.backgroundColor = .clear
        // 底部安全区由页面自己用 env(safe-area-inset-bottom) 留出来，这里不要再额外垫
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        // 往下一拖键盘就收起（比如在「设置」里贴完 Cookie 之后）
        webView.scrollView.keyboardDismissMode = .interactive
        webView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(webView)
        // 顶上避开状态栏和刘海；底下一直铺到屏幕边缘，页面自己会给底部留出安全区的位置
        NSLayoutConstraint.activate([
            webView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            webView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])
        self.webView = webView

        Log.write(String(format: "WebView created (python %@)", PythonRuntime.shared.isReady ? "already up" : "still starting"))
        if let page = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "web") {
            self.page = page
            loadPage()
        } else {
            Log.write("index.html is missing from the app bundle")
        }
    }

    override var preferredStatusBarStyle: UIStatusBarStyle { .lightContent }

    // 网页里的 prompt() 被当成桥：WKWebView 会先来问这里，不弹输入框。message 是 {"method": …, "args": …}，
    // 返回给 completionHandler 的字符串就是 prompt() 在网页里拿到的值，所以对网页来说这是一次同步调用。
    // backend 里耗时的操作都交给它自己的线程，handle 立即返回，所以这里不会把界面卡住。
    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt message: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let request = message.data(using: .utf8).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
        guard frame.isMainFrame, let method = request?["method"] as? String else {
            completionHandler(nil)
            return
        }
        let reply = PythonRuntime.shared.handle(method, request?["args"] as? String ?? "{}")
        if method == "poll" {
            DownloadGuard.shared.observe(reply)
        }
        completionHandler(reply)
    }

    // 页面里没有指向别处的链接；万一有，也不离开应用
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let allowed = navigationAction.request.url?.isFileURL ?? false
        if !allowed {
            Log.write("Blocked a navigation to \(navigationAction.request.url?.absoluteString ?? "?")")
        }
        decisionHandler(allowed ? .allow : .cancel)
    }

    // ---- 加载页面 ----
    // 页面是应用包里的一个本地文件，正常一两秒就出来。每一步都记进日志；万一没加载成功或者卡住了，过一会儿重来，
    // 别让用户对着一块空白的绿屏。

    private func loadPage() {
        guard let page else { return }
        pageLoaded = false
        webView.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
        // 加载卡住时不会来任何回调，只能靠定时器发现：到时间还没加载完就重来
        watchdog?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self, !self.pageLoaded else { return }
            self.retryPage("it didn't finish loading in 30 s")
        }
        watchdog = item
        DispatchQueue.main.asyncAfter(deadline: .now() + 30, execute: item)
    }

    private func retryPage(_ why: String) {
        watchdog?.cancel()
        guard reloads < Self.maxReloads else {
            Log.write("Not loading the page again: \(why), and it was already tried \(reloads) times")
            return
        }
        reloads += 1
        Log.write("Loading the page again: \(why)")
        loadPage()
    }

    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        Log.write("Page load started")
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pageLoaded = true
        watchdog?.cancel()
        reloads = 0                    // 这次加载成功了，以后再有麻烦重新计数
        Log.write("Page loaded")
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        // 被下一次加载顶掉的这次不算失败（错误码：NSURLErrorCancelled，或者 WebKit 自己的「导航已取消」102）
        let failure = error as NSError
        if (failure.domain == NSURLErrorDomain && failure.code == NSURLErrorCancelled)
            || (failure.domain == "WKErrorDomain" && failure.code == 102) {
            return
        }
        Log.write("Page load failed: \(failure.domain) \(failure.code) \(failure.localizedDescription)")
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            self?.retryPage("the load failed")
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        let failure = error as NSError
        Log.write("Page load failed: \(failure.domain) \(failure.code) \(failure.localizedDescription)")
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            self?.retryPage("the load failed")
        }
    }

    // 网页进程被系统收回（切到后台太久、内存紧张）时会走到这里，页面一片空白：重新加载。下载在 Python 那边，不受影响
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        Log.write("The web content process was terminated")
        reloads = 0
        loadPage()
    }
}
