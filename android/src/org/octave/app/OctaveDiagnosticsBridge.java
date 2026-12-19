// Log sharing for the Diagnostics card (Settings > About), called from
// src/managers/diagnosticsmanager.cpp over JNI.
//
// The logs live in app-private storage, which no other app can read. This
// zips them together with a device-info text into getCacheDir()/diagnostics/
// and hands the zip to the system share sheet through OctaveLogProvider.

package org.octave.app;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.util.Log;
import android.widget.Toast;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

public class OctaveDiagnosticsBridge {
    private static final String TAG = "OctaveDiagnostics";

    // Keeps a double tap from zipping twice at once
    private static volatile boolean busy = false;

    /**
     * Zips the log files on a worker thread, then opens the share sheet.
     * emailOnly limits the choice to email apps. Returns false only if the
     * job could not start; later failures show as a toast.
     */
    public static boolean shareLogs(final Activity activity, final String logDir,
                                    final String subject, final String deviceInfo,
                                    final boolean emailOnly) {
        if (activity == null || logDir == null || busy)
            return false;
        busy = true;
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    File zip = writeZip(activity, new File(logDir), deviceInfo);
                    openShareSheet(activity, zip, subject, deviceInfo, emailOnly);
                } catch (IOException e) {
                    Log.e(TAG, "Cannot bundle logs", e);
                    toast(activity, "Cannot bundle logs: " + e.getMessage());
                } finally {
                    busy = false;
                }
            }
        }, "coscar-log-share").start();
        return true;
    }

    private static boolean isLogFile(String name) {
        return name.startsWith("octave") && (name.endsWith(".log") || name.contains(".log."));
    }

    private static File writeZip(Activity activity, File logDir, String deviceInfo)
            throws IOException {
        File outDir = OctaveLogProvider.shareDir(activity);
        if (!outDir.isDirectory() && !outDir.mkdirs())
            throw new IOException("cannot create " + outDir);
        // Only the newest bundle is kept
        File[] old = outDir.listFiles();
        if (old != null) {
            for (File f : old)
                f.delete();
        }

        String stamp = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
        File zipFile = new File(outDir, "coscar-OS-logs-" + stamp + ".zip");
        ZipOutputStream zip = new ZipOutputStream(new FileOutputStream(zipFile));
        try {
            zip.putNextEntry(new ZipEntry("device-info.txt"));
            zip.write((deviceInfo == null ? "" : deviceInfo).getBytes("UTF-8"));
            zip.closeEntry();

            File[] logs = logDir.listFiles();
            if (logs != null) {
                byte[] buffer = new byte[64 * 1024];
                for (File log : logs) {
                    if (!log.isFile() || !isLogFile(log.getName()))
                        continue;
                    zip.putNextEntry(new ZipEntry(log.getName()));
                    InputStream in = new FileInputStream(log);
                    try {
                        int n;
                        while ((n = in.read(buffer)) > 0)
                            zip.write(buffer, 0, n);
                    } finally {
                        in.close();
                    }
                    zip.closeEntry();
                }
            }
        } finally {
            zip.close();
        }
        return zipFile;
    }

    private static void openShareSheet(final Activity activity, File zip, String subject,
                                       String deviceInfo, boolean emailOnly) {
        Uri uri = OctaveLogProvider.uriFor(zip);
        final Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("application/zip");
        send.putExtra(Intent.EXTRA_STREAM, uri);
        send.putExtra(Intent.EXTRA_SUBJECT, subject);
        send.putExtra(Intent.EXTRA_TEXT, deviceInfo);
        // ClipData carries the read grant through the chooser to the target app
        send.setClipData(ClipData.newRawUri(zip.getName(), uri));
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        if (emailOnly)
            send.setSelector(new Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")));

        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    activity.startActivity(Intent.createChooser(send, "Send coscar-OS logs"));
                } catch (ActivityNotFoundException e) {
                    Log.w(TAG, "No app can receive the logs", e);
                    Toast.makeText(activity, "No app can receive the logs", Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    private static void toast(final Activity activity, final String text) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                Toast.makeText(activity, text, Toast.LENGTH_LONG).show();
            }
        });
    }
}
