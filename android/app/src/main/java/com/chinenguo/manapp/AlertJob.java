package com.chinenguo.manapp;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.os.Build;
import android.webkit.CookieManager;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;

/** OS-managed background polling. Android may defer jobs in Doze or force-stop.
 * Never persist credentials outside the app's normal WebView cookie store.
 */
public final class AlertJob extends JobService {
    private static final String HOME="https://manapp-church-zimbabwe.onrender.com/";
    private static final String CH="manapp_church_updates_v1";
    private static final int PERIODIC=31271, IMMEDIATE=31272;
    private static final ExecutorService EXEC=Executors.newSingleThreadExecutor();
    private volatile boolean stopped;
    static void channel(Context c){
        if(Build.VERSION.SDK_INT>=26){
            NotificationChannel ch=new NotificationChannel(CH,"Church messages & approvals",NotificationManager.IMPORTANCE_HIGH);
            ch.setDescription("MANApp church announcements, messages and approvals");
            ch.enableVibration(true);
            ch.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build());
            ((NotificationManager)c.getSystemService(Context.NOTIFICATION_SERVICE)).createNotificationChannel(ch);
        }
    }
    static void schedule(Context c){
        JobScheduler scheduler=(JobScheduler)c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        for(JobInfo j:scheduler.getAllPendingJobs())if(j.getId()==PERIODIC)return;
        scheduler.schedule(new JobInfo.Builder(PERIODIC,new ComponentName(c,AlertJob.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPeriodic(15*60*1000L).setPersisted(true).build());
    }
    static void refresh(Context c){
        JobScheduler scheduler=(JobScheduler)c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        for(JobInfo j:scheduler.getAllPendingJobs())if(j.getId()==IMMEDIATE)return;
        scheduler.schedule(new JobInfo.Builder(IMMEDIATE,new ComponentName(c,AlertJob.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setMinimumLatency(500).build());
    }
    @Override public boolean onStartJob(JobParameters p){
        stopped=false;
        EXEC.execute(()->{boolean retry=false;try{poll();}catch(Exception e){retry=true;}finally{if(!stopped)jobFinished(p,retry);}});
        return true;
    }
    @Override public boolean onStopJob(JobParameters p){stopped=true;return true;}
    private void poll() throws Exception{
        String cookie=CookieManager.getInstance().getCookie(HOME);
        SharedPreferences prefs=getSharedPreferences("manapp_alert_state",MODE_PRIVATE);
        if(cookie==null||cookie.isEmpty()){prefs.edit().clear().apply();return;}
        HttpsURLConnection c=(HttpsURLConnection)new URL(HOME+"api/notifications").openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(15000);c.setReadTimeout(15000);
        c.setRequestProperty("Cookie",cookie);c.setRequestProperty("Accept","application/json");c.setRequestProperty("Cache-Control","no-cache");
        try{
            int status=c.getResponseCode();
            if(status==401||status==403){prefs.edit().clear().apply();return;}
            if(status!=200)throw new java.io.IOException("Network status "+status);
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            try(InputStream in=c.getInputStream()){byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){out.write(buf,0,n);if(out.size()>2_000_000)throw new java.io.IOException("Oversize feed");}}
            JSONObject data=new JSONObject(out.toString("UTF-8"));String account=data.getString("account");
            JSONArray items=data.getJSONArray("items");Set<String> previous=new HashSet<>(prefs.getStringSet("ids",new HashSet<String>()));
            boolean same=account.equals(prefs.getString("account",""));Set<String> current=new HashSet<>();
            int fresh=0;String kind="announcement";
            for(int i=0;i<items.length();i++){JSONObject item=items.getJSONObject(i);String id=item.getString("id"),k=item.getString("kind");current.add(id);if(same&&!previous.contains(id)&&!"scripture".equals(k)){fresh++;if("approval".equals(k)||(!"approval".equals(kind)&&"message".equals(k)))kind=k;}}
            // Ignore stale responses from sessions changed during the network request.
            if(!cookie.equals(CookieManager.getInstance().getCookie(HOME))||stopped)return;
            if(fresh>0&&!MainActivity.foreground)notifyUser(fresh,kind);
            prefs.edit().putString("account",account).putStringSet("ids",current).apply();
        }finally{c.disconnect();}
    }
    private void notifyUser(int count,String kind){
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)return;
        channel(this);
        Intent launch=new Intent(this,MainActivity.class).putExtra("alerts",true).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap=PendingIntent.getActivity(this,0,launch,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        String title="approval".equals(kind)?"MANApp · Approval required":"message".equals(kind)?"MANApp · New message":"MANApp · Church update";
        Notification.Builder builder=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CH):new Notification.Builder(this);
        builder.setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle(title).setContentText(count==1?"Open MANApp to view your new alert.":count+" new alerts. Open MANApp to view.").setAutoCancel(true).setContentIntent(tap).setVisibility(Notification.VISIBILITY_PRIVATE).setOnlyAlertOnce(false);
        if(Build.VERSION.SDK_INT<26)builder.setDefaults(Notification.DEFAULT_SOUND|Notification.DEFAULT_VIBRATE).setPriority(Notification.PRIORITY_HIGH);
        ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).notify(31273,builder.build());
    }
}
