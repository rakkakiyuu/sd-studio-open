package com.sdstudio.mobile;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.app.Dialog;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapRegionDecoder;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.ColorDrawable;
import android.os.Build;
import android.os.Bundle;
import android.util.LruCache;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.util.List;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/* Album-style native full-screen viewer: three-page prefetch, bounded decode memory, and zoomed regions decoded from the local original. */
final class LocalViewer extends Dialog {
    interface Actions {void details(int id, List<Integer> ids); void save(int id);}
    private final LocalGallery gallery;
    private final List<Integer> ids;
    private final Actions actions;
    private int index;
    private Pages pages;
    private TextView counter;
    private TextView detailsButton;
    private Runnable detailsFallback;
    private boolean detailsOpen;
    /* While the web detail page is opening but not yet drawn, keep the native image viewer on top to avoid flashing the gallery underneath, a reported flash-back issue. */
    private boolean detailsPending;
    private boolean released;
    private String language = "zh";
    void setLanguage(String value) { language = value; }
    private String translated(String value) {
        if ("返回".equals(value)) return "ja".equals(language) ? "戻る" : "en".equals(language) ? "Back" : value;
        if ("详情".equals(value)) return "ja".equals(language) ? "詳細" : "en".equals(language) ? "Details" : value;
        if ("载入中…".equals(value)) return "ja".equals(language) ? "読み込み中…" : "en".equals(language) ? "Loading…" : value;
        return value;
    }

