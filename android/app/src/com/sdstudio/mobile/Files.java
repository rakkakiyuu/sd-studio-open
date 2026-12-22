package com.sdstudio.mobile;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Environment;
import android.provider.MediaStore;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocketFactory;

/* Download and save images through MediaStore into the system gallery, which needs no storage permission on Android 10 and later. */
final class Files {

    private Files() {
    }

    static HttpURLConnection open(String url, SSLSocketFactory factory) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
        if (factory != null && conn instanceof HttpsURLConnection) {
            ((HttpsURLConnection) conn).setSSLSocketFactory(factory);
        }
        conn.setConnectTimeout(8000);
        conn.setReadTimeout(60000);
        conn.setInstanceFollowRedirects(true);
        return conn;
    }

    /* Saves an image to the Gallery / SD Studio album and returns its Uri in the album. */
    static Uri saveImage(Context context, String url, SSLSocketFactory factory) throws Exception {
        HttpURLConnection conn = open(url, factory);
        if (conn.getResponseCode() >= 400) {
            throw new IllegalStateException("HTTP " + conn.getResponseCode());
        }
        String type = conn.getContentType();
        if (type == null || !type.startsWith("image/")) {
            type = "image/jpeg";
        }
        String name = "sd-" + System.currentTimeMillis() + "-" + java.util.UUID.randomUUID().toString().substring(0,8) + extension(type);

        ContentValues values = new ContentValues();
        values.put(MediaStore.Images.Media.DISPLAY_NAME, name);
        values.put(MediaStore.Images.Media.MIME_TYPE, type);
        values.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/SD Studio");
        values.put(MediaStore.Images.Media.IS_PENDING, 1);

        ContentResolver resolver = context.getContentResolver();
        Uri target = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values);
        if (target == null) {
            conn.disconnect();
            throw new IllegalStateException(UiText.t("系统相册不让写", "システムアルバムに書き込めません", "Cannot write to system gallery"));
        }
        try (InputStream in = conn.getInputStream();
             OutputStream out = resolver.openOutputStream(target)) {
            if (out == null) {
                throw new IllegalStateException(UiText.t("系统相册不让写", "システムアルバムに書き込めません", "Cannot write to system gallery"));
            }
            copy(in, out);
        } catch (Exception error) {
            resolver.delete(target, null, null);
            throw error;
        } finally {
            conn.disconnect();
        }

        ContentValues done = new ContentValues();
        done.put(MediaStore.Images.Media.IS_PENDING, 0);
        resolver.update(target, done, null, null);
        return target;
    }

    /* On explicit user save, export original private gallery images byte-for-byte to the system gallery. */
    static Uri saveImage(Context context, File file, String type) throws Exception {
        ContentValues values = new ContentValues();
        values.put(MediaStore.Images.Media.DISPLAY_NAME,"sd-"+System.currentTimeMillis()+"-"+java.util.UUID.randomUUID().toString().substring(0,8)+extension(type));
        values.put(MediaStore.Images.Media.MIME_TYPE,type);
        values.put(MediaStore.Images.Media.RELATIVE_PATH,Environment.DIRECTORY_PICTURES+"/SD Studio");
        values.put(MediaStore.Images.Media.IS_PENDING,1);
        ContentResolver resolver=context.getContentResolver();
        Uri target=resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI,values);
        if(target==null)throw new IllegalStateException(UiText.t("系统相册不让写", "システムアルバムに書き込めません", "Cannot write to system gallery"));
        try(java.io.FileInputStream input=new java.io.FileInputStream(file);OutputStream out=resolver.openOutputStream(target)){
            if(out==null)throw new IllegalStateException(UiText.t("系统相册不让写", "システムアルバムに書き込めません", "Cannot write to system gallery"));copy(input,out);
        }catch(Exception error){resolver.delete(target,null,null);throw error;}
        ContentValues done=new ContentValues();done.put(MediaStore.Images.Media.IS_PENDING,0);resolver.update(target,done,null,null);
        return target;
    }

    static Uri saveDownload(Context context, File file, String type) throws Exception {
        ContentValues values=new ContentValues();
        values.put(MediaStore.Downloads.DISPLAY_NAME,file.getName());values.put(MediaStore.Downloads.MIME_TYPE,type);
        values.put(MediaStore.Downloads.RELATIVE_PATH,Environment.DIRECTORY_DOWNLOADS+"/SD Studio");values.put(MediaStore.Downloads.IS_PENDING,1);
        ContentResolver resolver=context.getContentResolver();Uri target=resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,values);
        if(target==null)throw new IllegalStateException(UiText.t("系统下载目录不让写", "ダウンロードフォルダーに書き込めません", "Cannot write to Downloads folder"));
        try(java.io.FileInputStream input=new java.io.FileInputStream(file);OutputStream out=resolver.openOutputStream(target)){
            if(out==null)throw new IllegalStateException(UiText.t("系统下载目录不让写", "ダウンロードフォルダーに書き込めません", "Cannot write to Downloads folder"));copy(input,out);
        }catch(Exception error){resolver.delete(target,null,null);throw error;}
        ContentValues done=new ContentValues();done.put(MediaStore.Downloads.IS_PENDING,0);resolver.update(target,done,null,null);return target;
    }

    /* Download to the cache directory used by shell self-update. */
    static File download(Context context, String url, SSLSocketFactory factory, String name)
            throws Exception {
        HttpURLConnection conn = open(url, factory);
        if (conn.getResponseCode() >= 400) {
            throw new IllegalStateException("HTTP " + conn.getResponseCode());
        }
        File file = new File(context.getCacheDir(), name);
        try (InputStream in = conn.getInputStream();
             OutputStream out = new FileOutputStream(file)) {
            copy(in, out);
        } finally {
            conn.disconnect();
        }
        return file;
    }

    private static void copy(InputStream in, OutputStream out) throws Exception {
        byte[] chunk = new byte[131072];
        int count;
        while ((count = in.read(chunk)) > 0) {
            out.write(chunk, 0, count);
        }
        out.flush();
    }

    private static String extension(String type) {
        if (type.contains("png")) {
            return ".png";
        }
        if (type.contains("webp")) {
            return ".webp";
        }
        return ".jpg";
    }
}
