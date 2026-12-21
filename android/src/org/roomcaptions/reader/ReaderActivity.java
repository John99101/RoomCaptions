// SPDX-License-Identifier: MIT
package org.roomcaptions.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.SSLException;
import org.json.JSONArray;
import org.json.JSONObject;

public final class ReaderActivity extends Activity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private Invite active;
    private long generation;
    private boolean foreground;
    private TextView status, transcript;
    private EditText link;
    private Button join, leave;
    private ScrollView scroll;
    private int size = 28;
    private final Runnable poll = this::request;

    @Override public void onCreate(Bundle ignored) {
        super.onCreate(ignored);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(13, 18, 30));
        int pad = dp(14);
        root.setPadding(pad, pad, pad, pad);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets edges = insets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(pad + edges.left, pad + edges.top, pad + edges.right, pad + edges.bottom);
            }
            return insets;
        });
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        setContentView(root);

        TextView title = label("RoomCaptions", 24);
        if (Build.VERSION.SDK_INT >= 28) title.setAccessibilityHeading(true);
        root.addView(title);
        status = label("Scan the room QR with your camera, then paste the full link below.", 16);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        root.addView(status);

        link = new EditText(this);
        link.setTextColor(Color.WHITE);
        link.setHintTextColor(0xffbfcee1);
        link.setHint("Paste room link");
        link.setSingleLine(true);
        link.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                          | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        link.setImeOptions(EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING | EditorInfo.IME_ACTION_GO);
        link.setSaveEnabled(false);
        link.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        link.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            startJoin();
            return true;
        });
        root.addView(link);

        LinearLayout controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.HORIZONTAL);
        root.addView(controls);
        join = button("Join", "Join room", this::startJoin);
        leave = button("Leave", "Leave room", () -> clear("You left the room."));
        controls.addView(join);
        controls.addView(leave);
        controls.addView(button("A−", "Smaller captions", () -> resize(-4)));
        controls.addView(button("A+", "Larger captions", () -> resize(4)));
        leave.setVisibility(View.GONE);

        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        transcript = label("", size);
        transcript.setLineSpacing(dp(4), 1.06f);
        scroll.addView(transcript);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private TextView label(String content, int font) {
        TextView view = new TextView(this);
        view.setTextColor(Color.WHITE);
        view.setTextSize(font);
        view.setText(content);
        view.setPadding(0, dp(6), 0, dp(6));
        return view;
    }

    private Button button(String text, String description, Runnable onClick) {
        Button b = new Button(this);
        b.setText(text);
        b.setContentDescription(description);
        b.setMinWidth(dp(52));
        b.setMinHeight(dp(48));
        b.setOnClickListener(v -> onClick.run());
        return b;
    }

    private void resize(int delta) {
        size = Math.max(16, Math.min(60, size + delta));
        transcript.setTextSize(size);
    }

    private void startJoin() {
        if (active != null) return;
        Invite invite;
        try {
            invite = Invite.parse(link.getText().toString());
        } catch (IllegalArgumentException ex) {
            status.setText(ex.getMessage());
            return;
        }
        if (invite.localHttp) {
            new AlertDialog.Builder(this).setTitle("Unencrypted hotspot connection")
                .setMessage("Others on this network may read captions or copy your invite. "
                    + "Only join from a private hotspot you trust. Use HTTPS for sensitive rooms.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Join hotspot", (dialog, which) -> activate(invite))
                .show();
        } else {
            activate(invite);
        }
    }

    private void activate(Invite invite) {
        generation++;
        ui.removeCallbacks(poll);
        active = invite;
        InputMethodManager keyboard = getSystemService(InputMethodManager.class);
        if (keyboard != null) keyboard.hideSoftInputFromWindow(link.getWindowToken(), 0);
        link.setText("");
        link.setVisibility(View.GONE);
        join.setVisibility(View.GONE);
        leave.setVisibility(View.VISIBLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setStatus("Connecting…");
        request();
    }

    private void clear(String message) {
        generation++;
        ui.removeCallbacks(poll);
        active = null;
        link.setText("");
        link.setVisibility(View.VISIBLE);
        join.setVisibility(View.VISIBLE);
        leave.setVisibility(View.GONE);
        transcript.setText("");
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setStatus(message);
    }

    private void setStatus(String message) {
        if (!message.contentEquals(status.getText())) status.setText(message);
    }

    private void request() {
        Invite invite = active;
        if (!foreground || invite == null) return;
        final long request = generation;
        worker.execute(() -> {
            ReaderClient.Response response = null;
            boolean badTrust = false;
            try {
                response = ReaderClient.fetch(invite);
            } catch (SSLException error) {
                badTrust = true;
            } catch (java.io.IOException | RuntimeException ignored) {
                // A failed request never logs invite contents or displays server text.
            }
            final ReaderClient.Response result = response;
            final boolean trustIssue = badTrust;
            ui.post(() -> {
                if (!foreground || generation != request) return;
                if (trustIssue) {
                    clear("Secure connection failed. Check the room address and certificate.");
                    return;
                }
                if (result != null && result.code == 410) {
                    clear("Room ended or invite expired. Ask the host for a new link.");
                    return;
                }
                if (result != null && (result.code == 401 || result.code == 403
                        || (result.code >= 300 && result.code < 400))) {
                    clear("This room may require browser sign-in. Open the original invite in your browser.");
                    return;
                }
                try {
                    if (result == null || result.code != 200) throw new IllegalStateException();
                    display(new JSONObject(result.body));
                    if (generation != request) return;
                } catch (org.json.JSONException | RuntimeException error) {
                    transcript.setText("");
                    setStatus("Connection interrupted. Retrying…");
                }
                ui.postDelayed(poll, 800);
            });
        });
    }

    private void display(JSONObject state) throws org.json.JSONException {
        if (!state.isNull("warning")) {
            transcript.setText("");
            setStatus("The room reported an issue. Ask the host to check the microphone.");
            return;
        }
        String mic = state.getString("mic");
        String statusText;
        switch (mic) {
            case "live": statusText = "Live captions"; break;
            case "paused": statusText = "Captions paused by the host"; break;
            case "starting": statusText = "Waiting for the room microphone"; break;
            case "off": clear("Room ended or microphone is off."); return;
            default: throw new org.json.JSONException("Unknown microphone state");
        }
        if (active.localHttp) statusText = "Unencrypted hotspot · " + statusText;
        setStatus(statusText);
        if (!"live".equals(mic)) {
            transcript.setText("");
            return;
        }
        JSONArray lines = state.getJSONArray("lines");
        StringBuilder text = new StringBuilder();
        for (int i = Math.max(0, lines.length() - 150); i < lines.length(); i++) {
            JSONObject line = lines.getJSONObject(i);
            if (text.length() != 0) text.append("\n\n");
            text.append(line.optString("speaker", "Unknown")).append(": ").append(line.getString("text"));
        }
        String captions = text.toString();
        if (!captions.contentEquals(transcript.getText())) {
            boolean nearBottom = !scroll.canScrollVertically(1)
                || transcript.getHeight() - scroll.getHeight() - scroll.getScrollY() < dp(50);
            transcript.setText(captions);
            if (nearBottom) scroll.post(() -> scroll.scrollTo(0, transcript.getHeight()));
        }
    }

    @Override protected void onStart() {
        super.onStart();
        foreground = true;
        request();
    }
    @Override protected void onStop() {
        foreground = false;
        if (active != null) clear("Connection closed while the app was in the background. Rejoin to resume.");
        super.onStop();
    }
    @Override protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        worker.shutdownNow();
        super.onDestroy();
    }
}
