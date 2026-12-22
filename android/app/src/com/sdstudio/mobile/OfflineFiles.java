package com.sdstudio.mobile;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.security.MessageDigest;

/* Save original images byte for byte and replace the official file only when both length and SHA-256 match. */
final class OfflineFiles {
    private OfflineFiles() {}

    static String hex(byte[] data) {
        StringBuilder out = new StringBuilder();
        for (byte value : data) out.append(String.format("%02x", value & 255));
        return out.toString();
    }

    static void install(InputStream input, File target, String expectedHash, long expectedSize)
            throws Exception {
        if (!expectedHash.matches("[0-9a-f]{64}") || expectedSize <= 0)
            throw new IOException(UiText.t("原图校验信息无效", "原画像の検証情報が無効です", "Invalid original image checksum metadata"));
        File parent = target.getParentFile();
        if (!parent.isDirectory() && !parent.mkdirs()) throw new IOException(UiText.t("无法创建本地图库", "ローカルギャラリーを作成できません", "Could not create local gallery folder"));
        if (parent.getUsableSpace() < expectedSize + 128L * 1024 * 1024)
            throw new IOException(UiText.t("手机可用空间不足，已暂停原图同步", "端末の空き容量が不足しているため原画像の同期を一時停止しました", "Low phone storage; original image sync paused"));
        File part = new File(parent, target.getName() + ".part");
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        long size = 0;
        try {
            try (FileOutputStream output = new FileOutputStream(part)) {
                byte[] chunk = new byte[131072];
                int count;
                while ((count = input.read(chunk)) != -1) {
                    if (Thread.currentThread().isInterrupted()) throw new IOException(UiText.t("同步已暂停", "同期を一時停止しました", "Sync paused"));
                    size += count;
                    if (size > expectedSize) throw new IOException(UiText.t("原图长度超出预期", "原画像サイズが予想を超えました", "Original image size exceeded expected length"));
                    output.write(chunk, 0, count);
                    hash.update(chunk, 0, count);
                }
                output.getFD().sync();
            }
            if (size != expectedSize || !hex(hash.digest()).equals(expectedHash))
                throw new IOException(UiText.t("原图未完整传输，稍后重新同步", "原画像の転送が不完全でした。後で再同期します", "Original image transfer incomplete; will retry sync"));
            // Final files are named by content hash; unfinished files stay invisible.
            if (target.exists()) {
                if (!target.delete()) throw new IOException(UiText.t("无法更新本地原图", "ローカル原画像を更新できません", "Could not update local original image"));
            }
            if (!part.renameTo(target)) throw new IOException(UiText.t("无法提交本地原图", "ローカル原画像を保存できません", "Could not commit local original image"));
        } finally {
            if (part.exists()) part.delete();
        }
    }

    static String sha256(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (FileInputStream input = new FileInputStream(file)) {
            byte[] chunk = new byte[131072]; int count;
            while ((count = input.read(chunk)) != -1) digest.update(chunk, 0, count);
        }
        return hex(digest.digest());
    }
}
