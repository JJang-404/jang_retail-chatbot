package com.fmc.chat;

import static com.fmc.chat.support.StubOrchestrator.frame;
import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;

import com.fmc.chat.support.StubOrchestrator;
import com.fmc.chat.support.StubOrchestrator.Scenario;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.netty.ByteBufFlux;
import reactor.netty.http.client.HttpClient;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * SSE 중계 통합 테스트 — 가짜 fmc-agent({@link StubOrchestrator})로 정상 중계·저장, error/끊김/타임아웃,
 * keep-alive·제목 요약, FMC done 추가 필드(refusal·sql·clarify.options·simulated) 중계를 시험한다.
 *
 * <p>출처(J-6): 리테일 ChatStreamIntegrationTest 복사 후 FMC 이벤트·mode=operator 로 수정하고 FMC 사례를 추가.
 */
class ChatStreamIntegrationTest extends IntegrationTestBase {

	private static final ParameterizedTypeReference<ServerSentEvent<String>> SSE =
			new ParameterizedTypeReference<>() {
			};

	// 스텁이 보내는 정상 시나리오(F1 수집 진단): agent → citation → token×3 → done (agent.yaml StreamEvent)
	private static final String AGENT = "{\"type\":\"agent\",\"node\":\"router\",\"status\":\"start\","
			+ "\"detail\":\"의도=F1 equipment_id=EQP-03\"}";
	private static final String CITATION = "{\"type\":\"citation\",\"id\":\"EQP-03#path\",\"source_type\":\"path_status\","
			+ "\"title\":\"EQP-03 경로 상태\",\"snippet\":\"collector 구간 heartbeat 끊김 14:05\",\"score\":null}";
	private static final String TOKEN1 = "{\"type\":\"token\",\"text\":\"EQP-03은 \"}";
	private static final String TOKEN2 = "{\"type\":\"token\",\"text\":\"수집기 구간에서 \"}";
	private static final String TOKEN3 = "{\"type\":\"token\",\"text\":\"14:05부터 끊겼습니다.\"}";
	private static final String DONE = "{\"type\":\"done\",\"route\":[\"router\",\"diag_agent\",\"critic\",\"responder\"],"
			+ "\"needs_review\":false,\"refusal\":null,\"sql\":null,\"simulated\":true,"
			+ "\"latency_ms\":{\"ttft\":120,\"total\":480}}";
	// F2 NL2SQL: 실행한 SQL 1개를 done.sql 로 받는다(FMC-F004-AC1)
	private static final String SQL = "SELECT equipment_id, count(*) FROM ops.alert GROUP BY equipment_id LIMIT 1000";
	private static final String DONE_SQL = "{\"type\":\"done\",\"route\":[\"router\",\"nl2sql_agent\",\"critic\",\"responder\"],"
			+ "\"needs_review\":false,\"refusal\":null,\"sql\":\"" + SQL + "\",\"simulated\":true}";
	// 거절은 오류가 아니라 정상 done(refusal) — SQL 검사기 거절(FMC-F004-AC2)
	private static final String DONE_REFUSAL = "{\"type\":\"done\",\"route\":[\"router\",\"nl2sql_agent\",\"responder\"],"
			+ "\"refusal\":{\"kind\":\"sql_rejected\",\"reason\":\"SELECT 1문장이 아님(DELETE)\"},\"sql\":null,\"simulated\":false}";
	// 되묻기(FMC-F006-AC2): route [router, clarify], 선택지 2개
	private static final String DONE_CLARIFY = "{\"type\":\"done\",\"route\":[\"router\",\"clarify\"],"
			+ "\"clarify\":{\"options\":[\"EQP-03 수집 진단\",\"S6F11 메시지 설명\"]},\"simulated\":false}";

	@Autowired
	JsonMapper jsonMapper;

	@LocalServerPort
	int port;

