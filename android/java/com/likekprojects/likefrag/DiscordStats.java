package com.likekprojects.likefrag;

import android.app.AppOpsManager;
import android.app.usage.NetworkStats;
import android.app.usage.NetworkStatsManager;
import android.app.usage.UsageStats;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.os.Build;
import android.os.Process;

import java.util.Calendar;
import java.util.List;

/** Что можно узнать о Discord на телефоне без root: установлен ли, сколько в фокусе, сколько трафика. */
public final class DiscordStats {

    public static final String PKG = "com.discord";

    public static final class Info {
        public boolean installed;
        public boolean usageAllowed;
        public long foregroundMs;
        public long lastUsed;
        public long wifiBytes;
        public long mobileBytes;
        public String trafficNote = "";
    }

    private DiscordStats() {
    }

    public static long startOfToday() {
        Calendar c = Calendar.getInstance();
        c.set(Calendar.HOUR_OF_DAY, 0);
        c.set(Calendar.MINUTE, 0);
        c.set(Calendar.SECOND, 0);
        c.set(Calendar.MILLISECOND, 0);
        return c.getTimeInMillis();
    }

    public static boolean hasUsageAccess(Context ctx) {
        try {
            AppOpsManager ops = (AppOpsManager) ctx.getSystemService(Context.APP_OPS_SERVICE);
            if (ops == null) return false;
            int mode = ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS,
                    Process.myUid(), ctx.getPackageName());
            return mode == AppOpsManager.MODE_ALLOWED;
        } catch (Throwable t) {
            return false;
        }
    }

    public static Info read(Context ctx) {
        Info info = new Info();
        info.usageAllowed = hasUsageAccess(ctx);

        PackageManager pm = ctx.getPackageManager();
        int uid = -1;
        try {
            ApplicationInfo app = pm.getApplicationInfo(PKG, 0);
            info.installed = true;
            uid = app.uid;
        } catch (Throwable t) {
            info.installed = false;
        }
        if (!info.installed) {
            return info;
        }

        if (info.usageAllowed) {
            readUsage(ctx, info);
            readTraffic(ctx, info, uid);
        }
        return info;
    }

    private static void readUsage(Context ctx, Info info) {
        try {
            UsageStatsManager usm = (UsageStatsManager) ctx.getSystemService(Context.USAGE_STATS_SERVICE);
            if (usm == null) return;
            long now = System.currentTimeMillis();
            List<UsageStats> list = usm.queryUsageStats(UsageStatsManager.INTERVAL_DAILY,
                    startOfToday(), now);
            if (list == null) return;
            for (UsageStats s : list) {
                if (PKG.equals(s.getPackageName())) {
                    info.foregroundMs = Math.max(info.foregroundMs, s.getTotalTimeInForeground());
                    info.lastUsed = Math.max(info.lastUsed, s.getLastTimeUsed());
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static void readTraffic(Context ctx, Info info, int uid) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M || uid < 0) {
            info.trafficNote = "трафик: нужен Android 6+";
            return;
        }
        NetworkStatsManager nsm = (NetworkStatsManager) ctx.getSystemService(Context.NETWORK_STATS_SERVICE);
        if (nsm == null) {
            info.trafficNote = "трафик недоступен";
            return;
        }
        long now = System.currentTimeMillis();
        long start = startOfToday();
        info.wifiBytes = sumUid(nsm, ConnectivityManager.TYPE_WIFI, uid, start, now);
        info.mobileBytes = sumUid(nsm, ConnectivityManager.TYPE_MOBILE, uid, start, now);
        if (info.wifiBytes < 0 || info.mobileBytes < 0) {
            info.trafficNote = "трафик недоступен на этом устройстве";
            info.wifiBytes = Math.max(0, info.wifiBytes);
            info.mobileBytes = Math.max(0, info.mobileBytes);
        }
    }

    private static long sumUid(NetworkStatsManager nsm, int type, int uid, long start, long end) {
        long total = 0;
        NetworkStats stats = null;
        try {
            stats = nsm.queryDetailsForUid(type, null, start, end, uid);
            if (stats == null) return 0;
            NetworkStats.Bucket bucket = new NetworkStats.Bucket();
            while (stats.hasNextBucket()) {
                stats.getNextBucket(bucket);
                total += bucket.getRxBytes() + bucket.getTxBytes();
            }
            return total;
        } catch (Throwable t) {
            return -1;
        } finally {
            if (stats != null) {
                try {
                    stats.close();
                } catch (Throwable ignored) {
                }
            }
        }
    }

    public static String humanBytes(long bytes) {
        if (bytes < 1024) return bytes + " Б";
        double kb = bytes / 1024.0;
        if (kb < 1024) return String.format(java.util.Locale.getDefault(), "%.0f КБ", kb);
        double mb = kb / 1024.0;
        if (mb < 1024) return String.format(java.util.Locale.getDefault(), "%.1f МБ", mb);
        return String.format(java.util.Locale.getDefault(), "%.2f ГБ", mb / 1024.0);
    }

    public static String humanDuration(long ms) {
        long minutes = ms / 60000L;
        if (minutes < 60) return minutes + " мин";
        long hours = minutes / 60;
        return hours + " ч " + (minutes % 60) + " мин";
    }
}
