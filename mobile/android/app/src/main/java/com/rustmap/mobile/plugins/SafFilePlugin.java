package com.rustmap.mobile.plugins;

import android.app.Activity;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.util.Log;

import androidx.activity.result.ActivityResult;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Android SAF (Storage Access Framework) 文件读写插件。
 * 打开：ACTION_OPEN_DOCUMENT；保存：ACTION_CREATE_DOCUMENT / 已有 URI 直接覆盖写回。
 * 取消一律 resolve({canceled:true})，不 reject，前端静默返回。
 */
@CapacitorPlugin(name = "SafFile")
public class SafFilePlugin extends Plugin {
    private static final String TAG = "SafFilePlugin";
    private static final int MAX_BYTES = 64 * 1024 * 1024; // 防 OOM
    private final ExecutorService io = Executors.newSingleThreadExecutor();

    // ---------------- 打开 ----------------
    @PluginMethod()
    public void openFile(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        // 关键：.tmx 不在 Android MimeTypeMap 中，限制类型会导致文件灰掉，故用 */*
        intent.setType("*/*");
        intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                | Intent.FLAG_GRANT_READ_URI_PERMISSION
                | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        getActivity().runOnUiThread(() ->
                startActivityForResult(call, intent, "onOpenResult"));
    }

    @ActivityCallback
    private void onOpenResult(PluginCall call, ActivityResult result) {
        if (result.getResultCode() != Activity.RESULT_OK
                || result.getData() == null
                || result.getData().getData() == null) {
            JSObject r = new JSObject();
            r.put("canceled", true);
            call.resolve(r);
            return;
        }
        final Uri uri = result.getData().getData();
        io.execute(() -> {
            try {
                byte[] bytes = readAll(uri);
                String text = new String(stripBom(bytes), StandardCharsets.UTF_8);
                boolean writable = persistPermissions(uri);
                JSObject r = new JSObject();
                r.put("canceled", false);
                r.put("uri", uri.toString());
                r.put("name", displayName(uri));
                r.put("content", text);
                r.put("writable", writable);
                getActivity().runOnUiThread(() -> call.resolve(r));
            } catch (Exception e) {
                Log.e(TAG, "openFile failed", e);
                getActivity().runOnUiThread(() ->
                        call.reject("读取文件失败：" + safeMsg(e), "OPEN_FAILED", e));
            }
        });
    }

    // ---------------- 导入图集图片（可多选） ----------------
    @PluginMethod()
    public void openImages(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("image/*");
        intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        getActivity().runOnUiThread(() ->
                startActivityForResult(call, intent, "onImagesResult"));
    }

