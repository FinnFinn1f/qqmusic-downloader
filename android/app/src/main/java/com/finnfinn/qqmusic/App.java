package com.finnfinn.qqmusic;

import android.content.Context;

import com.chaquo.python.android.PyApplication;

/** 应用的入口类：PyApplication 负责启动 Python；这里顺便存下全局 Context，Saver 要用。 */
public class App extends PyApplication {
    static Context ctx;

    @Override
    public void onCreate() {
        super.onCreate();
        ctx = getApplicationContext();
    }
}
