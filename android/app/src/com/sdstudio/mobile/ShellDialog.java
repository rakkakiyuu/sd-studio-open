package com.sdstudio.mobile;

import android.app.Activity;
import android.app.Dialog;
import android.app.AlertDialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.text.TextUtils;
import android.text.method.ScrollingMovementMethod;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.EditText;
import android.widget.Button;

/* Shared in-shell dialog with dark rounded cards and one title, body, and button hierarchy matching the generator workspace palette; used for long-press save, gallery multi-select download and delete confirmations, and client update checks, using only native controls and no third-party dependencies. */
final class ShellDialog {

    /* Button action; null means clicking only closes the dialog. */
    interface Action {
        void run();
    }

    private static final int SURFACE = 0xff202020;
    private static final int STROKE = 0x33ffffff;
    private static final int TITLE_COLOR = 0xfff5f5f5;
    private static final int MESSAGE_COLOR = 0xffd4d4d4;
    private static final int ACCENT = 0xffc2a4f6;
    private static final int ACCENT_TEXT = 0xff151515;
    private static final int QUIET = 0xffb5b5b5;

    private ShellDialog() {
    }

    /* Single-button prompt. */
    static Dialog alert(Activity activity, String title, String message,
                        String positive, Action onPositive) {
        return show(activity, title, message, positive, onPositive, null, null, null);
    }

    /* Two-button confirmation with the emphasized action on the right and Cancel on the left. */
    static Dialog confirm(Activity activity, String title, String message,
                          String positive, Action onPositive,
                          String negative, Action onNegative) {
        return show(activity, title, message, positive, onPositive, negative, onNegative, null);
    }