	private List<ServerSentEvent<String>> postStream(String body, String requestId) {
		return webTestClient.post().uri("/api/chat/stream")
				.header("X-Request-Id", requestId)
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.TEXT_EVENT_STREAM)
				.bodyValue(body)
				.exchange()
				.expectStatus().isOk()
				.expectHeader().contentTypeCompatibleWith(MediaType.TEXT_EVENT_STREAM)
				.returnResult(SSE)
				.getResponseBody()
				.filter(e -> e.data() != null) // keep-alive 주석 제외
				.collectList()
				.block(Duration.ofSeconds(15));
	}

	@Test
	@DisplayName("① 정상: agent·citation·token×3·done 을 같은 순서·내용으로 중계하고 user/assistant 2건 저장")
	void relaysEventsInOrderAndPersistsMessages() {
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("agent", AGENT), frame("citation", CITATION),
				frame("token", TOKEN1), frame("token", TOKEN2), frame("token", TOKEN3), frame("done", DONE)));
		Mockito.when(titleSummarizer.summarize(Mockito.anyString(), Mockito.anyString()))
				.thenReturn("\"EQP-03 수집기 구간 데이터 끊김 원인 진단 요청입니다\"");

		String body = "{\"message\":\"EQP-03 데이터가 안 들어와요. 연락처 010-1234-5678, a.b@example.com\",\"mode\":\"operator\"}";
		List<ServerSentEvent<String>> events = postStream(body, "req-stream-ok");

		// 1) 이벤트 이름 순서
		assertThat(events).extracting(ServerSentEvent::event)
				.containsExactly("agent", "citation", "token", "token", "token", "done");
		// 2) done 이전 이벤트는 data 문자열이 바이트 단위로 같다(내용 변경 없음)
		assertThat(events.subList(0, 5)).extracting(ServerSentEvent::data)
				.containsExactly(AGENT, CITATION, TOKEN1, TOKEN2, TOKEN3);
		// 3) done: 원래 필드는 그대로 + conversation_id·message_id 추가(계약 DoneEvent)
		JsonNode done = jsonMapper.readTree(events.get(5).data());
		JsonNode original = jsonMapper.readTree(DONE);
		original.properties().forEach(e -> assertThat(done.get(e.getKey())).isEqualTo(e.getValue()));
		UUID conversationId = UUID.fromString(done.get("conversation_id").asString());
		UUID messageId = UUID.fromString(done.get("message_id").asString());

		// 4) 오케스트레이터 요청: X-Request-Id 전파, 마스킹된 메시지, 새 대화 ID, 이력 0건
		assertThat(StubOrchestrator.lastRequestId.get()).isEqualTo("req-stream-ok");
		JsonNode agentReq = jsonMapper.readTree(StubOrchestrator.lastBody.get());
		assertThat(agentReq.get("conversation_id").asString()).isEqualTo(conversationId.toString());
		assertThat(agentReq.get("mode").asString()).isEqualTo("operator");
		assertThat(agentReq.get("message").asString()).doesNotContain("010-1234-5678").contains("[PHONE]", "[EMAIL]");
		assertThat(agentReq.get("history")).isEmpty();
		assertThat(agentReq.has("options")).as("리테일 문구 옵션은 보내지 않는다").isFalse();

		// 5) DB: user/assistant 2건, assistant 에 citations·route·ttft·request_id
		List<Map<String, Object>> rows = jdbc.queryForList(
				"SELECT message_id, role, content, citations::text AS citations, array_to_string(route, ',') AS route,"
						+ " needs_review, request_id, ttft_ms, total_ms FROM chat.message"
						+ " WHERE conversation_id = ? ORDER BY created_at",
				conversationId);
		assertThat(rows).hasSize(2);
		Map<String, Object> user = rows.get(0);
		Map<String, Object> assistant = rows.get(1);
		assertThat(user.get("role")).isEqualTo("user");
		assertThat((String) user.get("content")).isEqualTo("EQP-03 데이터가 안 들어와요. 연락처 [PHONE], [EMAIL]");
		assertThat(assistant.get("role")).isEqualTo("assistant");
		assertThat(assistant.get("message_id")).isEqualTo(messageId);
		assertThat(assistant.get("content")).isEqualTo("EQP-03은 수집기 구간에서 14:05부터 끊겼습니다.");
		assertThat(jsonMapper.readTree((String) assistant.get("citations")))
				.isEqualTo(jsonMapper.readTree("[" + CITATION + "]"));
		assertThat(assistant.get("route")).isEqualTo("router,diag_agent,critic,responder");
		assertThat(assistant.get("needs_review")).isEqualTo(false);
		assertThat(assistant.get("request_id")).isEqualTo("req-stream-ok");
		assertThat((Integer) assistant.get("ttft_ms")).isNotNull().isGreaterThanOrEqualTo(0);
		assertThat((Integer) assistant.get("total_ms")).isNotNull()
				.isGreaterThanOrEqualTo((Integer) assistant.get("ttft_ms"));

		// 6) 제목 요약(모킹): 비동기로 저장, 따옴표 제거·20자 자르기
		await().atMost(Duration.ofSeconds(5)).untilAsserted(() -> assertThat(jdbc.queryForObject(
				"SELECT title FROM chat.conversation WHERE conversation_id = ?", String.class, conversationId))
				.isNotNull());
		String title = jdbc.queryForObject("SELECT title FROM chat.conversation WHERE conversation_id = ?",
				String.class, conversationId);
		assertThat(title).doesNotContain("\"");
		assertThat(title.codePointCount(0, title.length())).isLessThanOrEqualTo(20);

		// 7) 메시지 조회 API: 시간순, citations 객체 배열
		webTestClient.get().uri("/api/chat/conversations/{id}/messages", conversationId).exchange()
				.expectStatus().isOk()
				.expectBody()
				.jsonPath("$.length()").isEqualTo(2)
				.jsonPath("$[0].role").isEqualTo("user")
				.jsonPath("$[1].role").isEqualTo("assistant")
				.jsonPath("$[1].citations[0].id").isEqualTo("EQP-03#path")
				.jsonPath("$[1].citations[0].source_type").isEqualTo("path_status")
				.jsonPath("$[1].route[1]").isEqualTo("diag_agent")
				.jsonPath("$[1].sql").doesNotExist()
				.jsonPath("$[1].request_id").isEqualTo("req-stream-ok")
				.jsonPath("$[1].ttft_ms").exists();
	}

	@Test
	@DisplayName("① 이어지는 질문: 기존 대화에 이력(오래된 것부터)을 붙여 보내고, 제목은 다시 요약하지 않는다")
	void sendsHistoryForExistingConversation() {
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("token", TOKEN1), frame("done", DONE)));
		List<ServerSentEvent<String>> first = postStream("{\"message\":\"첫 질문\",\"mode\":\"operator\"}", "req-h1");
		String conversationId = jsonMapper.readTree(first.getLast().data()).get("conversation_id").asString();
		// 첫 답변 뒤 비동기 제목 저장이 끝난 다음 두 번째 질문을 보낸다(경합 방지)
		await().atMost(Duration.ofSeconds(5)).untilAsserted(() -> assertThat(jdbc.queryForObject(
				"SELECT title FROM chat.conversation WHERE conversation_id = ?::uuid", String.class, conversationId))
				.isEqualTo("테스트 제목"));

		postStream("{\"conversation_id\":\"" + conversationId + "\",\"message\":\"두 번째 질문\",\"mode\":\"operator\"}",
				"req-h2");
		JsonNode agentReq = jsonMapper.readTree(StubOrchestrator.lastBody.get());
		JsonNode history = agentReq.get("history");
		assertThat(history).hasSize(2);
		assertThat(history.get(0).get("role").asString()).isEqualTo("user");
		assertThat(history.get(0).get("content").asString()).isEqualTo("첫 질문");
		assertThat(history.get(1).get("role").asString()).isEqualTo("assistant");
		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.message WHERE conversation_id = ?::uuid",
				Integer.class, conversationId)).isEqualTo(4);
		// 제목 요약은 첫 답변 후 한 번만
		await().atMost(Duration.ofSeconds(3)).untilAsserted(() -> Mockito.verify(titleSummarizer, Mockito.times(1))
				.summarize(Mockito.anyString(), Mockito.anyString()));
	}

	@Test
	@DisplayName("② 오케스트레이터 error 이벤트는 그대로 중계하고 종료, 답변은 저장하지 않는다")
	void relaysUpstreamErrorEvent() {
		String upstreamError = "{\"type\":\"error\",\"code\":\"UPSTREAM_ERROR\",\"message\":\"fmc-data 호출 실패\","
				+ "\"request_id\":\"req-up-err\"}";
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("agent", AGENT), frame("error", upstreamError),
				frame("token", TOKEN1))); // error 뒤 이벤트는 중계되지 않아야 한다

		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-up-err");

		assertThat(events).extracting(ServerSentEvent::event).containsExactly("agent", "error");
		assertThat(events.get(1).data()).isEqualTo(upstreamError);
		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.message WHERE role = 'assistant'", Integer.class))
				.isZero();
		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.message WHERE role = 'user'", Integer.class))
				.isEqualTo(1);
	}

	@Test
	@DisplayName("② done 없이 스트림이 끝나면 error(UPSTREAM_ERROR, request_id) 후 종료")
	void streamEndsWithoutDone() {
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("agent", AGENT), frame("token", TOKEN1)));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-cut");

		assertThat(events).extracting(ServerSentEvent::event).containsExactly("agent", "token", "error");
		assertError(events.getLast(), "UPSTREAM_ERROR", "req-cut");
	}

	@Test
	@DisplayName("② 연결이 비정상으로 끊기면 error(UPSTREAM_ERROR)")
	void connectionAbortedMidStream() {
		StubOrchestrator.scenario = Scenario.sse(Flux.concat(Flux.just(frame("agent", AGENT)),
				Mono.error(new IllegalStateException("stub abort"))));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-abort");

		assertThat(events.getLast().event()).isEqualTo("error");
		assertError(events.getLast(), "UPSTREAM_ERROR", "req-abort");
	}

	@Test
	@DisplayName("② 무응답(한도 초과) → error(UPSTREAM_TIMEOUT, request_id) 후 종료")
	void upstreamIdleTimeout() {
		StubOrchestrator.scenario = Scenario.sse(Flux.concat(Flux.just(frame("agent", AGENT)), Flux.never()));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-timeout");

		assertThat(events).extracting(ServerSentEvent::event).containsExactly("agent", "error");
		assertError(events.getLast(), "UPSTREAM_TIMEOUT", "req-timeout");
	}

	@Test
	@DisplayName("② 오케스트레이터 HTTP 503 → error(UPSTREAM_ERROR)")
	void upstreamHttpError() {
		StubOrchestrator.scenario = Scenario.httpError(503);
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-503");

		assertThat(events).hasSize(1);
		assertError(events.getFirst(), "UPSTREAM_ERROR", "req-503");
	}

	@Test
	@DisplayName("② 한 턴 전체 한도 초과(이벤트는 계속 오지만 done 이 없음) → error(UPSTREAM_TIMEOUT)")
	void turnTimeoutWhileUpstreamKeepsTalking() {
		// 0.5초마다 agent 이벤트(무응답 한도 1초 미만) — 한 턴 한도 4초에서 끊겨야 한다
		StubOrchestrator.scenario = Scenario.sse(Flux.interval(Duration.ofMillis(500)).map(i -> frame("agent", AGENT)));
		long started = System.nanoTime();
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-turn");
		long elapsedMs = (System.nanoTime() - started) / 1_000_000;

		assertThat(events.size()).isGreaterThan(3);
		assertError(events.getLast(), "UPSTREAM_TIMEOUT", "req-turn");
		assertThat(events.subList(0, events.size() - 1)).extracting(ServerSentEvent::event).containsOnly("agent");
		assertThat(elapsedMs).isBetween(3_500L, 10_000L);
	}

	@Test
	@DisplayName("FMC done 추가 필드: sql 은 그대로 중계하고 메시지에 저장·조회된다(FMC-F004-AC1)")
	void relaysAndPersistsSql() {
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("agent", AGENT),
				frame("citation", "{\"type\":\"citation\",\"id\":\"query#1\",\"source_type\":\"query\",\"title\":\"SQL 결과 3행\"}"),
				frame("token", "{\"type\":\"token\",\"text\":\"알람은 EQP-03이 가장 많습니다.\"}"), frame("done", DONE_SQL)));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"설비별 알람 개수\",\"mode\":\"operator\"}", "req-sql");

		JsonNode done = jsonMapper.readTree(events.getLast().data());
		assertSameFields(done, DONE_SQL);
		assertThat(done.get("sql").asString()).isEqualTo(SQL);
		assertThat(done.get("simulated").asBoolean()).isTrue();
		String conversationId = done.get("conversation_id").asString();
		assertThat(jdbc.queryForObject("SELECT executed_sql FROM chat.message WHERE message_id = ?::uuid", String.class,
				done.get("message_id").asString())).isEqualTo(SQL);
		webTestClient.get().uri("/api/chat/conversations/{id}/messages", conversationId).exchange()
				.expectStatus().isOk()
				.expectBody()
				.jsonPath("$[1].sql").isEqualTo(SQL)
				.jsonPath("$[1].route[1]").isEqualTo("nl2sql_agent")
				.jsonPath("$[0].sql").doesNotExist();
	}

	@Test
	@DisplayName("FMC done 추가 필드: refusal(거절)은 error 가 아니라 정상 done 으로 중계되고 답변이 저장된다")
	void relaysRefusalAsNormalDone() {
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("agent", AGENT),
				frame("token", "{\"type\":\"token\",\"text\":\"쓰기 SQL 은 실행할 수 없습니다.\"}"), frame("done", DONE_REFUSAL)));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"alert 지워줘\",\"mode\":\"operator\"}", "req-refusal");

		assertThat(events).extracting(ServerSentEvent::event).containsExactly("agent", "token", "done");
		JsonNode done = jsonMapper.readTree(events.getLast().data());
		assertSameFields(done, DONE_REFUSAL);
		assertThat(done.get("refusal").get("kind").asString()).isEqualTo("sql_rejected");
		assertThat(done.get("sql").isNull()).isTrue();
		assertThat(jdbc.queryForObject("SELECT executed_sql FROM chat.message WHERE message_id = ?::uuid", String.class,
				done.get("message_id").asString())).isNull();
	}

	@Test
	@DisplayName("FMC done 추가 필드: clarify.options(2개)·route [router, clarify] 를 그대로 중계한다(FMC-F006-AC2)")
	void relaysClarifyOptions() {
		StubOrchestrator.scenario = Scenario.sse(List.of(
				frame("agent", "{\"type\":\"agent\",\"node\":\"clarify\",\"status\":\"end\"}"), frame("done", DONE_CLARIFY)));
		List<ServerSentEvent<String>> events = postStream("{\"message\":\"이거 왜 이래\",\"mode\":\"operator\"}", "req-clarify");

		JsonNode done = jsonMapper.readTree(events.getLast().data());
		assertSameFields(done, DONE_CLARIFY);
		assertThat(done.get("clarify").get("options")).hasSize(2);
		assertThat(done.get("route").get(1).asString()).isEqualTo("clarify");
		assertThat(done.get("simulated").asBoolean()).isFalse();
		assertThat(jdbc.queryForObject("SELECT array_to_string(route, ',') FROM chat.message WHERE message_id = ?::uuid",
				String.class, done.get("message_id").asString())).isEqualTo("router,clarify");
	}

	@Test
	@DisplayName("mode 가 operator 가 아니면(customer·marketer) 스트림 시작 전 400")
	void retailModesRejected() {
		for (String mode : List.of("customer", "marketer")) {
			webTestClient.post().uri("/api/chat/stream")
					.contentType(MediaType.APPLICATION_JSON)
					.accept(MediaType.TEXT_EVENT_STREAM)
					.bodyValue("{\"message\":\"q\",\"mode\":\"" + mode + "\"}")
					.exchange()
					.expectStatus().isBadRequest()
					.expectBody().jsonPath("$.code").isEqualTo("BAD_REQUEST");
		}
		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.message", Integer.class)).isZero();
	}

	@Test
	@DisplayName("keep-alive: 이벤트 사이가 길면 ': keep-alive' 주석 줄이 원문에 나온다")
	void sendsKeepAliveComments() {
		StubOrchestrator.scenario = Scenario.sse(Flux.concat(Flux.just(frame("agent", AGENT)),
				Flux.just(frame("token", TOKEN1), frame("done", DONE)).delayElements(Duration.ofMillis(700))));

		String raw = HttpClient.create()
				.headers(h -> h.set("Content-Type", "application/json").set("Accept", "text/event-stream")
						.set("X-Request-Id", "req-ka"))
				.post()
				.uri("http://127.0.0.1:" + port + "/api/chat/stream")
				.send(ByteBufFlux.fromString(Mono.just("{\"message\":\"질문\",\"mode\":\"operator\"}"),
						StandardCharsets.UTF_8, io.netty.buffer.ByteBufAllocator.DEFAULT))
				.responseContent().aggregate().asString(StandardCharsets.UTF_8)
				.block(Duration.ofSeconds(15));

		assertThat(raw).contains(": keep-alive\n");
		assertThat(raw).contains("event:agent\ndata:" + AGENT);
		assertThat(raw).contains("event:done");
	}

	@Test
	@DisplayName("클라이언트가 스트림 중간에 끊어도 상류를 done 까지 읽어 assistant 답변을 저장한다(W1-P4-E2E F-5)")
	void clientCancelStillPersistsAnswer() {
		// 첫 token 뒤 0.6초 쉬고(시험 무응답 한도 1초 미만) 나머지 token·done — 클라이언트는 첫 token 을 받자마자 연결을 끊는다
		StubOrchestrator.scenario = Scenario.sse(Flux.concat(
				Flux.just(frame("agent", AGENT), frame("citation", CITATION), frame("token", TOKEN1)),
				Flux.just(frame("token", TOKEN2), frame("token", TOKEN3), frame("done", DONE))
						.delaySubscription(Duration.ofMillis(600))));

		String seen = HttpClient.create()
				.headers(h -> h.set("Content-Type", "application/json").set("Accept", "text/event-stream")
						.set("X-Request-Id", "req-cancel"))
				.post()
				.uri("http://127.0.0.1:" + port + "/api/chat/stream")
				.send(ByteBufFlux.fromString(Mono.just("{\"message\":\"EQP-03 왜 끊겼어?\",\"mode\":\"operator\"}"),
						StandardCharsets.UTF_8, io.netty.buffer.ByteBufAllocator.DEFAULT))
				.responseContent().asString(StandardCharsets.UTF_8)
				.takeUntil(chunk -> chunk.contains("event:token")) // 첫 token 을 받으면 취소 → 연결 끊김
				.reduce("", String::concat)
				.block(Duration.ofSeconds(10));

		assertThat(seen).contains("event:token").doesNotContain("event:done");
		// 끊은 직후에는 아직 답변이 없다(상류가 0.6초 뒤에 done) — 저장이 '끊은 뒤 계속 읽어서' 된 것임을 보인다
		String countSql = "SELECT count(*) FROM chat.message WHERE role = 'assistant' AND request_id = 'req-cancel'";
		assertThat(jdbc.queryForObject(countSql, Integer.class)).isZero();
		await().atMost(Duration.ofSeconds(10)).untilAsserted(
				() -> assertThat(jdbc.queryForObject(countSql, Integer.class)).isEqualTo(1));

		Map<String, Object> assistant = jdbc.queryForMap(
				"SELECT content, citations::text AS citations, array_to_string(route, ',') AS route, conversation_id"
						+ " FROM chat.message WHERE role = 'assistant' AND request_id = 'req-cancel'");
		assertThat(assistant.get("content")).isEqualTo("EQP-03은 수집기 구간에서 14:05부터 끊겼습니다.");
		assertThat(jsonMapper.readTree((String) assistant.get("citations")))
				.isEqualTo(jsonMapper.readTree("[" + CITATION + "]"));
		assertThat(assistant.get("route")).isEqualTo("router,diag_agent,critic,responder");
		// 대화 이력이 완전: user·assistant 2건
		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.message WHERE conversation_id = ?", Integer.class,
				assistant.get("conversation_id"))).isEqualTo(2);
	}

	@Test
	@DisplayName("제목 요약 실패는 스트림에 영향이 없다(예외 삼킴)")
	void titleFailureDoesNotBreakStream() {
		Mockito.when(titleSummarizer.summarize(Mockito.anyString(), Mockito.anyString()))
				.thenThrow(new IllegalStateException("LiteLLM down"));
		StubOrchestrator.scenario = Scenario.sse(List.of(frame("token", TOKEN1), frame("done", DONE)));

		List<ServerSentEvent<String>> events = postStream("{\"message\":\"질문\",\"mode\":\"operator\"}", "req-title");
		assertThat(events).extracting(ServerSentEvent::event).containsExactly("token", "done");
		String conversationId = jsonMapper.readTree(events.getLast().data()).get("conversation_id").asString();
		await().during(Duration.ofMillis(300)).atMost(Duration.ofSeconds(2)).untilAsserted(() -> assertThat(
				jdbc.queryForObject("SELECT title FROM chat.conversation WHERE conversation_id = ?::uuid", String.class,
						conversationId)).isNull());
	}

	@Test
	@DisplayName("요청 검증 실패는 스트림 시작 전 400 {code,message,request_id}")
	void invalidRequestReturns400Json() {
		webTestClient.post().uri("/api/chat/stream")
				.header("X-Request-Id", "req-400")
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.TEXT_EVENT_STREAM)
				.bodyValue("{\"message\":\"\",\"mode\":\"admin\"}")
				.exchange()
				.expectStatus().isBadRequest()
				.expectHeader().contentTypeCompatibleWith(MediaType.APPLICATION_JSON)
				.expectBody()
				.jsonPath("$.code").isEqualTo("BAD_REQUEST")
				.jsonPath("$.message").exists()
				.jsonPath("$.request_id").isEqualTo("req-400");
	}

	@Test
	@DisplayName("없는 conversation_id 는 스트림 시작 전 400")
	void unknownConversationReturns400() {
		webTestClient.post().uri("/api/chat/stream")
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.TEXT_EVENT_STREAM)
				.bodyValue("{\"conversation_id\":\"" + UUID.randomUUID() + "\",\"message\":\"q\",\"mode\":\"operator\"}")
				.exchange()
				.expectStatus().isBadRequest()
				.expectBody()
				.jsonPath("$.code").isEqualTo("CONVERSATION_NOT_FOUND")
				.jsonPath("$.request_id").exists();
	}

	/** 상류 done 의 원래 필드가 모두 그대로 있고, conversation_id·message_id 만 더해졌는지. */
	private void assertSameFields(JsonNode relayed, String upstreamDone) {
		JsonNode original = jsonMapper.readTree(upstreamDone);
		original.properties().forEach(e -> assertThat(relayed.get(e.getKey())).as(e.getKey()).isEqualTo(e.getValue()));
		assertThat(relayed.propertyNames()).containsExactlyInAnyOrderElementsOf(
				java.util.stream.Stream.concat(original.propertyNames().stream(), java.util.stream.Stream.of("conversation_id", "message_id"))
						.toList());
		UUID.fromString(relayed.get("conversation_id").asString());
		UUID.fromString(relayed.get("message_id").asString());
	}

	private void assertError(ServerSentEvent<String> event, String code, String requestId) {
		assertThat(event.event()).isEqualTo("error");
		JsonNode data = jsonMapper.readTree(event.data());
		assertThat(data.get("type").asString()).isEqualTo("error");
		assertThat(data.get("code").asString()).isEqualTo(code);
		assertThat(data.get("message").asString()).isNotBlank();
		assertThat(data.get("request_id").asString()).isEqualTo(requestId);
	}
}
