// SPDX-License-Identifier: MIT
package org.roomcaptions.reader;

import java.net.URI;
import java.net.URL;

final class Invite {
    private static final String TOKEN = "[A-Za-z0-9_-]{32,128}";
    final URI origin;
    final String token;
    final boolean localHttp;

    private Invite(URI origin, String token, boolean localHttp) {
        this.origin = origin;
        this.token = token;
        this.localHttp = localHttp;
    }

    static Invite parse(String raw) {
        if (raw == null || raw.length() > 2048) throw invalid();
        try {
            URI uri = new URI(raw.trim());
            String scheme = uri.getScheme();
            String host = uri.getHost();
            int port = uri.getPort();
            boolean local = "http".equals(scheme);
            String token = uri.getRawFragment();
            if ((!local && !"https".equals(scheme)) || host == null
                    || !host.matches("[A-Za-z0-9.-]+") || host.endsWith(".")
                    || uri.getRawUserInfo() != null || uri.getRawQuery() != null
                    || !"/read".equals(uri.getRawPath()) || token == null || !token.matches(TOKEN)
                    || port == 0 || port > 65535
                    || !uri.getRawAuthority().equals(host + (port == -1 ? "" : ":" + port))
                    || (local && !privateIpv4(host))) throw invalid();
            return new Invite(new URI(scheme, null, host, port, null, null, null), token, local);
        } catch (java.net.URISyntaxException e) {
            // Do not preserve the syntax exception: it includes the secret invite.
            throw invalid();
        }
    }

    private static IllegalArgumentException invalid() {
        return new IllegalArgumentException("Use an HTTPS room link or a private IPv4 hotspot link.");
    }

    private static boolean privateIpv4(String host) {
        if (!host.matches("(0|[1-9][0-9]{0,2})(\\.(0|[1-9][0-9]{0,2})){3}")) return false;
        String[] parts = host.split("\\.");
        int[] octets = new int[4];
        for (int i = 0; i < octets.length; i++) {
            octets[i] = Integer.parseInt(parts[i]);
            if (octets[i] > 255) return false;
        }
        return octets[0] == 10 || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
                || (octets[0] == 192 && octets[1] == 168);
    }

    URL endpoint() throws java.net.MalformedURLException {
        return origin.resolve("/api/reader/status").toURL();
    }
}
