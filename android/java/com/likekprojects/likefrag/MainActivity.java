package com.likekprojects.likefrag;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

public class MainActivity extends Activity {

    private static final int BG = Color.parseColor("#0B1020");
    private static final int CARD = Color.parseColor("#151B2E");
    private static final int LINE = Color.parseColor("#232C45");
    private static final int TEXT = Color.parseColor("#E8ECF8");
    private static final int DIM = Color.parseColor("#8B96B5");
    private static final int ACCENT = Color.parseColor("#8EF17A");
    private static final int WARN = Color.parseColor("#FFB84D");
    private static final int BAD = Color.parseColor("#FF6B6B");

    private static final String PREFS = "likefrag";
    private static final String KEY_URL = "pc_url";
    private static final String CRASH_FILE = "last-crash.txt";

    private final PhoneStats phone = new PhoneStats();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService net = Executors.newSingleThreadExecutor();
    private final AtomicBoolean fetching = new AtomicBoolean(false);

    private TextView cpuValue;
    private TextView memValue;
    private TextView batteryValue;
    private TextView diskValue;
    private TextView uptimeValue;

    private LinearLayout permissionCard;
    private TextView discordStatus;
    private TextView discordUsage;
    private TextView discordLast;
    private TextView discordWifi;
    private TextView discordMobile;
    private TextView discordNote;

    private TextView pcStatus;
    private TextView pcSummary;
    private TextView pcProcs;
    private EditText urlInput;

    private String pcUrl;
    private long lastFetchOk;
    private long lastDiscordTs;

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            updatePhone();
            if (System.currentTimeMillis() - lastDiscordTs > 10000) {
                lastDiscordTs = System.currentTimeMillis();
                updateDiscord();
            }
            requestPc();
            handler.postDelayed(this, 2000);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        installCrashHandler();
        setContentView(buildUi());
        showLastCrashIfAny();
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        pcUrl = prefs.getString(KEY_URL, null);
        if (pcUrl != null) {
            urlInput.setText(pcUrl.replace("/api/stats", ""));
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        handler.post(tick);
    }

    @Override
    protected void onPause() {
        handler.removeCallbacks(tick);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        net.shutdownNow();
        super.onDestroy();
    }

    // ---------------- ошибки ----------------

