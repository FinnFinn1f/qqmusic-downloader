// iOS 版的桥。页面调用 NativeBridge.call(方法名, 参数 JSON 字符串) 时，经 prompt() 同步交给 Swift
// （WKUIDelegate 把这个 prompt 截下来，不会弹输入框），Swift 原样转给 Python 的 backend.handle，
// 返回的字符串就是 prompt() 的返回值。安卓上对应的是 addJavascriptInterface，对页面来说用法完全一样。
(function () {
  'use strict';
  window.NativePlatform = 'ios';
  window.NativeBridge = {
    call: function (method, argsJson) {
      var reply = prompt(JSON.stringify({ method: String(method), args: argsJson === undefined ? '{}' : String(argsJson) }));
      if (typeof reply !== 'string') {
        return JSON.stringify({ ok: false, error: 'The native bridge returned nothing' });
      }
      return reply;
    }
  };
})();
