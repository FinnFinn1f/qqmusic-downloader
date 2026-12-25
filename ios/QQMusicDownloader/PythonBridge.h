#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

// Swift 界面和 Python 之间只有这两个函数。

// 启动 Python 并导入 backend。
// home         应用包里的 python 目录（标准库）
// appPath      应用包里的 app 目录（backend.py、qqmusic.py、cacert.pem）
// supportPath  给 backend 当 HOME（设置、Cookie、临时文件都放在这里）
// documents    「文件」App 里能看到的文稿目录，下载的歌放这里
// 成功返回 nil；失败返回原因，之后每次 PythonCall 都把它包成 {"ok": false, "error": …} 返回。
NSString * _Nullable PythonStart(NSString *home, NSString *appPath, NSString *supportPath, NSString *documents);

// 调 backend.handle(方法名, 参数 JSON 字符串)，返回结果 JSON 字符串。Python 那边没接住的异常也包成 {"ok": false}，不会返回 nil。
NSString *PythonCall(NSString *method, NSString *argumentsJSON);

NS_ASSUME_NONNULL_END
