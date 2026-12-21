// SPDX-License-Identifier: MIT
package org.roomcaptions.reader;

public final class ReaderTest {
    private static final String TOKEN = "abcdefghijklmnopqrstuvwxyz0123456789";
    private static Invite invite(String origin) {
        return Invite.parse(origin + "/read#" + TOKEN);
    }

    private static void rejected(String raw) {
        try {
            Invite.parse(raw);
        } catch (IllegalArgumentException ex) {
            if (ex.toString().contains(TOKEN)) throw new AssertionError("Invite token leaked");
            return;
        }
        throw new AssertionError("Invalid invite accepted");
    }

    public static void main(String[] args) throws Exception {
        for (String host : new String[] {"10.1.2.3", "172.16.0.1", "172.31.0.1", "192.168.0.99"}) {
            Invite local = invite("http://" + host + ":8766");
            if (!local.localHttp || !local.endpoint().toString().equals(
                    "http://" + host + ":8766/api/reader/status")) throw new AssertionError();
        }
        for (String origin : new String[] {"https://guest.example.net", "https://room.tailnet.ts.net",
                                           "https://192.168.1.10:8766"}) {
            Invite secure = invite(origin);
            if (secure.localHttp || !secure.endpoint().toString().equals(
                    origin + "/api/reader/status") || !TOKEN.equals(secure.token)) throw new AssertionError();
        }
        for (String host : new String[] {"127.0.0.1", "172.32.0.1", "100.64.0.8", "192.169.0.1",
                                         "010.0.0.1", "10.0.0.256", "room.lan", "10.0.0.1.example.org",
                                         "2130706433", "10.0.1", "169.254.1.1", "0.0.0.0", "224.1.1.1",
                                         "10.0.0.1:0", "10.0.0.1:65536", "10.0.0.1:08766"}) {
            rejected("http://" + host + "/read#" + TOKEN);
        }
        for (String link : new String[] {
                "https://secret@example.com/read#" + TOKEN,
                "https://example.com/read?key=1#" + TOKEN,
                "https://example.com/read/extra#" + TOKEN,
                "https://example.com/read#short",
                "https://a.com/%72ead#" + TOKEN,
                "https://example.com/read#%0a" + TOKEN,
                "file:///read#" + TOKEN,
                "https://[::1]/read#" + TOKEN}) rejected(link);
        if (args.length != 0) {
            Invite incoming = invite(args[0]);
            ReaderClient.Response response = ReaderClient.fetch(incoming);
            if (response.code != Integer.parseInt(args[1])) throw new AssertionError("Unexpected status");
            if (response.code == 200 && !response.body.contains("Synthetic caption")) {
                throw new AssertionError("Caption missing");
            }
        }
        System.out.println("Reader invite checks passed");
    }
}
