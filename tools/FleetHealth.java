import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.Pattern;

/** Loopback-only health checks. Registry is generated, contains read digests only. */
public final class FleetHealth {
    private static final ExecutorService probes = Executors.newFixedThreadPool(10);
    private static final Pattern CONNECTED = Pattern.compile("\"connected\"\\s*:\\s*true\\b");
    private final String id, digest, path;
    private final Map<String,String> urls = new LinkedHashMap<>();
    private long last;
    private String cached, previous;

    FleetHealth(String line) {
        String[] f = line.split(" ");
        if (f.length != 6 || !f[0].matches("[a-z0-9][a-z0-9-]{0,31}") || !f[1].matches("[a-f0-9]{64}"))
            throw new IllegalArgumentException("Invalid fleet entry");
        id = f[0];
        digest = f[1];
        path = "/robot-api/dogs/" + id + "/health";
        String base = "/api/dogs/" + id;
        urls.put("video", address(f[2], base + "/diagnostics/video"));
        urls.put("navigation", address(f[3], base + "/diagnostics/navigation"));
        urls.put("pointcloud", address(f[4], base + "/diagnostics/pointcloud"));
        urls.put("telemetry", address(f[4], base + "/diagnostics/telemetry"));
        if (!f[5].equals("0")) urls.put("control", address(f[5], base + "/control/status"));
    }

    static String address(String port, String route) {
        int p = Integer.parseInt(port);
        if (p < 1024 || p > 65535) throw new IllegalArgumentException("Invalid port");
        return "http://127.0.0.1:" + p + route;
    }

    private String probe(String key, String auth) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection)new URL(urls.get(key)).openConnection(Proxy.NO_PROXY);
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("Authorization", auth);
            c.setConnectTimeout(1000);
            c.setReadTimeout(7500);
            int code = c.getResponseCode();
            if (code != 200) return "http_" + code;
            if (!key.equals("control")) {
                if (!id.equals(c.getHeaderField("X-Device-ID"))) return "mismatch";
                String state = c.getHeaderField("X-Service-State");
                return state != null && state.matches("online|idle|unavailable|no_publisher") ? state : "unknown";
            }
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
                String data = reader.readLine();
                if (data == null || !data.matches(".*\"device_id\"\\s*:\\s*\"" + id + "\".*")) return "mismatch";
                return CONNECTED.matcher(data).find() ? "online" : "disconnected";
            }
        } catch (SocketTimeoutException e) {
            return "timeout";
        } catch (IOException e) {
            return "unreachable";
        } finally {
            if (c != null) c.disconnect();
        }
    }

    synchronized String report(String auth) {
        if (cached != null && System.nanoTime() - last < 10000000000L) return cached;
        Map<String,CompletableFuture<String>> pending = new LinkedHashMap<>();
        for (String k : urls.keySet()) pending.put(k, CompletableFuture.supplyAsync(() -> probe(k, auth), probes));
        StringJoiner json = new StringJoiner(",", "{", "}");
        int up = 0, down = 0;
        for (String k : pending.keySet()) {
            String v = pending.get(k).join();
            if ("online".equals(v) || "idle".equals(v)) up++;
            if ("timeout".equals(v) || "unreachable".equals(v)) down++;
            json.add("\"" + k + "\":\"" + v + "\"");
        }
        String status = up == urls.size() ? "ok" : down == urls.size() ? "offline" : "degraded";
        if (!json.toString().equals(previous)) {
            previous = json.toString();
            System.err.println(id + " " + status + " " + previous);
        }
        last = System.nanoTime();
        cached = "{\"device_id\":\"" + id + "\",\"version\":1,\"observed_at\":" +
            System.currentTimeMillis()/1000 + ",\"status\":\"" + status + "\",\"services\":" + json + "}";
        return cached;
    }

    private boolean authorized(String auth) {
        if (auth == null || !auth.startsWith("Bearer ") || auth.length() < 39) return false;
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(auth.substring(7).getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder();
            for (byte b : hash) hex.append(String.format("%02x", b));
            return MessageDigest.isEqual(hex.toString().getBytes(StandardCharsets.US_ASCII),
                                         digest.getBytes(StandardCharsets.US_ASCII));
        } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }

    void handle(HttpExchange req) throws IOException {
        try {
            req.getResponseHeaders().set("Cache-Control", "no-store");
            req.getResponseHeaders().set("Content-Type", "application/json");
            req.getResponseHeaders().set("Access-Control-Allow-Origin", "*");
            req.getResponseHeaders().set("Access-Control-Allow-Headers", "Authorization");
            req.getResponseHeaders().set("Access-Control-Allow-Methods", "GET, OPTIONS");
            if (!path.equals(req.getRequestURI().getPath())) { req.sendResponseHeaders(404,-1); return; }
            if ("OPTIONS".equals(req.getRequestMethod())) { req.sendResponseHeaders(204,-1); return; }
            if (!"GET".equals(req.getRequestMethod())) { req.sendResponseHeaders(405,-1); return; }
            String auth = req.getRequestHeaders().getFirst("Authorization");
            if (!authorized(auth)) { req.sendResponseHeaders(401,-1); return; }
            byte[] body = report(auth).getBytes(StandardCharsets.UTF_8);
            req.sendResponseHeaders(200,body.length);
            req.getResponseBody().write(body);
        } finally { req.close(); }
    }

    public static void main(String[] args) throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", Integer.parseInt(args[1])), 32);
        for (String line : Files.readAllLines(Paths.get(args[0]))) {
            FleetHealth device = new FleetHealth(line);
            server.createContext(device.path, device::handle);
        }
        server.setExecutor(new ThreadPoolExecutor(8,8,0L,TimeUnit.SECONDS,
                new ArrayBlockingQueue<Runnable>(32),new ThreadPoolExecutor.CallerRunsPolicy()));
        server.start();
    }
}
