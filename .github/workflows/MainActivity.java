package com.budgetforge.purchasing;

import android.app.Activity;
import android.content.Intent;
import android.content.Context;
import android.net.Uri;
import android.os.Bundle;
import android.print.PrintManager;
import android.webkit.*;
import android.widget.FrameLayout;
import android.widget.Toast;
import android.view.WindowInsets;
import android.graphics.Color;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import org.json.JSONObject;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final String ORIGIN = "https://" + HOST;
    private static final int OPEN = 100, SAVE = 101;
    private WebView web;
    private ValueCallback<Uri[]> upload;
    private byte[] pendingSave;
    private void notice(String msg) { Toast.makeText(this, msg, Toast.LENGTH_LONG).show(); }
    private boolean local(Uri uri) { return "https".equals(uri.getScheme()) && HOST.equals(uri.getHost()) && uri.getPort() == -1; }
    private void external(Uri uri) {
        if (!"https".equals(uri.getScheme()) || uri.getHost() == null || uri.getUserInfo() != null) { notice("Only HTTPS website links are allowed."); return; }
        try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); } catch (Exception e) { notice("No browser available."); }
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(24,58,64));
        frame.setOnApplyWindowInsetsListener((v,i)-> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets in = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(in.left,in.top,in.right,in.bottom);
            } else { v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom()); }
            return i;
        });
        web = new WebView(this); frame.addView(web,new FrameLayout.LayoutParams(-1,-1)); setContentView(frame);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false); s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false); s.setAllowUniversalAccessFromFileURLs(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setJavaScriptCanOpenWindowsAutomatically(false); s.setSupportMultipleWindows(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        WebViewAssetLoader loader = new WebViewAssetLoader.Builder().addPathHandler("/assets/",new WebViewAssetLoader.AssetsPathHandler(this)).build();
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri u=request.getUrl();
                if(local(u)) { WebResourceResponse r=loader.shouldInterceptRequest(u); if(r!=null) return r; return denied(); }
                if("https".equals(u.getScheme()) && "api.scavio.dev".equals(u.getHost()) && u.getPort()==-1) return null;
                return denied();
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if(!request.isForMainFrame()) return true;
                Uri u=request.getUrl();
                if(local(u) && "/assets/index.html".equals(u.getPath())) return false;
                if(!local(u)) external(u);
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if(upload!=null) upload.onReceiveValue(null); upload=cb;
                try { startActivityForResult(params.createIntent(),OPEN); }
                catch(Exception e) { upload=null; cb.onReceiveValue(null); notice("No file picker available."); }
                return true;
            }
        });
        if(WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web,"BudgetForgeNative",java.util.Collections.singleton(ORIGIN),
              (view,message,sourceOrigin,isMainFrame,replyProxy)-> {
                if(!isMainFrame || !local(sourceOrigin)) return;
                String data=message.getData(); if(data==null || data.length()>24*1024*1024) { notice("Request too large."); return; }
                try {
                    JSONObject obj=new JSONObject(data); String action=obj.getString("action");
                    if("save".equals(action)) save(obj);
                    else if("print".equals(action)) { PrintManager pm=(PrintManager)getSystemService(Context.PRINT_SERVICE); if(pm!=null) pm.print("BudgetForge purchasing plan",web.createPrintDocumentAdapter("BudgetForge purchasing plan"),null); }
                    else if("open".equals(action)) external(Uri.parse(obj.getString("url")));
                } catch(Exception e) { notice("Could not complete this action."); }
            });
        } else { notice("Update Android System WebView for file export and printing."); }
        web.loadUrl(ORIGIN+"/assets/index.html");
    }
    private WebResourceResponse denied() { return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",java.util.Collections.emptyMap(),new java.io.ByteArrayInputStream(new byte[0])); }
    private void save(JSONObject obj) throws Exception {
        if(pendingSave!=null) { notice("Finish the current file save first."); return; }
        String filename=obj.getString("name").replaceAll("[^a-zA-Z0-9_.-]","_");
        if(filename.length()>120) filename=filename.substring(0,120);
        String mime=filename.endsWith(".json")?"application/json":filename.endsWith(".csv")?"text/csv":"text/plain";
        pendingSave=obj.getString("body").getBytes(StandardCharsets.UTF_8);
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE,filename);
        try { startActivityForResult(i,SAVE); } catch(Exception e) { pendingSave=null; throw e; }
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==OPEN && upload!=null) {
            ValueCallback<Uri[]> callback=upload; upload=null;
            Uri[] picked=WebChromeClient.FileChooserParams.parseResult(result,data);
            if(picked!=null) for(Uri u:picked) { if(!"content".equals(u.getScheme()) || getPackageName().equals(u.getAuthority())) { picked=null; break; } }
            callback.onReceiveValue(picked);
        } else if(request==SAVE) {
            byte[] payload=pendingSave; pendingSave=null;
            if(result!=RESULT_OK || data==null || data.getData()==null || payload==null) return;
            try(OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")) { if(out==null) throw new java.io.IOException(); out.write(payload); notice("File saved."); }
            catch(Exception e) { notice("File could not be saved."); }
        }
    }
    @Override public void onBackPressed() { if(web!=null && web.canGoBack()) web.goBack(); else super.onBackPressed(); }
    @Override protected void onDestroy() { if(upload!=null) upload.onReceiveValue(null); if(web!=null) { ((android.view.ViewGroup)web.getParent()).removeView(web); web.destroy(); } super.onDestroy(); }
}
