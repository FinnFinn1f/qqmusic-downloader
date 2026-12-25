#import "PythonBridge.h"
#import <Python.h>
#include <string.h>

// 嵌入 Python：应用启动时初始化一次解释器并导入 backend，之后每次调用都转给 backend.handle。
// 启动的做法照 CPython 文档「Using Python on iOS」和 BeeWare 的参考实现：隔离配置、UTF-8 模式、不写字节码、
// 手动指定标准库和 app 目录。

static PyObject *s_backend = NULL;   // backend 模块；启动之后不再变，调用时持有 GIL 就能放心用
static NSString *s_failure = nil;    // 启动失败的原因
static int s_started = 0;

// 配置到一半出错：释放配置、记下原因并返回。参数用 ... 接收，因为里面可能带逗号
// 这里的 config.use_system_logger 是 Python 3.14 才有的；换运行时版本时要留意
#define FAIL_CONFIG(...) do { PyConfig_Clear(&config); s_failure = (__VA_ARGS__); return s_failure; } while (0)


static NSString *errorJSON(NSString *text) {
    NSDictionary *reply = @{@"ok": @NO, @"error": text ?: @"unknown error"};
    NSData *data = [NSJSONSerialization dataWithJSONObject:reply options:0 error:nil];
    return data ? ([[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] ?: @"{\"ok\":false}") : @"{\"ok\":false}";
}


// 把当前没处理的异常格式化成文字（调用前 Python 里有异常，返回后异常被清掉）
static NSString *lastTraceback(void) {
    PyObject *type = NULL, *value = NULL, *traceback = NULL;
    PyErr_Fetch(&type, &value, &traceback);
    PyErr_NormalizeException(&type, &value, &traceback);
    NSMutableString *text = [NSMutableString string];
    PyObject *module = type ? PyImport_ImportModule("traceback") : NULL;
    PyObject *lines = module ? PyObject_CallMethod(module, "format_exception", "OOO", type,
                                                    value ? value : Py_None, traceback ? traceback : Py_None) : NULL;
    if (lines && PyList_Check(lines)) {
        for (Py_ssize_t i = 0; i < PyList_GET_SIZE(lines); i++) {
            const char *utf8 = PyUnicode_AsUTF8(PyList_GET_ITEM(lines, i));
            if (utf8) {
                [text appendFormat:@"%s", utf8];
            }
        }
    }
    Py_XDECREF(lines);
    Py_XDECREF(module);
    Py_XDECREF(type);
    Py_XDECREF(value);
    Py_XDECREF(traceback);
    PyErr_Clear();
    return text.length ? text : @"unknown Python error";
}


// ios_host.system_language()：手机的系统语言，取语言代码（zh-Hans-CN -> zh），backend 在「跟随系统」时调用
static PyObject *hostSystemLanguage(PyObject *self, PyObject *unused) {
    NSString *code = NSLocale.preferredLanguages.firstObject ?: @"en";
    code = [code componentsSeparatedByString:@"-"].firstObject ?: code;
    const char *utf8 = code.UTF8String;
    return PyUnicode_DecodeUTF8(utf8, (Py_ssize_t)strlen(utf8), NULL);
}


static PyMethodDef hostMethods[] = {
    {"system_language", hostSystemLanguage, METH_NOARGS, "The system language as a two-letter code, e.g. zh or en."},
    {NULL, NULL, 0, NULL}
};


NSString *PythonStart(NSString *home, NSString *appPath, NSString *supportPath, NSString *documents) {
    if (s_started) {
        return nil;
    }
    PyPreConfig preconfig;
    PyConfig config;
    PyStatus status;

    // 环境变量要在解释器启动之前设好：backend 靠 HOME 找它的文件；iOS 上的 Python 用自带的 OpenSSL，
    // 没有系统证书可用，要把随应用带的 Mozilla 证书包（app/cacert.pem）指给它；iOS 不带 LANG，Python 靠它定 locale
    setenv("HOME", supportPath.UTF8String, 1);
    setenv("SSL_CERT_FILE", [appPath stringByAppendingPathComponent:@"cacert.pem"].UTF8String, 1);
    setenv("LANG", [[NSString stringWithFormat:@"%@.UTF-8", NSLocale.currentLocale.localeIdentifier] UTF8String], 1);

    PyPreConfig_InitIsolatedConfig(&preconfig);
    preconfig.utf8_mode = 1;
    preconfig.configure_locale = 1;
    status = Py_PreInitialize(&preconfig);
    if (PyStatus_Exception(status)) {
        s_failure = [NSString stringWithFormat:@"Python couldn't be pre-initialized: %s", status.err_msg ?: "unknown error"];
        return s_failure;
    }

    PyConfig_InitIsolatedConfig(&config);
    config.buffered_stdio = 0;            // 应用包签过名，不能往里写字节码；日志不缓冲，出了问题马上能看到
    config.write_bytecode = 0;
    config.install_signal_handlers = 1;
    config.use_system_logger = 1;         // Python 的输出进系统日志（模拟器上用 log 命令能看到）
    config.module_search_paths_set = 1;   // 搜索路径全靠自己给

    wchar_t *wide = Py_DecodeLocale(home.UTF8String, NULL);
    status = wide ? PyConfig_SetString(&config, &config.home, wide) : PyStatus_NoMemory();
    PyMem_RawFree(wide);
    if (PyStatus_Exception(status)) {
        FAIL_CONFIG([NSString stringWithFormat:@"Couldn't set the Python home: %s", status.err_msg ?: "unknown error"]);
    }

    status = PyConfig_Read(&config);
    if (PyStatus_Exception(status)) {
        FAIL_CONFIG([NSString stringWithFormat:@"Couldn't read the Python config: %s", status.err_msg ?: "unknown error"]);
    }

    // 搜索路径：标准库（python/lib/python3.x）、它的二进制模块（…/lib-dynload）、应用自己的代码（app）
    NSString *lib = [home stringByAppendingPathComponent:@"lib"];
    NSString *stdlib = nil;
    for (NSString *name in [NSFileManager.defaultManager contentsOfDirectoryAtPath:lib error:nil]) {
        if ([name hasPrefix:@"python"]) {
            stdlib = [lib stringByAppendingPathComponent:name];
            break;
        }
    }
    if (!stdlib) {
        FAIL_CONFIG(@"The Python runtime is incomplete: no standard library folder was found");
    }
    for (NSString *path in @[stdlib, [stdlib stringByAppendingPathComponent:@"lib-dynload"], appPath]) {
        wchar_t *item = Py_DecodeLocale(path.UTF8String, NULL);
        status = item ? PyWideStringList_Append(&config.module_search_paths, item) : PyStatus_NoMemory();
        PyMem_RawFree(item);
        if (PyStatus_Exception(status)) {
            FAIL_CONFIG([NSString stringWithFormat:@"Couldn't set the module search path: %s", status.err_msg ?: "unknown error"]);
        }
    }

    status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) {
        s_failure = [NSString stringWithFormat:@"Python couldn't be initialized: %s", status.err_msg ?: "unknown error"];
        return s_failure;
    }

    // ios_host 模块：backend 通过它拿文稿目录和系统语言。它不是文件，是这里现建的。
    // 用带 Ref 的这个：它返回自己持有的引用。不带 Ref 的 PyImport_AddModule 返回的是借来的引用，不能拿来减，
    // 减了模块会被提前回收，backend 导入时拿到的是一块已经不成立的内存
    PyObject *host = PyImport_AddModuleRef("ios_host");
    int ok = host != NULL;
    if (ok) {
        ok = PyModule_AddStringConstant(host, "documents_dir", documents.UTF8String) == 0;
    }
    if (ok) {
        ok = PyModule_AddFunctions(host, hostMethods) == 0;
    }
    if (!ok) {
        Py_XDECREF(host);
        s_failure = lastTraceback();
        return s_failure;
    }

    s_backend = PyImport_ImportModule("backend");
    if (!s_backend) {
        Py_XDECREF(host);
        s_failure = lastTraceback();
        return s_failure;
    }
    // 自检：backend 里的 ios_host 必须就是这里建的那个，文稿目录也要和传进来的一致。对不上的话下载下来的歌没地方放，
    // 与其让它悄悄地坏着，不如在这里就报「启动失败」，原因会进日志
    PyObject *seen = PyObject_GetAttrString(s_backend, "ios_host");           // 下面几个都是新的引用，用完要减
    PyObject *folder = seen ? PyObject_GetAttrString(seen, "documents_dir") : NULL;
    const char *utf8 = folder ? PyUnicode_AsUTF8(folder) : NULL;
    if (seen != host || !utf8 || strcmp(utf8, documents.UTF8String) != 0) {
        PyErr_Clear();
        s_failure = [NSString stringWithFormat:@"ios_host didn't reach backend intact (its documents_dir is %s)",
                     utf8 ? utf8 : "missing"];
    }
    Py_XDECREF(folder);
    Py_XDECREF(seen);
    Py_XDECREF(host);
    if (s_failure) {
        return s_failure;
    }
    PyEval_SaveThread();                  // 放掉 GIL：之后的调用和 backend 自己开的线程都各自用 PyGILState_Ensure 去拿
    s_started = 1;
    return nil;
}


NSString *PythonCall(NSString *method, NSString *argumentsJSON) {
    if (!s_started) {
        return errorJSON(s_failure ?: @"Python hasn't been started");
    }
    PyGILState_STATE gstate = PyGILState_Ensure();
    PyObject *result = PyObject_CallMethod(s_backend, "handle", "ss", method.UTF8String, argumentsJSON.UTF8String);
    NSString *reply;
    if (result) {
        const char *utf8 = PyUnicode_AsUTF8(result);
        reply = utf8 ? [NSString stringWithUTF8String:utf8] : errorJSON(@"backend.handle didn't return text");
        if (!utf8) {
            PyErr_Clear();
        }
        Py_DECREF(result);
    } else {
        reply = errorJSON(lastTraceback());
    }
    PyGILState_Release(gstate);
    return reply;
}
