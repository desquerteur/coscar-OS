// Read-only content provider for the log bundle that OctaveDiagnosticsBridge
// writes. A small stand-in for androidx FileProvider, which this build cannot
// use (androidx.core needs compileSdk 34, AGP 7.4.1 stops at 33).
//
// It serves nothing but the .zip files in getCacheDir()/diagnostics/, by bare
// file name, and only to apps that got a URI grant from the share intent.

package org.octave.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

public class OctaveLogProvider extends ContentProvider {
    // Must match android:authorities in AndroidManifest.xml
    public static final String AUTHORITY = "org.octave.app.diagnostics";

    public static File shareDir(Context context) {
        return new File(context.getCacheDir(), "diagnostics");
    }

    public static Uri uriFor(File file) {
        return new Uri.Builder().scheme("content").authority(AUTHORITY)
                .appendPath(file.getName()).build();
    }

    // The file a URI names, or null if it names anything but a bundle
    private File fileFor(Uri uri) {
        String name = uri.getLastPathSegment();
        if (name == null || uri.getPathSegments().size() != 1
                || !name.matches("[A-Za-z0-9._-]+\\.zip") || name.startsWith("."))
            return null;
        File file = new File(shareDir(getContext()), name);
        return file.isFile() ? file : null;
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        return "application/zip";
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (mode == null || !mode.equals("r"))
            throw new FileNotFoundException("read-only");
        File file = fileFor(uri);
        if (file == null)
            throw new FileNotFoundException(uri.toString());
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    // Mail and chat apps ask for the name and size before they attach a file
    @Override
    public Cursor query(Uri uri, String[] projection, String selection,
                        String[] selectionArgs, String sortOrder) {
        File file = fileFor(uri);
        if (file == null)
            return null;
        String[] columns = projection != null ? projection
                : new String[] {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        Object[] row = new Object[columns.length];
        for (int i = 0; i < columns.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(columns[i]))
                row[i] = file.getName();
            else if (OpenableColumns.SIZE.equals(columns[i]))
                row[i] = file.length();
        }
        MatrixCursor cursor = new MatrixCursor(columns, 1);
        cursor.addRow(row);
        return cursor;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("read-only");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only");
    }
}
