// Python 解释器和 backend 模块：应用启动时在后台线程里启动一次，之后网页的每次调用都转给 backend.handle，拿回 JSON 字符串。

import Foundation
import UIKit

final class PythonRuntime {
    static let shared = PythonRuntime()
    private let lock = NSLock()
    private var finished = false          // 启动过程走完了（成功或者失败）
    private var _startupError: String?
    /// Python 是否已经起好
    var isReady: Bool {
        lock.lock()
        defer { lock.unlock() }
        return finished && _startupError == nil
    }

    private init() {}

    /// 启动 Python。解释器初始化、导入 backend 要读不少文件，所以放在后台线程上做：放在主线程上的话这一段时间界面是白的，
    /// 机器一慢还可能被系统当成「启动卡死」而结束掉。没起来之前网页的调用由 handle 回「还在启动」，网页会过一会儿再问。
    func start() {
        let thread = Thread { [self] in
            let began = Date()
            let error = startPython()
            lock.lock()
            _startupError = error             // 先写原因再记「走完了」：读到 finished 的线程一定看得到原因
            finished = true
            lock.unlock()
            if let error {
                Log.write("Python failed to start: \(error)")
            } else {
                Log.write(String(format: "Python started in %.2f s", Date().timeIntervalSince(began)))
            }
            // 这个线程要一直留着：解释器把初始化它的线程当成自己的主线程，线程没了之后系统再把同一个线程号分给别人会出乱子
            _ = DispatchSemaphore(value: 0).wait()
        }
        thread.name = "python"
        thread.stackSize = 8 << 20
        thread.start()
    }

    /// 起解释器、导入 backend：成功返回 nil，失败返回原因
    private func startPython() -> String? {
        guard let home = Bundle.main.url(forResource: "python", withExtension: nil),
              let app = Bundle.main.url(forResource: "app", withExtension: nil) else {
            return "The app bundle has no Python runtime (the python/ and app/ folders are missing)"
        }
        Log.write("Documents folder: \(AppPaths.documents.path)")
        return PythonStart(home.path, app.path, AppPaths.support.path, AppPaths.documents.path)
    }

    /// 调 backend.handle(方法名, 参数 JSON 字符串)。Python 还在启动、启动失败、或者那边出了没接住的异常时，返回的也是 {"ok": false, …}
    func handle(_ method: String, _ arguments: String) -> String {
        lock.lock()
        let error = _startupError, ready = finished
        lock.unlock()
        if let error { return failure(["ok": false, "error": error]) }
        guard ready else { return failure(["ok": false, "error": "The backend is still starting", "retry": true]) }
        let began = Date()
        let answer = PythonCall(method, arguments)
        let failed = isFailure(answer)
        // 网页每隔不到半秒轮询一次下载队列，只记出错的；别的调用每次记一行，排查时能看出网页和后台打交道的经过
        if method != "poll" || failed {
            Log.write(String(format: "%@ -> %@ %.3f s", method, failed ? String(answer.prefix(1500)) : "ok",
                             Date().timeIntervalSince(began)))
        }
        return answer
    }

    private func isFailure(_ answer: String) -> Bool {
        answer.hasPrefix("{\"ok\":false") || answer.hasPrefix("{\"ok\": false")
    }

    private func failure(_ object: [String: Any]) -> String {
        guard let data = try? JSONSerialization.data(withJSONObject: object) else { return "{\"ok\": false}" }
        return String(data: data, encoding: .utf8) ?? "{\"ok\": false}"
    }
}


// 下载进行中时别让手机自己锁屏；应用退到后台时向系统多要一点时间（半分钟左右），尽量把手上这一项下完。
// 有没有下载在进行，是从网页每次轮询下载队列的结果里看出来的（"active" 字段）。
final class DownloadGuard {
    static let shared = DownloadGuard()
    private var active = false
    private var backgroundTask: UIBackgroundTaskIdentifier = .invalid
    private var watcher: Timer?

    private init() {}

    func install() {
        let center = NotificationCenter.default
        center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { [weak self] _ in
            self?.enteredBackground()
        }
        center.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { [weak self] _ in
            guard let self else { return }
            self.update(active: self.active)
        }
    }

    /// 网页每次轮询下载队列（方法 poll）之后调一次
    func observe(_ pollReply: String) {
        let reply = pollReply.data(using: .utf8).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
        if let active = reply?["active"] as? Bool {
            update(active: active)
        }
    }

    private func update(active: Bool) {
        self.active = active
        UIApplication.shared.isIdleTimerDisabled = active
        // 回到前台或者已经下完了，就不必再占着后台时间
        if !active || UIApplication.shared.applicationState == .active {
            endBackgroundTask()
        }
    }

    private func enteredBackground() {
        guard active, backgroundTask == .invalid else { return }
        backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "finish downloads", expirationHandler: { [weak self] in
            Log.write("Ran out of background time; iOS is suspending the app")
            self?.endBackgroundTask()
        })
        // 网页在后台不再轮询，所以每隔两秒替它问一次后台，下完了就把时间还给系统
        let timer = Timer(timeInterval: 2, repeats: true) { [weak self] _ in
            guard let self, self.backgroundTask != .invalid else { return }
            self.observe(PythonRuntime.shared.handle("poll", "{}"))
        }
        RunLoop.main.add(timer, forMode: .common)
        watcher = timer
    }

    private func endBackgroundTask() {
        watcher?.invalidate()
        watcher = nil
        guard backgroundTask != .invalid else { return }
        UIApplication.shared.endBackgroundTask(backgroundTask)
        backgroundTask = .invalid
    }
}
