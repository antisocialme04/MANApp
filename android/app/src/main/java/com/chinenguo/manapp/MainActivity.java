package com.chinenguo.manapp;

import android.Manifest;
import android.app.Activity;
import android.os.Build;
import android.app.DownloadManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.webkit.*;
import android.widget.Toast;

public class MainActivity extends Activity {
    static volatile boolean foreground=false;
    private static final String HOME = "https://manapp-church-zimbabwe.onrender.com/";
    private static final String HOST = "manapp-church-zimbabwe.onrender.com";
    private WebView web;
    private ValueCallback<Uri[]> chooser;
    private PermissionRequest camera;
    private boolean own(Uri u) { return u != null && "https".equals(u.getScheme()) && HOST.equals(u.getHost()); }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u=request.getUrl();
                if (own(u)) return false;
                if ("https".equals(u.getScheme()) || "http".equals(u.getScheme())) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW,u)); } catch(Exception e) { Toast.makeText(MainActivity.this,"No browser available",Toast.LENGTH_SHORT).show(); }
                }
                return true;
            }
            @Override public void onPageFinished(WebView view,String url) {
                if(own(Uri.parse(url))){CookieManager.getInstance().flush();AlertJob.schedule(MainActivity.this);AlertJob.refresh(MainActivity.this);}
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if(r.isForMainFrame()) Toast.makeText(MainActivity.this,"Connection unavailable. Check internet and reopen MANApp.",Toast.LENGTH_LONG).show();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if(chooser!=null) chooser.onReceiveValue(null);
                chooser=cb;
                try { startActivityForResult(p.createIntent(), 41); } catch(Exception e) { chooser.onReceiveValue(null); chooser=null; }
                return true;
            }
            @Override public void onPermissionRequest(PermissionRequest request) {
                runOnUiThread(()->{
                    if(!own(request.getOrigin()) || !java.util.Arrays.asList(request.getResources()).contains(PermissionRequest.RESOURCE_VIDEO_CAPTURE)) {request.deny();return;}
                    if(checkSelfPermission(Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED) request.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                    else {camera=request;requestPermissions(new String[]{Manifest.permission.CAMERA},42);}
                });
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request) {if(camera==request)camera=null;}
        });
        web.setDownloadListener((url,agent,disposition,mime,length)->{
            Uri u=Uri.parse(url); if(!own(u))return;
            try {
                DownloadManager.Request req=new DownloadManager.Request(u);
                String cookie=CookieManager.getInstance().getCookie(url);
                if(cookie!=null)req.addRequestHeader("Cookie",cookie);
                req.addRequestHeader("User-Agent",agent);
                req.setMimeType(mime);
                String name=URLUtil.guessFileName(url,disposition,mime).replaceAll("[^A-Za-z0-9._-]","_");
                req.setDestinationInExternalFilesDir(this,Environment.DIRECTORY_DOWNLOADS,name);
                req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                ((DownloadManager)getSystemService(DOWNLOAD_SERVICE)).enqueue(req);
                Toast.makeText(this,"Download started",Toast.LENGTH_SHORT).show();
            }catch(Exception e){Toast.makeText(this,"Download unavailable; use Chrome.",Toast.LENGTH_LONG).show();}
        });
        if(state==null)web.loadUrl(getIntent().getBooleanExtra("alerts",false)?HOME+"services#alerts":HOME);else web.restoreState(state);
        AlertJob.channel(this);
        if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},43);
    }
    @Override protected void onResume(){super.onResume();foreground=true;AlertJob.schedule(this);}
    @Override protected void onPause(){foreground=false;CookieManager.getInstance().flush();super.onPause();}
    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);setIntent(intent);if(intent.getBooleanExtra("alerts",false)&&web!=null)web.loadUrl(HOME+"services#alerts");}
    @Override protected void onSaveInstanceState(Bundle b){super.onSaveInstanceState(b);web.saveState(b);}
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==41&&chooser!=null){chooser.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result,data));chooser=null;}}
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results){super.onRequestPermissionsResult(request,permissions,results);if(request==42&&camera!=null){if(results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED)camera.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});else camera.deny();camera=null;}}
    @Override public void onBackPressed(){if(web.canGoBack())web.goBack();else super.onBackPressed();}
    @Override protected void onDestroy(){if(chooser!=null)chooser.onReceiveValue(null);if(camera!=null)camera.deny();web.destroy();super.onDestroy();}
}
