package com.sdstudio.mobile;

import java.util.Locale;

/** Shared UI text helper for Android native dialogs, diagnostics, and offline proxy errors. */
final class UiText {

    private static volatile String locale = defaultLocale();

    private UiText() {}

    static void setLocale(String value) {
        if ("zh".equals(value) || "ja".equals(value) || "en".equals(value)) {
            locale = value;
        }
    }

    static String locale() {
        return locale;
    }

    static String t(String zh, String ja, String en) {
        String current = locale;
        if ("zh".equals(current)) return zh;
        if ("ja".equals(current)) return ja;
        return en;
    }

    private static String defaultLocale() {
        String lang = Locale.getDefault().getLanguage();
        if ("zh".equals(lang)) return "zh";
        if ("ja".equals(lang)) return "ja";
        return "en";
    }
}
