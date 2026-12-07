package com.likekprojects.likefrag;

import android.os.Environment;
import android.os.StatFs;
import android.os.SystemClock;

import java.io.BufferedReader;
import java.io.FileReader;

/** Показатели телефона из /proc и StatFs. Без разрешений и без сторонних библиотек. */
public final class PhoneStats {

    private long prevTotal = -1;
    private long prevIdle = -1;

    public static final class Snapshot {
        public int cpuPercent = -1;
        public long memUsedMb;
        public long memTotalMb;
        public int memPercent;
        public long diskFreeGb100;
        public long diskTotalGb100;
        public long uptimeMinutes;
    }

    public Snapshot read() {
        Snapshot s = new Snapshot();
        s.cpuPercent = cpuPercent();
        readMemory(s);
        readDisk(s);
        s.uptimeMinutes = SystemClock.elapsedRealtime() / 60000L;
        return s;
    }

    private int cpuPercent() {
        long total = 0;
        long idle = 0;
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/stat"))) {
            String line = r.readLine();
            if (line == null) return -1;
            String[] p = line.trim().split("\\s+");
            for (int i = 1; i < p.length && i <= 8; i++) {
                total += Long.parseLong(p[i]);
            }
            idle = Long.parseLong(p[4]);
            if (p.length > 5) idle += Long.parseLong(p[5]);
        } catch (Exception e) {
            return -1;
        }
        if (prevTotal < 0 || total <= prevTotal) {
            prevTotal = total;
            prevIdle = idle;
            return 0;
        }
        long dTotal = total - prevTotal;
        long dIdle = idle - prevIdle;
        prevTotal = total;
        prevIdle = idle;
        if (dTotal <= 0) return 0;
        return (int) Math.round(100.0 * (dTotal - dIdle) / dTotal);
    }

    private void readMemory(Snapshot s) {
        long totalKb = 0;
        long availableKb = 0;
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/meminfo"))) {
            String line;
            while ((line = r.readLine()) != null) {
                if (line.startsWith("MemTotal:")) {
                    totalKb = parseKb(line);
                } else if (line.startsWith("MemAvailable:")) {
                    availableKb = parseKb(line);
                }
                if (totalKb > 0 && availableKb > 0) break;
            }
        } catch (Exception ignored) {
        }
        s.memTotalMb = totalKb / 1024;
        s.memUsedMb = Math.max(0, (totalKb - availableKb) / 1024);
        s.memPercent = totalKb > 0 ? (int) Math.round(100.0 * (totalKb - availableKb) / totalKb) : 0;
    }

    private long parseKb(String line) {
        String[] parts = line.trim().split("\\s+");
        try {
            return Long.parseLong(parts[1]);
        } catch (Exception e) {
            return 0;
        }
    }

    private void readDisk(Snapshot s) {
        try {
            StatFs fs = new StatFs(Environment.getDataDirectory().getAbsolutePath());
            long blockSize = fs.getBlockSizeLong();
            long total = fs.getBlockCountLong() * blockSize;
            long free = fs.getAvailableBlocksLong() * blockSize;
            s.diskTotalGb100 = total / (100L * 1024 * 1024);
            s.diskFreeGb100 = free / (100L * 1024 * 1024);
        } catch (Exception ignored) {
        }
    }
}