    LocalViewer(Activity activity, LocalGallery gallery, List<Integer> ids, int selected, Actions actions) {
        super(activity, android.R.style.Theme_Material_NoActionBar);
        this.gallery=gallery; this.ids=new java.util.ArrayList<>(ids); this.index=Math.max(0,ids.indexOf(selected)); this.actions=actions;
    }
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        Window window=getWindow();
        if (window!=null) {
            window.setWindowAnimations(0);
            // The viewer is fully black edge to edge across window background, system bars, and content; previously only the system bar color changed while content was pushed away, leaving a white border around dark images in light themes.
            window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
            window.setBackgroundDrawable(new ColorDrawable(Color.BLACK));
            window.setStatusBarColor(Color.BLACK);
            window.setNavigationBarColor(Color.BLACK);
            window.setDimAmount(0f);
            window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.MATCH_PARENT);
            window.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                    |View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
        FrameLayout root=new FrameLayout(getContext()); root.setBackgroundColor(Color.BLACK);
        pages=new Pages(); root.addView(pages,new FrameLayout.LayoutParams(-1,-1));
        final LinearLayout bar=new LinearLayout(getContext()); bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(dp(12),dp(8),dp(12),dp(8)); bar.setBackgroundColor(0x88000000);
        TextView back=text("返回"); back.setOnClickListener(v->dismiss()); bar.addView(back);
        counter=text(""); counter.setGravity(Gravity.CENTER);
        bar.addView(counter,new LinearLayout.LayoutParams(0,dp(42),1));
        // Details open in the web page; keep the native layer until web details render, then hide it (see openDetails).
        detailsButton=text("详情"); detailsButton.setOnClickListener(v->openDetails()); bar.addView(detailsButton);
        root.addView(bar,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        root.setOnApplyWindowInsetsListener((view,insets)->{
            int top=Build.VERSION.SDK_INT>=30
                    ?insets.getInsets(WindowInsets.Type.statusBars()).top
                    :insets.getSystemWindowInsets().top;
            bar.setPadding(dp(12),dp(8)+top,dp(12),dp(8));
            return insets;
        });
        setContentView(root);
        if (window!=null) window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.MATCH_PARENT);
        updateCounter(); setOnDismissListener(d->{released=true;detailsOpen=false;detailsPending=false;clearDetailsTimer();pages.release();});
    }
    @Override public void show() {
        super.show();
        Window window=getWindow();
        if(window!=null)window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT,ViewGroup.LayoutParams.MATCH_PARENT);
    }

    /* On Details the web layer opens details behind the native layer and calls detailsShown() to hide it once rendered. */
    private void openDetails() {
        if(detailsPending||released||ids.isEmpty())return;
        detailsOpen=true; detailsPending=true;
        if(detailsButton!=null){detailsButton.setText(translated("载入中…"));detailsButton.setAlpha(.55f);}
        actions.details(ids.get(index),ids);
        final View decor=getWindow()==null?null:getWindow().getDecorView();
        if(decor!=null){
            detailsFallback=this::detailsTimedOut;
            decor.postDelayed(detailsFallback,6000);
        }
    }
    /* Switch only after the web detail is on screen or the web page has called the viewer back. */
    boolean isWaitingForDetails() { return detailsPending; }
    void detailsShown() {
        if(released||!detailsPending)return;
        detailsPending=false;
        clearDetailsTimer();
        hide();
    }
    /* When the page does not respond in time, re-enable the button and stay in the viewer instead of switching to an unready page. */
    private void detailsTimedOut() {
        if(!detailsPending)return;
        resetDetails();
    }
    private void clearDetailsTimer() {
        if(detailsFallback==null)return;
        View decor=getWindow()==null?null:getWindow().getDecorView();
        if(decor!=null)decor.removeCallbacks(detailsFallback);
        detailsFallback=null;
    }
    private void resetDetails() {
        detailsPending=false;
        detailsOpen=false;
        clearDetailsTimer();
        if(detailsButton!=null){detailsButton.setText(translated("详情"));detailsButton.setAlpha(1f);}
    }
    private int dp(float value) {return Math.round(value*getContext().getResources().getDisplayMetrics().density);}
    @Override public void dismiss() {released=true;resetDetails();super.dismiss();}
    boolean isImageVisible() {return isShowing()&&!detailsOpen;}
    void resumeImage(int selected) {
        if(released||ids.isEmpty())return;
        resetDetails();
        // Deletion and paging are allowed while details are open, and missing original images are removed before restoring.
        int current=ids.get(index),previousSize=ids.size();
        ids.removeIf(id->gallery.original(id)==null);
        if(ids.isEmpty()){dismiss();return;}
        int next=ids.indexOf(selected);
        index=next>=0?next:Math.min(index,ids.size()-1);
        if(pages!=null&&(previousSize!=ids.size()||current!=ids.get(index))){pages.zoom=1;pages.panX=pages.panY=pages.drag=0;pages.clearRegion();pages.cache.evictAll();pages.loadNearby();pages.invalidate();}
        updateCounter();show();
    }
    void select(int selected) {
        int next=ids.indexOf(selected);
        if(next<0||next==index)return;
        index=next;
        if(pages!=null){pages.zoom=1;pages.panX=pages.panY=pages.drag=0;pages.clearRegion();pages.loadNearby();pages.invalidate();}
        updateCounter();
    }
    private TextView text(String value) {
        TextView text=new TextView(getContext()); text.setText(translated(value)); text.setTextColor(Color.WHITE); text.setTextSize(14);
        text.setPadding(dp(12),dp(8),dp(12),dp(8)); text.setGravity(Gravity.CENTER); text.setMinHeight(dp(42)); return text;
    }
    private void updateCounter() {if(counter!=null)counter.setText((index+1)+" / "+ids.size());}

    private static final class Slot {
        final Bitmap bitmap; final int width,height;
        Slot(Bitmap bitmap,int width,int height) {this.bitmap=bitmap;this.width=width;this.height=height;}
    }
    private final class Pages extends View {
        private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
        private final ThreadPoolExecutor decoder=new ThreadPoolExecutor(1,1,0,TimeUnit.MILLISECONDS,new LinkedBlockingQueue<>());
        private final int budget=(int)Math.min(48*1024,Math.max(12*1024,Runtime.getRuntime().maxMemory()/8/1024));
        private final LruCache<Integer,Slot> cache=new LruCache<Integer,Slot>(budget) {
            @Override protected int sizeOf(Integer key,Slot value) {return Math.max(1,value.bitmap.getAllocationByteCount()/1024);}
            @Override protected void entryRemoved(boolean evicted,Integer key,Slot old,Slot replacement) {
                if(old!=replacement&&!old.bitmap.isRecycled())old.bitmap.recycle();
            }
        };
        private final ScaleGestureDetector pinch;
        private final GestureDetector taps;
        private float zoom=1,panX,panY,drag,startX,lastX,lastY;
        private boolean multi;
        private volatile boolean dead;
        private volatile int generation,regionGeneration;
        private Bitmap region;
        private Rect regionRect;
        private VelocityTracker velocity;
        private ValueAnimator animation;
        private final Runnable regionWork=this::decodeRegion;

        Pages() {
            super(LocalViewer.this.getContext());
            setLayerType(View.LAYER_TYPE_HARDWARE,null);
            pinch=new ScaleGestureDetector(getContext(),new ScaleGestureDetector.SimpleOnScaleGestureListener(){
                @Override public boolean onScaleBegin(ScaleGestureDetector detector){multi=true;clearRegion();return true;}
                @Override public boolean onScale(ScaleGestureDetector detector){
                    float old=zoom; zoom=Math.max(1,Math.min(12,zoom*detector.getScaleFactor())); float ratio=zoom/old;
                    panX=(panX+getWidth()/2f-detector.getFocusX())*ratio-getWidth()/2f+detector.getFocusX();
                    panY=(panY+getHeight()/2f-detector.getFocusY())*ratio-getHeight()/2f+detector.getFocusY();
                    clampPan();invalidate();return true;
                }
            });
            taps=new GestureDetector(getContext(),new GestureDetector.SimpleOnGestureListener(){
                @Override public boolean onDown(MotionEvent event){return true;}
                @Override public boolean onDoubleTap(MotionEvent event){
                    clearRegion();zoom=zoom>1.1f?1:2.5f;panX=(getWidth()/2f-event.getX())*(zoom-1);panY=(getHeight()/2f-event.getY())*(zoom-1);
                    clampPan();invalidate();scheduleRegion();return true;
                }
                @Override public void onLongPress(MotionEvent event){actions.save(ids.get(index));}
            });
        }
        @Override protected void onSizeChanged(int w,int h,int oldW,int oldH){super.onSizeChanged(w,h,oldW,oldH);clearRegion();loadNearby();}
        private void loadNearby() {
            if(dead||getWidth()==0||getHeight()==0)return;
            generation++; final int version=generation; final int w=getWidth(),h=getHeight();
            decoder.getQueue().clear();
            for(int offset:new int[]{0,1,-1}) {
                int at=index+offset; if(at<0||at>=ids.size())continue;
                final int id=ids.get(at); if(cache.get(id)!=null)continue;
                decoder.execute(()->{
                    if(dead||version!=generation)return;
                    Slot slot=null;
                    try {
                        File file=gallery.original(id); if(file==null)return;
                        BitmapFactory.Options options=new BitmapFactory.Options(); options.inJustDecodeBounds=true;
                        BitmapFactory.decodeFile(file.getPath(),options); int iw=options.outWidth,ih=options.outHeight;
                        if(iw<=0||ih<=0)return;
                        long maxPixels=Math.min((long)w*h*2,(long)budget*1024/3/4);
                        options.inSampleSize=1;
                        while((long)(iw/options.inSampleSize)*(ih/options.inSampleSize)>maxPixels)options.inSampleSize*=2;
                        options.inJustDecodeBounds=false;
                        Bitmap bitmap=BitmapFactory.decodeFile(file.getPath(),options);
                        if(bitmap!=null)slot=new Slot(bitmap,iw,ih);
                    } catch(Exception|OutOfMemoryError ignored) {}
                    final Slot loaded=slot;
                    post(()->{
                        if(loaded==null)return;
                        if (dead || version != generation || !ViewerSequence.nearby(ids, index, id)) {
                            loaded.bitmap.recycle();
                            return;
                        }
                        cache.put(id, loaded);
                        for (Integer cached : cache.snapshot().keySet()) {
                            if (!ViewerSequence.nearby(ids, index, cached)) cache.remove(cached);
                        }
                        invalidate();
                    });
                });
            }
            invalidate();
        }
        private float fit(Slot slot){return Math.min(getWidth()/(float)slot.width,getHeight()/(float)slot.height);}
        @Override protected void onDraw(Canvas canvas) {
            super.onDraw(canvas); canvas.drawColor(Color.BLACK);
            for(int offset=-1;offset<=1;offset++) {
                int at=index+offset; if(at<0||at>=ids.size())continue;
                Slot slot=cache.get(ids.get(at)); float x=offset*getWidth()+drag;
                canvas.save();canvas.clipRect(x,0,x+getWidth(),getHeight());
                if(slot!=null&&!slot.bitmap.isRecycled()) {
                    float scale=fit(slot)*(offset==0?zoom:1);
                    float left=x+(getWidth()-slot.width*scale)/2+(offset==0?panX:0);
                    float top=(getHeight()-slot.height*scale)/2+(offset==0?panY:0);
                    canvas.drawBitmap(slot.bitmap,null,new RectF(left,top,left+slot.width*scale,top+slot.height*scale),paint);
                    if(offset==0&&region!=null&&!region.isRecycled()&&regionRect!=null)
                        canvas.drawBitmap(region,null,new RectF(left+regionRect.left*scale,top+regionRect.top*scale,left+regionRect.right*scale,top+regionRect.bottom*scale),paint);
                } else if(offset==0) {
                    paint.setColor(0xffc5becf);paint.setTextSize(dp(14));paint.setTextAlign(Paint.Align.CENTER);
                    canvas.drawText(UiText.t("正在读取本地原图…", "ローカル原画像を読み込み中…", "Loading local original…"),getWidth()/2f,getHeight()/2f,paint);
                }
                canvas.restore();
            }
        }
        private void clampPan() {
            Slot slot=cache.get(ids.get(index)); if(slot==null)return;
            float scale=fit(slot)*zoom;
            float maxX=Math.max(0,(slot.width*scale-getWidth())/2),maxY=Math.max(0,(slot.height*scale-getHeight())/2);
            panX=Math.max(-maxX,Math.min(maxX,panX));panY=Math.max(-maxY,Math.min(maxY,panY));
        }
        @Override public boolean onTouchEvent(MotionEvent event) {
            if(dead)return false;
            taps.onTouchEvent(event);pinch.onTouchEvent(event);
            int action=event.getActionMasked();
            if(action==MotionEvent.ACTION_DOWN) {
                if(animation!=null){animation.cancel();animation=null;drag=0;}
                multi=false;startX=lastX=event.getX();lastY=event.getY();
                velocity=VelocityTracker.obtain(); velocity.addMovement(event); return true;
            }
            if(velocity!=null)velocity.addMovement(event);
            if(action==MotionEvent.ACTION_POINTER_DOWN){multi=true;drag=0;return true;}
            if(action==MotionEvent.ACTION_MOVE&&!pinch.isInProgress()&&!multi) {
                if(zoom>1.02f){clearRegion();panX+=event.getX()-lastX;panY+=event.getY()-lastY;clampPan();}
                else {drag=event.getX()-startX;if((index==0&&drag>0)||(index==ids.size()-1&&drag<0))drag*=.25f;}
                lastX=event.getX();lastY=event.getY();invalidate();return true;
            }
            if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL) {
                float speed=0;if(velocity!=null){velocity.computeCurrentVelocity(1000);speed=velocity.getXVelocity();velocity.recycle();velocity=null;}
                if(zoom<=1.02f&&!multi&&action!=MotionEvent.ACTION_CANCEL) {
                    int step=(Math.abs(drag)>getWidth()*.2f||(Math.abs(drag)>dp(24)&&Math.abs(speed)>dp(700)))?(drag<0?1:-1):0;
                    if(index+step<0||index+step>=ids.size())step=0;
                    settle(step);
                } else {drag=0;scheduleRegion();invalidate();}
                multi=false;return true;
            }
            return true;
        }
        private void settle(final int step) {
            if(animation!=null)animation.cancel();
            animation=ValueAnimator.ofFloat(drag,step==0?0:-step*getWidth());animation.setDuration(160);
            animation.addUpdateListener(value->{drag=(float)value.getAnimatedValue();invalidate();});
            animation.addListener(new android.animation.AnimatorListenerAdapter(){
                private boolean canceled;
                @Override public void onAnimationCancel(android.animation.Animator a){canceled=true;}
                @Override public void onAnimationEnd(android.animation.Animator a){
                    if(canceled||dead)return;index+=step;drag=0;zoom=1;panX=panY=0;clearRegion();updateCounter();loadNearby();
                }
            });animation.start();
        }
        private void clearRegion(){regionGeneration++;removeCallbacks(regionWork);if(region!=null){region.recycle();region=null;}regionRect=null;}
        private void scheduleRegion(){removeCallbacks(regionWork);if(zoom>1.05f)postDelayed(regionWork,120);}
        private void decodeRegion() {
            Slot slot=cache.get(ids.get(index));if(slot==null||zoom<=1.05f||dead)return;
            final int version=++regionGeneration,id=ids.get(index);
            final float scale=fit(slot)*zoom,left=(getWidth()-slot.width*scale)/2+panX,top=(getHeight()-slot.height*scale)/2+panY;
            final Rect area=new Rect(Math.max(0,(int)Math.floor(-left/scale)),Math.max(0,(int)Math.floor(-top/scale)),
                    Math.min(slot.width,(int)Math.ceil((getWidth()-left)/scale)),Math.min(slot.height,(int)Math.ceil((getHeight()-top)/scale)));
            if(area.width()<=0||area.height()<=0)return;
            decoder.execute(()->{
                if(dead||version!=regionGeneration)return;
                Bitmap result=null;BitmapRegionDecoder regionDecoder=null;
                try {
                    File file=gallery.original(id);if(file==null)return;
                    regionDecoder=BitmapRegionDecoder.newInstance(file.getPath(),false);
                    BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=1;
                    while(options.inSampleSize*2<=1f/scale)options.inSampleSize*=2;
                    result=regionDecoder.decodeRegion(area,options);
                } catch(Exception|OutOfMemoryError ignored) {}
                finally{if(regionDecoder!=null)regionDecoder.recycle();}
                final Bitmap decoded=result;
                post(()->{if(decoded==null)return;if(dead||version!=regionGeneration){decoded.recycle();return;}
                    if(region!=null)region.recycle();region=decoded;regionRect=area;invalidate();});
            });
        }
        void release(){dead=true;generation++;if(animation!=null)animation.cancel();clearRegion();decoder.shutdownNow();cache.evictAll();if(velocity!=null)velocity.recycle();}
    }
}
