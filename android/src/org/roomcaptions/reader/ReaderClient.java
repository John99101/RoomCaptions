// SPDX-License-Identifier: MIT
package org.roomcaptions.reader;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.nio.charset.StandardCharsets;

final class ReaderClient {
    static final class Response {
        final int code;
        final String body;
        Response(int code, String body) { this.code = code; this.body = body; }
    }

    static Response fetch(Invite invite) throws IOException {
        HttpURLConnection conn = (HttpURLConnection) invite.endpoint().openConnection(Proxy.NO_PROXY);
        try {
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(2500);
            conn.setReadTimeout(2500);
            conn.setUseCaches(false);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Cache-Control", "no-store");
            conn.setRequestProperty("Authorization", "Bearer " + invite.token);
            int code = conn.getResponseCode();
            if (code != 200) return new Response(code, "");
            String contentType = conn.getContentType();
            if (contentType == null ||
                    !"application/json".equalsIgnoreCase(contentType.split(";", 2)[0].trim())) {
                return new Response(403, "");
            }
            try (InputStream stream = conn.getInputStream()) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buffer = new byte[4096];
                for (int n; (n = stream.read(buffer)) != -1;) {
                    if (bytes.size() + n > 1024 * 1024) throw new IOException("Response too large");
                    bytes.write(buffer, 0, n);
                }
                return new Response(code, new String(bytes.toByteArray(), StandardCharsets.UTF_8));
            }
        } finally {
            conn.disconnect();
        }
    }
}
