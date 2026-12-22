package com.sdstudio.mobile;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/* Loads local resources through AssetManager first and falls back to the signed file in the installed package when it is unreadable. */
final class LocalAssets {
    private LocalAssets() {}
    static InputStream open(Context context,String path)throws IOException {
        if(path.startsWith("/")||path.contains("..")||path.contains("\\"))throw new IOException(UiText.t("资源路径无效", "リソースパスが無効です", "Invalid asset path"));
        IOException first=null;
        // Legacy Windows packager wrote backslashes in ZIP paths; read standard Android paths first, then fall back to legacy names, and the new packager normalizes all asset names to forward slashes.
        String legacyPath=path.replace('/','\\');
        try {return context.getAssets().open(path);}
        catch(IOException|RuntimeException error){first=new IOException(UiText.t("AssetManager 无法读取 ", "AssetManager が読み込めません: ", "AssetManager could not read ")+path,error);}
        if(!legacyPath.equals(path)) {
            try {return context.getAssets().open(legacyPath);}
            catch(IOException|RuntimeException error){first=new IOException(UiText.t("AssetManager 无法读取 ", "AssetManager が読み込めません: ", "AssetManager could not read ")+legacyPath,error);}
        }
        ApplicationInfo app=context.getApplicationInfo();
        ArrayList<String> packages=new ArrayList<>();
        if(app.sourceDir!=null)packages.add(app.sourceDir);
        if(app.splitSourceDirs!=null)java.util.Collections.addAll(packages,app.splitSourceDirs);
        for(String apk:packages) {
            ZipFile zip=null;
            try {
                zip=new ZipFile(apk);
                ZipEntry entry=zip.getEntry("assets/"+path);
                if(entry==null)entry=zip.getEntry("assets/"+legacyPath);
                if(entry==null){zip.close();continue;}
                InputStream stream=zip.getInputStream(entry);final ZipFile owner=zip;
                return new FilterInputStream(stream){
                    @Override public void close()throws IOException {try{super.close();}finally{owner.close();}}
                };
            }catch(IOException error){
                first=new IOException(UiText.t("安装包无法读取 ", "APK を読み込めません: ", "Could not read APK ")+apk,error);
                if(zip!=null)try{zip.close();}catch(IOException ignored){}
            }
        }
        throw new IOException(UiText.t("安装包资源无法读取：", "APK リソースを読み込めません：", "Could not read APK asset: ")+path,first);
    }
}
