// 应用的入口。启动顺序：先建好目录（AppPaths），让 Python 在后台线程上启动并导入 backend，同时显示网页；
// 网页比 Python 先出来，它第一次调用时后台还没起好的话会过一会儿再问（见 PythonRuntime 和页面里的 boot）。
// Python 启动失败也不闪退：原因会记进日志，并且每次网页调用都会拿到 {"ok": false, "error": …}，页面会把它显示出来。

import UIKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        AppPaths.prepare()
        PythonRuntime.shared.start()
        DownloadGuard.shared.install()
        return true
    }

    func application(_ application: UIApplication, configurationForConnecting connectingSceneSession: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) -> UISceneConfiguration {
        let configuration = UISceneConfiguration(name: "Default", sessionRole: connectingSceneSession.role)
        configuration.delegateClass = SceneDelegate.self
        return configuration
    }
}


final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: windowScene)
        window.rootViewController = WebViewController()
        window.makeKeyAndVisible()
        self.window = window
    }
}


// 应用用到的几个目录
enum AppPaths {
    /// 「文稿」目录：Info.plist 里打开了文件共享，所以它就是「文件」App 里的「我的 iPhone › QQ Music Downloader」
    static var documents: URL { FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0] }
    /// backend 的 HOME：设置、Cookie、下载中的临时文件、日志
    static var support: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("backend", isDirectory: true)
    }
    /// 下载好的歌：文稿目录下的 qqmusic 文件夹
    static var downloads: URL { documents.appendingPathComponent("qqmusic", isDirectory: true) }
    static var logFile: URL { support.appendingPathComponent("app.log") }

    static func prepare() {
        let manager = FileManager.default
        for folder in [support, downloads] {
            try? manager.createDirectory(at: folder, withIntermediateDirectories: true)
        }
        // 下载的歌随时可以重新下，不占 iCloud 备份的空间
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        var folder = downloads
        try? folder.setResourceValues(values)
    }
}


// 简单的日志：同时进系统日志和应用支持目录里的 app.log（测试时由 Scripts/collect.sh 取出来）。主线程和 Python 线程都会往里写
enum Log {
    private static let lock = NSLock()

    static func write(_ text: String) {
        NSLog("%@", text)
        guard let line = "\(ISO8601DateFormatter().string(from: Date())) \(text)\n".data(using: .utf8) else { return }
        let url = AppPaths.logFile
        let manager = FileManager.default
        lock.lock()
        defer { lock.unlock() }
        if !manager.fileExists(atPath: url.path) {
            manager.createFile(atPath: url.path, contents: nil)
        }
        guard let handle = try? FileHandle(forWritingTo: url) else { return }
        defer { _ = try? handle.close() }
        _ = try? handle.seekToEnd()
        _ = try? handle.write(contentsOf: line)
    }
}