    static Dialog show(Activity activity, String title, String message,
                       String positive, final Action onPositive,
                       String negative, final Action onNegative,
                       final Action onCancel) {
        final Dialog dialog = new Dialog(activity, android.R.style.Theme_Material_Dialog_NoActionBar);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCancelable(true);
        dialog.setCanceledOnTouchOutside(true);

        FrameLayout outer = new FrameLayout(activity);
        outer.setClipToPadding(false);
        LinearLayout card = new LinearLayout(activity);
        card.setTag("sd-dialog-card");
        card.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(activity, 22);
        card.setPadding(padding, padding, padding, dp(activity, 14));
        GradientDrawable background = new GradientDrawable();
        boolean dark = dark(activity);
        background.setColor(dark ? SURFACE : 0xffffffff);
        background.setCornerRadius(dp(activity, 20));
        background.setStroke(Math.max(1, dp(activity, 1)), dark ? STROKE : 0xffe4ddec);
        card.setBackground(background);
        card.setElevation(dp(activity, 16));
        outer.addView(card, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        if (!TextUtils.isEmpty(title)) {
            TextView heading = new TextView(activity);
            heading.setText(title);
            heading.setTextColor(dark ? TITLE_COLOR : 0xff29262e);
            heading.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
            heading.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            heading.setGravity(Gravity.START);
            card.addView(heading, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        }

        if (!TextUtils.isEmpty(message)) {
            TextView body = new TextView(activity);
            body.setTextColor(dark ? MESSAGE_COLOR : 0xff706779);
            body.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            body.setLineSpacing(dp(activity, 4), 1f);
            // JS confirm text can be long, such as batch delete including import image notes; cap its height with scrolling so the card does not overflow the screen.
            body.setMaxHeight(Math.round(activity.getResources().getDisplayMetrics().heightPixels * .52f));
            body.setVerticalScrollBarEnabled(true);
            body.setMovementMethod(ScrollingMovementMethod.getInstance());
            body.setText(message);
            LinearLayout.LayoutParams bodyParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            bodyParams.topMargin = dp(activity, 10);
            card.addView(body, bodyParams);
        }

        if (positive != null || negative != null) {
            LinearLayout row = new LinearLayout(activity);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
            LinearLayout.LayoutParams rowParams = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            rowParams.topMargin = dp(activity, 16);
            final boolean[] settled = {false};
            if (negative != null) {
                row.addView(button(activity, negative, false, onNegative, dialog, settled),
                        buttonParams(activity, false));
            }
            if (positive != null) {
                row.addView(button(activity, positive, true, onPositive, dialog, settled),
                        buttonParams(activity, true));
            }
            card.addView(row, rowParams);
        }

        if (onCancel != null) {
            dialog.setOnCancelListener(target -> onCancel.run());
        }
        dialog.setContentView(outer);
        Window window = dialog.getWindow();
        if (window != null) {
            window.setWindowAnimations(R.style.StudioDialogMotion);
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            window.setDimAmount(.62f);
            window.setGravity(Gravity.CENTER);
        }
        dialog.setOnShowListener(target -> {
            Window shown = dialog.getWindow();
            if (shown == null) return;
            int screen = activity.getResources().getDisplayMetrics().widthPixels;
            int width = Math.min(screen - dp(activity, 40), dp(activity, 460));
            shown.setLayout(Math.max(dp(activity, 260), width), ViewGroup.LayoutParams.WRAP_CONTENT);
        });
        return dialog;
    }

    private static LinearLayout.LayoutParams buttonParams(Activity activity, boolean accent) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 44));
        params.leftMargin = dp(activity, accent ? 8 : 0);
        return params;
    }

    private static TextView button(final Activity activity, String label, boolean accent,
                                   final Action action, final Dialog dialog, final boolean[] settled) {
        TextView view = new TextView(activity);
        view.setText(label);
        view.setGravity(Gravity.CENTER);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        view.setMinWidth(dp(activity, 76));
        view.setPadding(dp(activity, 18), 0, dp(activity, 18), 0);
        view.setClickable(true);
        view.setFocusable(true);
        view.setContentDescription(label);
        if (accent) {
            GradientDrawable shape = new GradientDrawable();
            shape.setColor(dark(activity) ? ACCENT : 0xff7c3aed);
            shape.setCornerRadius(dp(activity, 12));
            view.setBackground(shape);
            view.setTextColor(dark(activity) ? ACCENT_TEXT : Color.WHITE);
            view.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        } else {
            view.setTextColor(dark(activity) ? QUIET : 0xff706779);
        }
        view.setOnClickListener(target -> {
            if (settled[0]) return;
            settled[0] = true;
            dialog.dismiss();
            if (action != null) action.run();
        });
        return view;
    }

    private static boolean dark(Activity activity) {
        if (activity instanceof MainActivity) return ((MainActivity) activity).usesDarkUi();
        return (activity.getResources().getConfiguration().uiMode & 0x30) == 0x20;
    }

    interface Choice { void choose(int index); }

    static Dialog choices(Activity activity, String title, String[] labels, Choice action, String back) {
        Dialog dialog=show(activity,title,null,null,null,back,null,null);
        LinearLayout card=dialog.getWindow().getDecorView().findViewWithTag("sd-dialog-card");
        for (int i=0; i<labels.length; i++) {
            final int index=i;
            TextView row=new TextView(activity);
            row.setText(labels[i]+"  ›"); row.setContentDescription(labels[i]);
            row.setTextColor(dark(activity)?TITLE_COLOR:0xff29262e);
            row.setTextSize(14); row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(activity,14),0,dp(activity,14),0);
            GradientDrawable shape=new GradientDrawable();
            shape.setColor(dark(activity)?0xff292929:0xfff5f1fa); shape.setCornerRadius(dp(activity,12));
            row.setBackground(shape); row.setClickable(true); row.setFocusable(true);
            row.setOnClickListener(view->{dialog.dismiss();action.choose(index);});
            LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1,dp(activity,48));
            params.topMargin=dp(activity,8); card.addView(row,i+1,params);
        }
        return dialog;
    }

    static void showAlert(AlertDialog dialog) {
        Window window = dialog.getWindow();
        if (window != null) window.setWindowAnimations(R.style.StudioDialogMotion);
        dialog.show();
    }

    /* Preserve the pairing form input validation and three-button behavior with unified styling, called after show. */
    static void styleForm(Activity activity, AlertDialog dialog) {
        Window window=dialog.getWindow();
        if (window==null) return;
        boolean dark=dark(activity);
        GradientDrawable surface=new GradientDrawable();
        surface.setColor(dark?SURFACE:Color.WHITE); surface.setCornerRadius(dp(activity,20));
        surface.setStroke(dp(activity,1),dark?STROKE:0xffe4ddec);
        window.setBackgroundDrawable(surface); window.setDimAmount(.62f);
        int screen=activity.getResources().getDisplayMetrics().widthPixels;
        window.setLayout(Math.min(screen-dp(activity,40),dp(activity,460)),-2);
        styleFields(activity,window.getDecorView(),dark);
        for(int id:new int[]{AlertDialog.BUTTON_POSITIVE,AlertDialog.BUTTON_NEGATIVE,AlertDialog.BUTTON_NEUTRAL}) {
            Button button=dialog.getButton(id); if(button==null) continue;
            button.setAllCaps(false); button.setTextSize(13); button.setMinHeight(dp(activity,44));
            button.setPadding(dp(activity,14),0,dp(activity,14),0);
            GradientDrawable shape=new GradientDrawable(); shape.setCornerRadius(dp(activity,12));
            boolean accent=id==AlertDialog.BUTTON_POSITIVE;
            shape.setColor(accent?(dark?ACCENT:0xff7c3aed):Color.TRANSPARENT);
            button.setBackground(shape);
            button.setTextColor(accent?(dark?ACCENT_TEXT:Color.WHITE):(dark?QUIET:0xff706779));
        }
    }

    private static void styleFields(Activity activity, View view, boolean dark) {
        if(view instanceof EditText) {
            EditText input=(EditText)view;
            input.setTextColor(dark?TITLE_COLOR:0xff29262e); input.setHintTextColor(dark?QUIET:0xff857a90);
            input.setTextSize(15); input.setSingleLine(true); input.setMinHeight(dp(activity,46));
            input.setPadding(dp(activity,12),dp(activity,8),dp(activity,12),dp(activity,8));
            GradientDrawable shape=new GradientDrawable(); shape.setCornerRadius(dp(activity,12));
            shape.setColor(dark?0xff292929:0xfff5f1fa); shape.setStroke(dp(activity,1),dark?0xff3b3b3b:0xffe4ddec);
            input.setBackground(shape);
        } else if(view instanceof TextView) {
            TextView text=(TextView)view;
            text.setTextColor(dark?MESSAGE_COLOR:0xff706779); text.setTextSize(14);
            if(view.getId()==activity.getResources().getIdentifier("alertTitle","id","android")) {
                text.setTextColor(dark?TITLE_COLOR:0xff29262e); text.setTextSize(18);
            }
        }
        if(view instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)view;
            for(int i=0;i<group.getChildCount();i++) styleFields(activity,group.getChildAt(i),dark);
        }
    }

    private static int dp(Activity activity, float value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }
}
