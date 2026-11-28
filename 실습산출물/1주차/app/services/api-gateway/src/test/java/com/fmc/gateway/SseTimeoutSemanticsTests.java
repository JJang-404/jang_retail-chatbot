// FMC W1-P4-02 신규 — 리테일에 없음.
// 설계서 §2.2 "확인 필요: response-timeout이 SSE에서 '응답 전체 시간'인지 '읽기 사이 최대 간격'인지"를 실측한다.
package com.fmc.gateway;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.reactive.server.WebTestClient;
import org.springframework.web.reactive.function.client.WebClient;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * chat-stream 라우트의 {@code metadata.response-timeout}이 SSE에서 어떻게 동작하는지 축소 시간으로 잰다.
 *
 * <p>라우트 타임아웃을 1.5초로 줄인 별도 컨텍스트. 하위 chat-service는 JDK 내장 HttpServer로 대신한다
 * (WireMock chunked dribble은 첫 조각과 함께 헤더를 늦게 보내 "헤더 뒤 간격"을 만들 수 없음 — 1회차 실측).
 * 시나리오는 요청 헤더 {@code X-Test-Scenario}로 고른다(게이트웨이가 그대로 전달).
 * <ol>
 *   <li>late-headers: 헤더가 2.5초 늦음 → 504 UPSTREAM_TIMEOUT 기대</li>
 *   <li>steady: 헤더 즉시, 이벤트 4개를 1초 간격(전체 약 3초 &gt; 1.5초) → 전부 도착 기대(전체 시간 아님)</li>
 *   <li>idle-gap: 헤더 즉시, 이벤트 1 → 3초 쉼 → 이벤트 2 → 전부 도착 기대(읽기 간격도 아님)</li>
 * </ol>
 * 결론: response-timeout은 "하위 응답 헤더가 올 때까지"만 잰다. 헤더 뒤 스트림 길이·간격은 제한하지 않는다.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class SseTimeoutSemanticsTests {

	static final HttpServer UPSTREAM;

	static {
		try {
			UPSTREAM = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		}
		catch (IOException ex) {
			throw new IllegalStateException(ex);
		}
		UPSTREAM.setExecutor(java.util.concurrent.Executors.newCachedThreadPool());
		UPSTREAM.createContext("/api/chat/stream", SseTimeoutSemanticsTests::handle);
		UPSTREAM.start();
	}

	@AfterAll
	static void stop() {
		UPSTREAM.stop(0);
	}

	@DynamicPropertySource
	static void props(DynamicPropertyRegistry registry) {
		String url = "http://127.0.0.1:" + UPSTREAM.getAddress().getPort();
		registry.add("CHAT_SERVICE_URL", () -> url);
		registry.add("FMC_DATA_URL", () -> url);
		registry.add("CHAT_STREAM_RESPONSE_TIMEOUT_MS", () -> "1500");
	}

	@Value("${local.server.port}")
	int port;

	private static String event(int seq) {
		return "event: token\ndata: {\"seq\":" + seq + "}\n\n";
	}

	private static void handle(HttpExchange exchange) throws IOException {
		exchange.getRequestBody().readAllBytes();
		String scenario = exchange.getRequestHeaders().getFirst("X-Test-Scenario");
		try {
			if ("late-headers".equals(scenario)) {
				Thread.sleep(2500);
			}
			exchange.getResponseHeaders().set("Content-Type", "text/event-stream");
			exchange.sendResponseHeaders(200, 0); // 0 = chunked, 헤더를 지금 보낸다
			try (OutputStream out = exchange.getResponseBody()) {
				switch (scenario == null ? "" : scenario) {
					case "steady" -> {
						for (int i = 1; i <= 4; i++) {
							if (i > 1) {
								Thread.sleep(1000);
							}
							out.write(event(i).getBytes(StandardCharsets.UTF_8));
							out.flush();
						}
					}
					case "idle-gap" -> {
						out.write(event(1).getBytes(StandardCharsets.UTF_8));
						out.flush();
						Thread.sleep(3000);
						out.write(event(2).getBytes(StandardCharsets.UTF_8));
						out.flush();
					}
					default -> {
						out.write(event(1).getBytes(StandardCharsets.UTF_8));
						out.flush();
					}
				}
			}
		}
		catch (InterruptedException ex) {
			Thread.currentThread().interrupt();
		}
		catch (IOException ex) {
			// 게이트웨이가 먼저 끊은 경우(late-headers) — 무시
		}
	}

	private List<Long> streamArrivals(String scenario) {
		long start = System.nanoTime();
		return WebClient.create("http://localhost:" + port)
				.post().uri("/api/chat/stream")
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.TEXT_EVENT_STREAM)
				.header("X-Test-Scenario", scenario)
				.bodyValue("{\"message\":\"x\",\"mode\":\"operator\"}")
				.retrieve()
				.bodyToFlux(new ParameterizedTypeReference<ServerSentEvent<String>>() {
				})
				.map(e -> (System.nanoTime() - start) / 1_000_000)
				.collectList()
				.block(Duration.ofSeconds(20));
	}

	@Test
	@DisplayName("헤더가 타임아웃(1.5초)보다 늦으면(2.5초) 504 UPSTREAM_TIMEOUT")
	void lateHeadersTimeOut() {
		WebTestClient.bindToServer().baseUrl("http://localhost:" + port).responseTimeout(Duration.ofSeconds(10)).build()
				.post().uri("/api/chat/stream")
				.contentType(MediaType.APPLICATION_JSON)
				.header("X-Test-Scenario", "late-headers")
				.bodyValue("{\"message\":\"x\",\"mode\":\"operator\"}")
				.exchange()
				.expectStatus().isEqualTo(504)
				.expectBody().jsonPath("$.code").isEqualTo("UPSTREAM_TIMEOUT");
	}

	@Test
	@DisplayName("헤더가 바로 오면 전체 약 3초 스트림(타임아웃 1.5초)도 끊기지 않고 이벤트 4개가 모두 온다")
	void longStreamIsNotCutByResponseTimeout() {
		List<Long> arrivals = streamArrivals("steady");
		System.out.printf("SSE steady: arrivals(ms)=%s (route response-timeout 1500 ms)%n", arrivals);
		assertThat(arrivals).hasSize(4);
		assertThat(arrivals.get(3)).as("스트림 전체 시간이 타임아웃보다 길어야 의미가 있다").isGreaterThan(2_500L);
	}

	@Test
	@DisplayName("헤더가 바로 오면 이벤트 사이 간격이 타임아웃보다 길어도(3초 > 1.5초) 끊기지 않는다")
	void idleGapLongerThanTimeoutIsNotCut() {
		List<Long> arrivals = streamArrivals("idle-gap");
		System.out.printf("SSE idle gap: arrivals(ms)=%s (route response-timeout 1500 ms)%n", arrivals);
		assertThat(arrivals).hasSize(2);
		assertThat(arrivals.get(1) - arrivals.get(0)).as("간격이 타임아웃보다 길어야 의미가 있다").isGreaterThan(2_000L);
	}

}
