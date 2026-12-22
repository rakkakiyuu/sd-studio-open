package com.sdstudio.mobile;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

/* Native splash shown before the local home page first paints. */
final class LaunchCover extends FrameLayout {
    private static final int BACKGROUND = MainActivity.WORKSPACE_BACKGROUND;
    private static final long MIN_VISIBLE_MS = 550;
    private static final long TIMEOUT_MS = 4000;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Runnable dismiss = this::fadeOut;
    private final Runnable onDismissed;
    private RadialGradient upperGlow;
    private RadialGradient lowerGlow;
    private long firstDrawAt = -1;
    private boolean pageReady;
    private boolean dismissing;

    LaunchCover(Context context, Runnable onDismissed) {
        super(context);
        this.onDismissed = onDismissed;
        setWillNotDraw(false);
        setClickable(true);

        TextView title = new TextView(context);
        // The splash screen no longer shows English and uses only Chinese brand text matching the dark workspace look.
        title.setText("SD Studio");
        title.setTextColor(0xfff5f5f5);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setLetterSpacing(-0.035f);
        title.setGravity(Gravity.CENTER);
        title.setMaxLines(1);
        title.setAutoSizeTextTypeUniformWithConfiguration(14, 35, 1, TypedValue.COMPLEX_UNIT_SP);
        int side = dp(24);
        title.setPadding(side, 0, side, 0);
        addView(title, new LayoutParams(LayoutParams.MATCH_PARENT, dp(62), Gravity.CENTER));
    }

    private int dp(float size) {
        return Math.round(size * getResources().getDisplayMetrics().density);
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        postDelayed(dismiss, TIMEOUT_MS);
    }

    @Override protected void onDetachedFromWindow() {
        removeCallbacks(dismiss);
        animate().cancel();
        super.onDetachedFromWindow();
    }

    void pageReady() {
        pageReady = true;
        if (firstDrawAt >= 0 && !dismissing) {
            removeCallbacks(dismiss);
            postDelayed(dismiss, Math.max(0, firstDrawAt + MIN_VISIBLE_MS - SystemClock.uptimeMillis()));
        }
    }

    private void fadeOut() {
        if (dismissing) return;
        dismissing = true;
        animate().alpha(0f).setDuration(200).withEndAction(() -> {
            if (getParent() instanceof ViewGroup) ((ViewGroup) getParent()).removeView(this);
            onDismissed.run();
        }).start();
    }

    @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        if (width <= 0 || height <= 0) return;
        float span = Math.min(width, height);
        upperGlow = new RadialGradient(width * .03f, height * .19f, span * .95f,
                0xff282828, 0x00282828, Shader.TileMode.CLAMP);
        lowerGlow = new RadialGradient(width * .98f, height * .83f, span * 1.02f,
                0xff222222, 0x00222222, Shader.TileMode.CLAMP);
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        canvas.drawColor(BACKGROUND);
        paint.setShader(upperGlow);
        canvas.drawRect(0, 0, getWidth(), getHeight(), paint);
        paint.setShader(lowerGlow);
        canvas.drawRect(0, 0, getWidth(), getHeight(), paint);
        paint.setShader(null);
        sparkle(canvas, .17f, .24f, dp(3), 0xffb69be8);
        sparkle(canvas, .24f, .19f, dp(1.5f), 0xffcbb4ed);
        sparkle(canvas, .80f, .75f, dp(2.5f), 0xffc2a4f6);
        sparkle(canvas, .87f, .81f, dp(1.5f), 0xffd8c5fa);
        if (firstDrawAt < 0) {
            firstDrawAt = SystemClock.uptimeMillis();
            if (pageReady) pageReady();
        }
    }

    private void sparkle(Canvas canvas, float xRatio, float yRatio, float unit, int color) {
        float x = getWidth() * xRatio;
        float y = getHeight() * yRatio;
        paint.setColor(color);
        canvas.drawRect(x - unit, y - 3 * unit, x + unit, y + 3 * unit, paint);
        canvas.drawRect(x - 3 * unit, y - unit, x + 3 * unit, y + unit, paint);
    }
}
