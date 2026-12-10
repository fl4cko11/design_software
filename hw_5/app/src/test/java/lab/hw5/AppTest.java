package lab.hw5;

import io.qameta.allure.Feature;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

@Feature("HTTP API and configuration")
class AppTest {
    @Test
    @DisplayName("Health returns deployed artifact version")
    void healthContainsVersion() {
        var response = App.route("GET", "/health", "build-12-aabbcc", "hello");
        assertEquals(200, response.status());
        assertEquals("{\"status\":\"ok\",\"version\":\"build-12-aabbcc\"}", response.body());
    }

    @Test
    @DisplayName("Root returns configured message")
    void configuredMessage() {
        assertEquals("{\"message\":\"hello\"}", App.route("GET", "/", "v1", "hello").body());
    }

    @Test
    @DisplayName("Unknown endpoint returns 404")
    void unknownPath() {
        assertEquals(404, App.route("GET", "/missing", "v1", "hello").status());
    }

    @ParameterizedTest
    @ValueSource(strings = {"POST", "PUT", "DELETE"})
    @DisplayName("Unsupported HTTP methods return 405")
    void unsupportedMethod(String method) {
        assertEquals(405, App.route(method, "/health", "v1", "hello").status());
    }

    @Test
    @DisplayName("JSON escapes quotes, slash and control characters")
    void escapedJson() {
        assertEquals("\"a\\\"\\\\\\u000a\"", App.quote("a\"\\\n"));
        assertEquals("\"Привет\"", App.quote("Привет"));
    }

    @ParameterizedTest
    @ValueSource(strings = {"1024", "8080", "65535"})
    @DisplayName("Valid application ports are accepted")
    void validPort(String port) {
        assertEquals(Integer.parseInt(port), App.parsePort(port));
    }

    @ParameterizedTest
    @ValueSource(strings = {"0", "80", "65536", "abc", ""})
    @DisplayName("Invalid ports are rejected before startup")
    void invalidPort(String port) {
        assertThrows(IllegalArgumentException.class, () -> App.parsePort(port));
    }
}
