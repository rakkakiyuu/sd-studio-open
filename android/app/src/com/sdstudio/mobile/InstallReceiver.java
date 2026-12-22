package com.sdstudio.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.widget.Toast;

/* Collect installation results, either showing the system confirm-install prompt or clearly explaining the failure. */
public class InstallReceiver extends BroadcastReceiver {

    static final String ACTION = "com.sdstudio.mobile.INSTALL_RESULT";
    static final String EXTRA_TARGET_VERSION = "com.sdstudio.mobile.TARGET_VERSION";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!ACTION.equals(intent.getAction()) || !intent.hasExtra(PackageInstaller.EXTRA_STATUS)) return;
        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, Integer.MIN_VALUE);
        if (status == Integer.MIN_VALUE || status == PackageInstaller.STATUS_SUCCESS) return;
        long targetVersion = intent.getLongExtra(EXTRA_TARGET_VERSION, 0);
        if (targetVersion > 0 && installedVersion(context) >= targetVersion) return;
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) {
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                context.startActivity(confirm);
            }
            return;
        }
        String message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
        String reason = message == null || message.trim().isEmpty()
                ? UiText.t("系统状态码 ", "システム状態コード ", "System status code ") + status : message;
        String prefix = status == PackageInstaller.STATUS_FAILURE_ABORTED
                ? UiText.t("安装已中止：", "インストールが中止されました：", "Installation aborted: ")
                : UiText.t("安装失败：", "インストールに失敗しました：", "Installation failed: ");
        Toast.makeText(context, prefix + reason, Toast.LENGTH_LONG).show();
    }

    private static long installedVersion(Context context) {
        try {
            return context.getPackageManager().getPackageInfo(context.getPackageName(), 0).getLongVersionCode();
        } catch (PackageManager.NameNotFoundException ignored) {
            return 0;
        }
    }
}