    @ActivityCallback
    private void onImagesResult(PluginCall call, ActivityResult result) {
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) {
            JSObject r = new JSObject();
            r.put("canceled", true);
            call.resolve(r);
            return;
        }
        List<Uri> uris = new ArrayList<>();
        if (result.getData().getClipData() != null) {
            for (int i = 0; i < result.getData().getClipData().getItemCount(); i++) {
                uris.add(result.getData().getClipData().getItemAt(i).getUri());
            }
        } else if (result.getData().getData() != null) {
            uris.add(result.getData().getData());
        }
        if (uris.isEmpty()) {
            JSObject r = new JSObject();
            r.put("canceled", true);
            call.resolve(r);
            return;
        }
        io.execute(() -> {
            try {
                JSArray files = new JSArray();
                for (Uri uri : uris) {
                    byte[] bytes = readAll(uri);
                    String mime = getContext().getContentResolver().getType(uri);
                    if (mime == null || mime.isEmpty()) mime = "image/png";
                    JSObject f = new JSObject();
                    f.put("name", displayName(uri));
                    f.put("data", "data:" + mime + ";base64," + Base64.encodeToString(bytes, Base64.NO_WRAP));
                    files.put(f);
                }
                JSObject r = new JSObject();
                r.put("canceled", false);
                r.put("files", files);
                getActivity().runOnUiThread(() -> call.resolve(r));
            } catch (Exception e) {
                Log.e(TAG, "openImages failed", e);
                getActivity().runOnUiThread(() ->
                        call.reject("读取图片失败：" + safeMsg(e), "IMAGE_FAILED", e));
            }
        });
    }

    // ---------------- 保存 ----------------
    @PluginMethod()
    public void saveFile(PluginCall call) {
        final String text = call.getString("text");
        if (text == null) {
            call.reject("缺少文件内容");
            return;
        }
        String uriStr = call.getString("uri");
        String suggested = call.getString("suggestedName", "地图.tmx");

        if (uriStr != null && !uriStr.isEmpty()) {
            // 已有关联文档：静默覆盖写回
            final Uri uri = Uri.parse(uriStr);
            io.execute(() -> writeTo(call, uri, text, false));
            return;
        }

        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        // octet-stream 避免部分 ROM 自动把 .tmx 改成 .xml
        intent.setType("application/octet-stream");
        intent.putExtra(Intent.EXTRA_TITLE, suggested);
        intent.addFlags(Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        getActivity().runOnUiThread(() ->
                startActivityForResult(call, intent, "onSaveResult"));
    }

    @ActivityCallback
    private void onSaveResult(PluginCall call, ActivityResult result) {
        if (result.getResultCode() != Activity.RESULT_OK
                || result.getData() == null
                || result.getData().getData() == null) {
            JSObject r = new JSObject();
            r.put("canceled", true);
            call.resolve(r);
            return;
        }
        final Uri uri = result.getData().getData();
        final String text = call.getString("text");
        if (text == null) {
            call.reject("文件内容已丢失，请重试", "WRITE_FAILED");
            return;
        }
        persistPermissions(uri);
        io.execute(() -> writeTo(call, uri, text, true));
    }

    // ---------------- 工具 ----------------
    private void writeTo(PluginCall call, Uri uri, String text, boolean created) {
        try {
            byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = getContext().getContentResolver().openOutputStream(uri, "wt")) {
                if (os == null) throw new IllegalStateException("无法写入该位置");
                os.write(bytes);
                os.flush();
            }
            JSObject r = new JSObject();
            r.put("canceled", false);
            r.put("uri", uri.toString());
            r.put("name", displayName(uri));
            r.put("written", true);
            r.put("mode", created ? "create" : "overwrite");
            getActivity().runOnUiThread(() -> call.resolve(r));
        } catch (Exception e) {
            Log.e(TAG, "saveFile failed", e);
            String code = (e instanceof SecurityException) ? "URI_PERMISSION_EXPIRED" : "WRITE_FAILED";
            getActivity().runOnUiThread(() ->
                    call.reject("写入失败：" + safeMsg(e), code, e));
        }
    }

    private byte[] readAll(Uri uri) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream in = getContext().getContentResolver().openInputStream(uri)) {
            if (in == null) throw new IllegalStateException("无法打开该文件");
            byte[] buf = new byte[64 * 1024];
            int n, total = 0;
            while ((n = in.read(buf)) != -1) {
                total += n;
                if (total > MAX_BYTES) throw new IllegalStateException("文件过大（上限 64MB）");
                out.write(buf, 0, n);
            }
        }
        return out.toByteArray();
    }

    private static byte[] stripBom(byte[] b) {
        if (b.length >= 3 && (b[0] & 0xFF) == 0xEF
                && (b[1] & 0xFF) == 0xBB && (b[2] & 0xFF) == 0xBF) {
            byte[] r = new byte[b.length - 3];
            System.arraycopy(b, 3, r, 0, r.length);
            return r;
        }
        return b;
    }

    private String displayName(Uri uri) {
        try (Cursor c = getContext().getContentResolver().query(
                uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (i >= 0) {
                    String name = c.getString(i);
                    if (name != null && !name.isEmpty()) return name;
                }
            }
        } catch (Exception ignored) {
        }
        String last = uri.getLastPathSegment();
        return last != null ? last : "地图.tmx";
    }

    /** 尽量持久化权限；返回是否拿到了可写权限 */
    private boolean persistPermissions(Uri uri) {
        boolean writable = false;
        try {
            getContext().getContentResolver().takePersistableUriPermission(
                    uri, Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            writable = true;
        } catch (Exception e1) {
            try {
                getContext().getContentResolver().takePersistableUriPermission(
                        uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception ignored) {
            }
        }
        return writable;
    }

    private static String safeMsg(Exception e) {
        String m = e.getMessage();
        return (m == null || m.isEmpty()) ? e.getClass().getSimpleName() : m;
    }
}
