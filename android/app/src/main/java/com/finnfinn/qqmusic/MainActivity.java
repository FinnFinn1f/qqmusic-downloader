package com.finnfinn.qqmusic;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import org.json.JSONObject;

/**
 * 整个界面是一个网页（assets/ui/index.html），业务逻辑在 Python（backend.py）。
 * 这里只做转接：网页调用 NativeBridge.call(方法名, 参数 JSON)，原样交给 Python 的 backend.handle，拿回结果 JSON。
 */
public class MainActivity extends Activity {
    private WebView web;
    private PyObject backend;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient());      // 页面里的链接一律留在本应用里
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage message) {    // 网页里的报错进日志，方便用 adb 排查
                Log.d("ui", message.lineNumber() + ": " + message.message());
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "NativeBridge");
        web.loadUrl("file:///android_asset/ui/index.html");
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) {
            web.goBack();                               // 比如从专辑曲目退回搜索结果
        } else {
            moveTaskToBack(true);                       // 回到桌面而不是结束进程，正在进行的下载还能继续
        }
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        web = null;
        super.onDestroy();
    }

    /** 网页通过 addJavascriptInterface 调用；这些方法跑在 WebView 自己的后台线程上，不会卡住界面线程。 */
    private final class Bridge {
        @JavascriptInterface
        public String call(String method, String argsJson) {
            try {
                return module().callAttr("handle", method, argsJson).toString();
            } catch (RuntimeException e) {              // Python 那边没接住的异常，也让网页能看到原因
                return "{\"ok\":false,\"error\":" + JSONObject.quote(e.toString()) + "}";
            }
        }

        private PyObject module() {
            if (backend == null) {                      // 延迟到第一次调用：导入失败时能把报错显示在网页上，而不是直接闪退
                backend = Python.getInstance().getModule("backend");
            }
            return backend;
        }
    }
}
