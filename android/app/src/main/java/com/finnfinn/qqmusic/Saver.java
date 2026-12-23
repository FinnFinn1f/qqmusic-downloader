package com.finnfinn.qqmusic;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * 把下载好的文件搬进公开的「下载/qqmusic」目录。
 * 走 MediaStore，所以 Android 10 起不需要任何存储权限。Python 那边用 jclass("com.finnfinn.qqmusic.Saver") 调用。
 */
public class Saver {
    static final String ROOT = Environment.DIRECTORY_DOWNLOADS + "/qqmusic";

    /** 成功返回空串，失败返回原因。subdir 为空就放在 qqmusic 根目录下（专辑会建自己的子目录）。 */
    public static String saveToDownloads(String srcPath, String displayName, String mime, String subdir) {
        Context ctx = App.ctx;
        if (ctx == null) {
            return "应用还没初始化完";
        }
        File src = new File(srcPath);
        if (!src.isFile()) {
            return "文件不存在：" + srcPath;
        }
        ContentResolver resolver = ctx.getContentResolver();
        ContentValues values = new ContentValues();
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, displayName);
        values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        values.put(MediaStore.MediaColumns.RELATIVE_PATH,
                subdir == null || subdir.isEmpty() ? ROOT : ROOT + "/" + subdir);
        values.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri uri = null;
        try {
            uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (uri == null) {
                return "没法在「下载」目录里创建 " + displayName;
            }
            try (InputStream in = new FileInputStream(src);
                 OutputStream out = resolver.openOutputStream(uri)) {
                if (out == null) {
                    throw new IOException("打不开输出流");
                }
                byte[] buffer = new byte[1 << 16];
                int n;
                while ((n = in.read(buffer)) > 0) {
                    out.write(buffer, 0, n);
                }
                out.flush();
            }
            // 写完才取消「待定」标记，这时文件才会真正出现在「下载」目录里
            values.clear();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            resolver.update(uri, values, null, null);
            return "";
        } catch (IOException | RuntimeException e) {
            if (uri != null) {
                resolver.delete(uri, null, null);
            }
            return e.toString();
        }
    }
}