    private void installCrashHandler() {
        final Thread.UncaughtExceptionHandler prev = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try {
                java.io.StringWriter sw = new java.io.StringWriter();
                e.printStackTrace(new java.io.PrintWriter(sw));
                java.io.FileOutputStream out = openFileOutput(CRASH_FILE, MODE_PRIVATE);
                out.write(sw.toString().getBytes("UTF-8"));
                out.close();
            } catch (Throwable ignored) {
            }
            if (prev != null) prev.uncaughtException(t, e);
        });
    }

    private void showLastCrashIfAny() {
        java.io.File file = new java.io.File(getFilesDir(), CRASH_FILE);
        if (!file.exists()) return;
        String text = "";
        try {
            long len = file.length();
            byte[] buf = new byte[(int) Math.min(len, 20000)];
            java.io.FileInputStream in = new java.io.FileInputStream(file);
            int read = in.read(buf);
            in.close();
            if (read > 0) text = new String(buf, 0, read, "UTF-8");
        } catch (Throwable ignored) {
        }
        file.delete();
        if (text.isEmpty()) return;
        if (text.length() > 1400) text = text.substring(0, 1400) + "\n…";
        new android.app.AlertDialog.Builder(this)
                .setTitle("Прошлый запуск завершился ошибкой")
                .setMessage(text)
                .setPositiveButton("Ок", null)
                .show();
    }

    // ---------------- вёрстка ----------------

    private ScrollView buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        scroll.setFillViewport(true);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(18), dp(16), dp(24));
        scroll.addView(root, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        root.addView(text("LikeFrag", 27, ACCENT, true));
        root.addView(text("телефон, Discord и компьютер", 12, DIM, false));

        // доступ к статистике использования
        permissionCard = card(root, "ДОСТУП К СТАТИСТИКЕ");
        TextView permissionText = text(
                "Чтобы видеть, сколько времени Discord был в фокусе и сколько трафика он съел, "
                        + "Android требует разрешение «Доступ к использованию». Это системный экран, "
                        + "приложение ничего не читает втихую.",
                12, TEXT, false);
        permissionText.setLineSpacing(dp(2), 1f);
        permissionCard.addView(permissionText);
        Button grant = button("Разрешить доступ");
        LinearLayout.LayoutParams grantParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(44));
        grantParams.topMargin = dp(10);
        permissionCard.addView(grant, grantParams);
        grant.setOnClickListener(v -> {
            try {
                startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS));
            } catch (Throwable t) {
                toast("Не удалось открыть настройки: " + t.getClass().getSimpleName());
            }
        });

        // телефон
        LinearLayout device = card(root, "ТЕЛЕФОН");
        cpuValue = statRow(device, "CPU");
        memValue = statRow(device, "Память");
        batteryValue = statRow(device, "Батарея");
        diskValue = statRow(device, "Диск");
        uptimeValue = statRow(device, "Аптайм");

        // discord
        LinearLayout discord = card(root, "DISCORD НА ТЕЛЕФОНЕ");
        discordStatus = statRow(discord, "Статус");
        discordUsage = statRow(discord, "В фокусе сегодня");
        discordLast = statRow(discord, "Последний запуск");
        discordWifi = statRow(discord, "Трафик Wi-Fi");
        discordMobile = statRow(discord, "Мобильный трафик");
        discordNote = text("", 11, DIM, false);
        discordNote.setLineSpacing(dp(2), 1f);
        LinearLayout.LayoutParams noteParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        noteParams.topMargin = dp(8);
        discord.addView(discordNote, noteParams);

        LinearLayout discordButtons = new LinearLayout(this);
        discordButtons.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams rowParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        rowParams.topMargin = dp(10);
        discord.addView(discordButtons, rowParams);

        Button openDiscord = button("Открыть Discord");
        Button discordSettings = button("Кэш и настройки");
        LinearLayout.LayoutParams half = new LinearLayout.LayoutParams(0, dp(44), 1f);
        LinearLayout.LayoutParams halfRight = new LinearLayout.LayoutParams(0, dp(44), 1f);
        halfRight.leftMargin = dp(8);
        discordButtons.addView(openDiscord, half);
        discordButtons.addView(discordSettings, halfRight);

        openDiscord.setOnClickListener(v -> {
            try {
                Intent launch = getPackageManager().getLaunchIntentForPackage(DiscordStats.PKG);
                if (launch == null) {
                    toast("Discord не установлен");
                } else {
                    startActivity(launch);
                }
            } catch (Throwable t) {
                toast("Не удалось открыть Discord");
            }
        });
        discordSettings.setOnClickListener(v -> {
            try {
                Intent info = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + DiscordStats.PKG));
                info.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(info);
                toast("Кнопка «Очистить кэш» — на этой странице");
            } catch (Throwable t) {
                toast("Не удалось открыть настройки Discord");
            }
        });

        // компьютер
        LinearLayout pcCard = card(root, "DISCORD НА КОМПЬЮТЕРЕ");
        urlInput = new EditText(this);
        urlInput.setHint("192.168.0.5:8765");
        urlInput.setHintTextColor(DIM);
        urlInput.setTextColor(TEXT);
        urlInput.setTextSize(14);
        urlInput.setSingleLine(true);
        urlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        urlInput.setBackground(rounded(LINE, dp(10)));
        urlInput.setPadding(dp(12), dp(10), dp(12), dp(10));
        LinearLayout.LayoutParams inputParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        inputParams.topMargin = dp(10);
        pcCard.addView(urlInput, inputParams);

        Button connect = button("Подключить");
        LinearLayout.LayoutParams btnParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(44));
        btnParams.topMargin = dp(10);
        pcCard.addView(connect, btnParams);
        connect.setOnClickListener(v -> connectToPc());

        pcStatus = text("не подключено", 12, DIM, false);
        LinearLayout.LayoutParams statusParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        statusParams.topMargin = dp(12);
        pcCard.addView(pcStatus, statusParams);

        pcSummary = text("", 15, TEXT, true);
        pcCard.addView(pcSummary);

        pcProcs = text("", 12, TEXT, false);
        pcProcs.setTypeface(Typeface.MONOSPACE);
        pcProcs.setTextIsSelectable(true);
        LinearLayout.LayoutParams procsParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        procsParams.topMargin = dp(6);
        pcCard.addView(pcProcs, procsParams);

        TextView footer = text("LikeFrag Mobile 1.2.0 · без рекламы и сбора данных", 11, DIM, false);
        footer.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams footerParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        footerParams.topMargin = dp(14);
        root.addView(footer, footerParams);

        return scroll;
    }

    private LinearLayout card(LinearLayout parent, String title) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(rounded(CARD, dp(14)));
        card.setPadding(dp(14), dp(12), dp(14), dp(14));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(14);
        parent.addView(card, params);

        TextView head = text(title, 10, DIM, true);
        head.setLetterSpacing(0.08f);
        card.addView(head);
        return card;
    }

    private TextView statRow(LinearLayout card, String label) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(9), 0, 0);
        row.addView(text(label, 13, DIM, false),
                new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        TextView value = text("—", 14, TEXT, true);
        value.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        value.setGravity(Gravity.END);
        row.addView(value);
        card.addView(row);
        return value;
    }

    private Button button(String label) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(Color.parseColor("#0B1020"));
        b.setTextSize(13);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setBackground(rounded(ACCENT, dp(10)));
        return b;
    }

    private TextView text(String value, int sizeSp, int color, boolean bold) {
        TextView tv = new TextView(this);
        tv.setText(value);
        tv.setTextSize(sizeSp);
        tv.setTextColor(color);
        if (bold) tv.setTypeface(Typeface.DEFAULT_BOLD);
        return tv;
    }

    private GradientDrawable rounded(int color, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(radius);
        return d;
    }

    private int dp(int value) {
        return Math.round(getResources().getDisplayMetrics().density * value);
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }

    // ---------------- данные ----------------

    private void updatePhone() {
        PhoneStats.Snapshot s;
        try {
            s = phone.read();
        } catch (Throwable t) {
            return;
        }
        cpuValue.setText(s.cpuPercent >= 0 ? s.cpuPercent + " %" : "н/д");
        cpuValue.setTextColor(s.cpuPercent >= 75 ? BAD : (s.cpuPercent >= 45 ? WARN : TEXT));

        memValue.setText(String.format(Locale.getDefault(), "%d%% · %d / %d МБ",
                s.memPercent, s.memUsedMb, s.memTotalMb));
        memValue.setTextColor(s.memPercent >= 85 ? BAD : (s.memPercent >= 65 ? WARN : TEXT));

        batteryValue.setText(batteryText());
        diskValue.setText(String.format(Locale.getDefault(), "свободно %.1f из %.1f ГБ",
                s.diskFreeGb100 / 10.0, s.diskTotalGb100 / 10.0));
        long hours = s.uptimeMinutes / 60;
        uptimeValue.setText(String.format(Locale.getDefault(), "%d ч %d мин", hours, s.uptimeMinutes % 60));
    }

    private String batteryText() {
        try {
            BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
            if (bm == null) return "н/д";
            int percent = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY);
            boolean charging = android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.M
                    && bm.isCharging();
            if (percent < 0) return "н/д";
            return percent + " %" + (charging ? " · зарядка" : "");
        } catch (Throwable t) {
            return "н/д";
        }
    }

    private void updateDiscord() {
        DiscordStats.Info info;
        try {
            info = DiscordStats.read(this);
        } catch (Throwable t) {
            return;
        }

        permissionCard.setVisibility(info.usageAllowed ? View.GONE : View.VISIBLE);

        if (!info.installed) {
            discordStatus.setText("не установлен");
            discordStatus.setTextColor(DIM);
            discordUsage.setText("—");
            discordLast.setText("—");
            discordWifi.setText("—");
            discordMobile.setText("—");
            discordNote.setText("Приложение Discord на этом телефоне не найдено.");
            return;
        }

        discordStatus.setText(info.usageAllowed ? "установлен" : "установлен · нет доступа к статистике");
        discordStatus.setTextColor(info.usageAllowed ? ACCENT : WARN);

        if (!info.usageAllowed) {
            discordUsage.setText("нет доступа");
            discordLast.setText("нет доступа");
            discordWifi.setText("нет доступа");
            discordMobile.setText("нет доступа");
            discordNote.setText("Разреши «Доступ к использованию» в карточке сверху — и здесь появятся "
                    + "время в фокусе и трафик. Без root Android не даёт менять приоритеты Discord и "
                    + "чистить его кэш из другого приложения: кэш — через кнопку «Кэш и настройки».");
            return;
        }

        discordUsage.setText(DiscordStats.humanDuration(info.foregroundMs));
        if (info.lastUsed > 0) {
            SimpleDateFormat fmt = new SimpleDateFormat("HH:mm", Locale.getDefault());
            discordLast.setText(fmt.format(new Date(info.lastUsed)));
        } else {
            discordLast.setText("—");
        }
        discordWifi.setText(DiscordStats.humanBytes(info.wifiBytes));
        discordMobile.setText(DiscordStats.humanBytes(info.mobileBytes));
        discordNote.setText(info.trafficNote.isEmpty()
                ? "Трафик — за сегодня. Кэш чистится в системной карточке Discord: кнопка ниже."
                : info.trafficNote + ". Кэш — в системной карточке Discord.");
    }

    private void connectToPc() {
        String normalized = PcClient.normalize(urlInput.getText().toString());
        if (normalized == null) {
            pcStatus.setText("введите адрес панели");
            pcStatus.setTextColor(WARN);
            return;
        }
        pcUrl = normalized;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_URL, normalized).apply();
        pcStatus.setText("подключаюсь…");
        pcStatus.setTextColor(DIM);
        requestPc();
    }

    private void requestPc() {
        final String url = pcUrl;
        if (url == null || !fetching.compareAndSet(false, true)) {
            return;
        }
        net.execute(() -> {
            try {
                JSONObject data = PcClient.fetch(url);
                lastFetchOk = System.currentTimeMillis();
                runOnUiThread(() -> renderPc(data));
            } catch (Exception exc) {
                final String reason = exc.getMessage() == null ? exc.getClass().getSimpleName() : exc.getMessage();
                runOnUiThread(() -> {
                    pcStatus.setText("нет связи с ПК: " + reason);
                    pcStatus.setTextColor(BAD);
                });
            } finally {
                fetching.set(false);
            }
        });
    }

    private void renderPc(JSONObject data) {
        boolean running = data.optBoolean("running", false);
        int score = data.optInt("load_score", 0);
        double cpu = data.optDouble("cpu_total", 0);
        double ramMb = data.optDouble("ram_mb", 0);
        double ramPct = data.optDouble("ram_percent", 0);
        double sysCpu = data.optDouble("system_cpu", 0);

        pcStatus.setText(String.format(Locale.getDefault(), "обновлено %tT · %s",
                lastFetchOk, running ? "Discord запущен" : "Discord не запущен"));
        pcStatus.setTextColor(running ? ACCENT : DIM);

        pcSummary.setText(String.format(Locale.getDefault(),
                "Индекс %d/100 · CPU %.1f%% · ОЗУ %.0f МБ (%.1f%%)",
                score, cpu, ramMb, ramPct));
        pcSummary.setTextColor(score >= 75 ? BAD : (score >= 50 ? WARN : TEXT));

        StringBuilder sb = new StringBuilder();
        sb.append(String.format(Locale.getDefault(), "Система: CPU %.0f%% · ОЗУ %.1f%%", sysCpu,
                data.optDouble("system_ram_percent", 0)));
        JSONArray procs = data.optJSONArray("procs");
        if (procs != null && procs.length() > 0) {
            sb.append("\n");
            int limit = Math.min(procs.length(), 8);
            for (int i = 0; i < limit; i++) {
                JSONObject p = procs.optJSONObject(i);
                if (p == null) continue;
                sb.append(String.format(Locale.getDefault(), "%-14s %5.1f%% %5.0f МБ%n",
                        shorten(p.optString("kind_label", "процесс")),
                        p.optDouble("cpu", 0), p.optDouble("mem_mb", 0)));
            }
        }
        pcProcs.setText(sb.toString());
    }

    private String shorten(String value) {
        if (value.length() <= 14) return value;
        return value.substring(0, 13) + ".";
    }
}
