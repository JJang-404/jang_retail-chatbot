package com.fmc.chat.support;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import io.netty.buffer.Unpooled;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.netty.DisposableServer;
import reactor.netty.http.server.HttpServer;

/**
 * 테스트용 가짜 fmc-agent(상류). 출처(J-6): 리테일 StubOrchestrator 복사. Reactor Netty 로 임의 포트에 {@code POST /v1/agent/stream}을 연다.
 *
 * <p>테스트마다 {@link #scenario}를 바꿔 정상 스트림·error 이벤트·끊김·무응답·HTTP 503 을 재현하고,
 * 받은 요청 본문과 X-Request-Id 를 기록해 둔다.
 */
public final class StubOrchestrator {

	/** 응답 시나리오. frames 는 SSE 원문 조각(이벤트마다 하나, 바로 flush). */
	public record Scenario(int status, Flux<String> frames) {

		public static Scenario sse(Flux<String> frames) {
			return new Scenario(200, frames);
		}

		public static Scenario sse(List<String> frames) {
			return sse(Flux.fromIterable(frames));
		}

		public static Scenario httpError(int status) {
			return new Scenario(status, Flux.just("{\"code\":\"UNAVAILABLE\",\"message\":\"stub\",\"request_id\":\"x\"}"));
		}
	}

	public static final AtomicReference<String> lastBody = new AtomicReference<>();
	public static final AtomicReference<String> lastRequestId = new AtomicReference<>();
	public static volatile Scenario scenario = Scenario.sse(Flux.empty());

	private static DisposableServer server;

	private StubOrchestrator() {
	}

	/** SSE 한 이벤트 원문: {@code event: <name>\ndata: <json>\n\n} */
	public static String frame(String event, String json) {
		return "event: " + event + "\ndata: " + json + "\n\n";
	}

	public static synchronized String baseUrl() {
		if (server == null) {
			server = HttpServer.create()
					.host("127.0.0.1")
					.port(0)
					.route(routes -> routes.post("/v1/agent/stream", (req, res) -> {
						lastRequestId.set(req.requestHeaders().get("X-Request-Id"));
						Scenario s = scenario;
						return req.receive().aggregate().asString(StandardCharsets.UTF_8).defaultIfEmpty("")
								.doOnNext(lastBody::set)
								.then(Mono.defer(() -> {
									if (s.status() != 200) {
										return res.status(s.status())
												.header("Content-Type", "application/json")
												.sendString(s.frames())
												.then();
									}
									return res.header("Content-Type", "text/event-stream")
											.send(s.frames().map(f -> Unpooled.copiedBuffer(f, StandardCharsets.UTF_8)),
													b -> true) // 이벤트마다 flush
											.then();
								}));
					}))
					.bindNow(Duration.ofSeconds(10));
		}
		return "http://127.0.0.1:" + server.port();
	}
}
