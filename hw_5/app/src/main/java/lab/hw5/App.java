package lab.hw5;

import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;

/** HTTP-приложение без внешних runtime-зависимостей. */
public final class App {
    private App() { }

    public static void main(String[] args) throws IOException {
        int port = parsePort(System.getenv().getOrDefault("APP_PORT", "8080"));
        String version = System.getenv().getOrDefault("APP_VERSION", "dev");
        String message = System.getenv().getOrDefault("APP_MESSAGE", "Hello from Jenkins and Ansible!");
        HttpServer server = HttpServer.create(new InetSocketAddress("0.0.0.0", port), 16);
        server.createContext("/", exchange -> {
            Response response = route(exchange.getRequestMethod(), exchange.getRequestURI().getPath(),
                    version, message);
            byte[] body = response.body().getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
            if (response.status() == 405) {
                exchange.getResponseHeaders().set("Allow", "GET");
            }
            exchange.sendResponseHeaders(response.status(), body.length);
            try (var output = exchange.getResponseBody()) {
                output.write(body);
            }
        });
        Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(1)));
        server.start();
        System.out.println("HTTP server started on port " + port + ", version " + version);
    }

    static int parsePort(String text) {
        int port = Integer.parseInt(text);
        if (port < 1024 || port > 65535) {
            throw new IllegalArgumentException("APP_PORT must be between 1024 and 65535");
        }
        return port;
    }

    static Response route(String method, String path, String version, String message) {
        if (!"GET".equals(method)) {
            return new Response(405, "{\"error\":\"Method not allowed\"}");
        }
        if ("/health".equals(path)) {
            return new Response(200, "{\"status\":\"ok\",\"version\":" + quote(version) + "}");
        }
        if ("/".equals(path)) {
            return new Response(200, "{\"message\":" + quote(message) + "}");
        }
        return new Response(404, "{\"error\":\"Not found\"}");
    }

    static String quote(String text) {
        StringBuilder result = new StringBuilder("\"");
        for (char character : text.toCharArray()) {
            if (character == '"' || character == '\\') {
                result.append('\\').append(character);
            } else if (character < 0x20) {
                result.append(String.format("\\u%04x", (int) character));
            } else {
                result.append(character);
            }
        }
        return result.append('"').toString();
    }

    record Response(int status, String body) { }
}
