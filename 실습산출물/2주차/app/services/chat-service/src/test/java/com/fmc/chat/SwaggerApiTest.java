package com.fmc.chat;

import static com.fmc.chat.support.StubOrchestrator.frame;
import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.StringJoiner;
import java.util.UUID;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.EntityExchangeResult;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.fmc.chat.support.OpenApiSchemaValidator;
import com.fmc.chat.support.StubOrchestrator;
import com.fmc.chat.support.StubOrchestrator.Scenario;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Swagger(OpenAPI) 기반 API 테스트 — W1-P4-02 보완(강사 추가 요구: "단위 테스트 시 Swagger 를 통한 API 테스트도 수행").
 *
 * <p>출처(J-6): 리테일 SwaggerApiTest 복사 후 FMC 이벤트·mode=operator 로 수정.
 *
 * <p>사람이 Swagger UI 에서 operation 을 하나씩 펼쳐 Try it out 하는 일을 코드로 반복한다.
 * 호출 대상·요청 모양·기대 응답을 모두 <b>실행 중인 앱의 {@code /v3/api-docs}</b>에서 읽으므로, 명세와 구현이 어긋나면 실패한다.
 *
 * <ol>
 *   <li><b>명세 읽기</b>: {@code /v3/api-docs}를 받아 paths × 메서드 = operation 목록을 만든다. {@code servers[0].url == "/"}.</li>
 *   <li><b>순회 호출(정상)</b>: 경로 파라미터를 채울 수 있는 operation 부터 POST → PUT → GET 순으로 하나씩 부른다.
 *       <ul>
 *         <li>요청 본문 = 명세 requestBody 스키마의 required 속성(example·enum 첫 값)으로 만든 JSON.</li>
 *         <li>쿼리 = 명세의 default 값. 경로 파라미터 = 앞선 응답에서 얻은 ID
 *             ({@code conversationId} ← {@code conversation_id}, {@code messageId} ← {@code message_id}).</li>
 *         <li>{@code POST /api/chat/stream}은 스텁 오케스트레이터로 정상 SSE 를 받고, done 의 conversation_id·message_id 를
 *             이후 메시지 조회·피드백 PUT 에 쓴다(대화 생성 → 스트림 → 메시지 조회 → 피드백 → 목록).</li>
 *       </ul>
 *   </li>
 *   <li><b>응답 검증</b>: ① 상태 코드가 그 operation 의 {@code responses}에 정의돼 있다 ② Content-Type 이 그 응답의 content 키와
 *       맞는다 ③ JSON 은 명세 스키마(required·기본 타입·enum·uuid/date-time)를 만족한다 ④ SSE 는 이벤트마다 data.type == 이벤트 이름,
 *       done 이 오고 conversation_id·message_id 가 UUID 다.</li>
 *   <li><b>잘못된 입력</b>: size=51·page=-1·mode 허용값 아님·message 누락 → 400, 없는 ID → 404 가 명세의 Error 스키마
 *       ({@code code·message·request_id})로 오고 request_id 가 보낸 X-Request-Id 와 같은지.</li>
 *   <li><b>커버리지</b>: 명세 operation 수 = 정상 호출에 성공한 operation 수(100%). 결과 표를 콘솔과
 *       {@code build/swagger/swagger-api-test.md}에 남긴다.</li>
 * </ol>
 */
class SwaggerApiTest extends IntegrationTestBase {

	private static final List<String> METHODS = List.of("get", "post", "put", "patch", "delete");

	// 스텁 오케스트레이터 정상 시나리오(agent → citation → token → done)
	private static final List<String> NORMAL_STREAM = List.of(
			frame("agent", "{\"type\":\"agent\",\"node\":\"router\",\"status\":\"start\"}"),
			frame("citation", "{\"type\":\"citation\",\"id\":\"E5-S6F11#c2\",\"source_type\":\"protocol\","
					+ "\"title\":\"SEMI E5 S6F11\",\"snippet\":\"Event Report Send\",\"score\":0.71,\"url\":\"https://example.org/e5\"}"),
			frame("token", "{\"type\":\"token\",\"text\":\"S6F11은 장비가 이벤트 보고를 보내는 메시지입니다.\"}"),
			frame("done", "{\"type\":\"done\",\"route\":[\"router\",\"faq_agent\",\"critic\",\"responder\"],\"needs_review\":false,"
					+ "\"refusal\":null,\"sql\":null,\"simulated\":false,"
					+ "\"latency_ms\":{\"ttft\":100,\"total\":300}}"));

	@Autowired
	JsonMapper jsonMapper;

	/** 명세의 operation 하나. */
	record Op(String id, String method, String path, JsonNode node) {

		String label() {
			return method.toUpperCase() + " " + path;
		}
	}

	/** 호출 1건의 입력 변형(잘못된 입력 시험용). null 이면 명세에서 만든 기본값을 쓴다. */
	record Variant(String name, Map<String, String> query, Map<String, String> pathParams, String body) {

		static Variant normal() {
			return new Variant("정상", Map.of(), Map.of(), null);
		}
	}

	/** 호출 1건의 결과(표 한 줄). */
	record Call(Op op, Variant variant, String uri, int expected, int actual, Set<String> definedCodes,
			List<String> problems) {

		boolean passed() {
			return problems.isEmpty();
		}
	}

	@Test
	@DisplayName("Swagger 명세(/v3/api-docs)의 모든 operation 을 순회 호출하고 응답을 명세로 검증한다(커버리지 100%)")
	void callsEveryOperationDefinedInSwagger() throws IOException {
		// 1) 명세 읽기
		JsonNode spec = jsonMapper.readTree(webTestClient.get().uri("/v3/api-docs").exchange()
				.expectStatus().isOk()
				.expectBody(byte[].class).returnResult().getResponseBody());
		assertThat(spec.path("servers").get(0).path("url").asString())
				.as("servers[0].url 은 상대 경로 '/' (게이트웨이 통합 UI 의 Try it out 이 같은 출처로 호출)")
				.isEqualTo("/");
		assertThat(spec.path("servers")).hasSize(1);
		OpenApiSchemaValidator validator = new OpenApiSchemaValidator(spec, jsonMapper);

		List<Op> ops = new ArrayList<>();
		spec.path("paths").properties().forEach(p -> p.getValue().properties().forEach(m -> {
			if (METHODS.contains(m.getKey())) {
				ops.add(new Op(m.getValue().path("operationId").asString(), m.getKey(), p.getKey(), m.getValue()));
			}
		}));
		assertThat(ops).as("명세에 operation 이 있어야 한다").isNotEmpty();

		// 2) 정상 순회: 경로 파라미터를 채울 수 있는 것 중 POST → PUT → GET 순
		StubOrchestrator.scenario = Scenario.sse(NORMAL_STREAM);
		Map<String, String> ids = new HashMap<>();
		List<Call> calls = new ArrayList<>();
		List<Op> pending = new ArrayList<>(ops);
		while (!pending.isEmpty()) {
			Op next = pending.stream()
					.filter(op -> pathParamNames(op, validator).stream().allMatch(n -> ids.containsKey(snake(n))))
					.min(Comparator.comparingInt(op -> List.of("post", "put", "patch", "get", "delete").indexOf(op.method())))
					.orElseThrow(() -> new AssertionError("경로 파라미터를 채울 수 없는 operation: " + pending));
			pending.remove(next);
			calls.add(call(next, Variant.normal(), successCode(next), ids, validator));
		}

		// 3) 잘못된 입력 → 명세에 정의된 400/404 + Error 스키마
		Map<String, Op> byId = new LinkedHashMap<>();
		ops.forEach(op -> byId.put(op.id(), op));
		String unknown = UUID.randomUUID().toString();
		calls.add(call(byId.get("listConversations"), new Variant("size=51", Map.of("size", "51"), Map.of(), null), 400, ids, validator));
		calls.add(call(byId.get("listFeedback"), new Variant("page=-1", Map.of("page", "-1"), Map.of(), null), 400, ids, validator));
		calls.add(call(byId.get("createConversation"), new Variant("mode=admin", Map.of(), Map.of(), "{\"mode\":\"admin\"}"), 400, ids, validator));
		calls.add(call(byId.get("streamChat"), new Variant("message 누락", Map.of(), Map.of(), "{\"mode\":\"operator\"}"), 400, ids, validator));
		calls.add(call(byId.get("listMessages"), new Variant("없는 대화", Map.of(), Map.of("conversationId", unknown), null), 404, ids, validator));
		calls.add(call(byId.get("putFeedback"), new Variant("없는 메시지", Map.of(), Map.of("messageId", unknown), null), 404, ids, validator));

		// 4) 결과 표(콘솔 + build/swagger/swagger-api-test.md)
		String table = report(ops, calls);
		System.out.println(table);
		Path out = Path.of("build", "swagger");
		Files.createDirectories(out);
		Files.writeString(out.resolve("swagger-api-test.md"), table);

		// 5) 단언: 모든 호출 통과 + 커버리지 100%
		assertThat(calls).filteredOn(c -> !c.passed())
				.as("실패한 호출(문제 목록)").extracting(c -> c.op().id() + "/" + c.variant().name() + " " + c.problems())
				.isEmpty();
		Set<String> specIds = new LinkedHashSet<>(ops.stream().map(Op::id).toList());
		Set<String> covered = new LinkedHashSet<>(calls.stream()
				.filter(c -> c.variant().name().equals("정상") && c.passed() && c.actual() / 100 == 2)
				.map(c -> c.op().id()).toList());
		assertThat(covered).as("정상 호출에 성공한 operation = 명세의 모든 operation").isEqualTo(specIds);
		assertThat(covered.size()).as("커버리지 %d/%d", covered.size(), ops.size()).isEqualTo(ops.size());
		assertThat(calls).filteredOn(c -> c.actual() == 400).as("잘못된 입력 400 사례").isNotEmpty();
	}

	// ---------------------------------------------------------------- 호출·검증

	private Call call(Op op, Variant variant, int expected, Map<String, String> ids, OpenApiSchemaValidator validator) {
		List<String> problems = new ArrayList<>();
		String requestId = "swagger-" + op.id() + "-" + (variant.name().equals("정상") ? "ok" : "bad");

		// 경로·쿼리: 명세의 parameters 로 만든다
		String path = op.path();
		StringJoiner query = new StringJoiner("&");
		Set<String> usedQuery = new LinkedHashSet<>();
		for (JsonNode raw : op.node().path("parameters")) {
			JsonNode param = validator.resolve(raw);
			String name = param.path("name").asString();
			switch (param.path("in").asString()) {
				case "path" -> path = path.replace("{" + name + "}",
						variant.pathParams().getOrDefault(name, ids.getOrDefault(snake(name), "missing")));
				case "query" -> {
					String value = variant.query().get(name);
					JsonNode schema = validator.resolve(param.path("schema"));
					if (value == null && schema.has("default")) {
						value = schema.get("default").asString();
					}
					if (value != null) {
						query.add(name + "=" + value);
						usedQuery.add(name);
					}
				}
				default -> {
					// header(X-Request-Id)는 아래에서 항상 보낸다
				}
			}
		}
		variant.query().forEach((k, v) -> {
			if (!usedQuery.contains(k)) {
				query.add(k + "=" + v);
			}
		});
		String uri = query.length() == 0 ? path : path + "?" + query;

		// 기대 Content-Type: 성공 응답 content 키(SSE 면 text/event-stream)
		JsonNode successContent = validator.resolve(op.node().path("responses").path(String.valueOf(successCode(op)))).path("content");
		boolean sse = successContent.has(MediaType.TEXT_EVENT_STREAM_VALUE);

		WebTestClient.RequestBodySpec request = webTestClient.method(HttpMethod.valueOf(op.method().toUpperCase()))
				.uri(uri)
				.header("X-Request-Id", requestId)
				.accept(sse ? MediaType.TEXT_EVENT_STREAM : MediaType.APPLICATION_JSON, MediaType.APPLICATION_JSON);
		JsonNode requestBody = op.node().path("requestBody").path("content").path(MediaType.APPLICATION_JSON_VALUE).path("schema");
		EntityExchangeResult<byte[]> result;
		if (!requestBody.isMissingNode()) {
			String body = variant.body() != null ? variant.body() : jsonMapper.writeValueAsString(validator.sample(requestBody));
			result = request.contentType(MediaType.APPLICATION_JSON).bodyValue(body).exchange()
					.expectBody(byte[].class).returnResult();
		}
		else {
			result = request.exchange().expectBody(byte[].class).returnResult();
		}

		int status = result.getStatus().value();
		JsonNode responses = op.node().path("responses");
		Set<String> defined = new LinkedHashSet<>(responses.propertyNames());
		if (status != expected) {
			problems.add("상태 " + status + " ≠ 기대 " + expected);
		}
		JsonNode responseSpec = validator.resolve(responses.get(String.valueOf(status)));
		if (responseSpec == null) {
			problems.add("상태 " + status + " 가 명세 responses " + defined + " 에 없음");
			return new Call(op, variant, uri, expected, status, defined, problems);
		}

		// Content-Type 이 명세 content 키 중 하나와 맞는지
		MediaType actualType = result.getResponseHeaders().getContentType();
		String matchedKey = null;
		for (String key : responseSpec.path("content").propertyNames()) {
			if (actualType != null && MediaType.parseMediaType(key).isCompatibleWith(actualType)) {
				matchedKey = key;
			}
		}
		if (matchedKey == null) {
			problems.add("Content-Type " + actualType + " 이 명세 " + responseSpec.path("content").propertyNames() + " 와 다름");
			return new Call(op, variant, uri, expected, status, defined, problems);
		}
		JsonNode schema = responseSpec.path("content").path(matchedKey).path("schema");
		String body = result.getResponseBody() == null ? "" : new String(result.getResponseBody(), StandardCharsets.UTF_8);

		if (MediaType.TEXT_EVENT_STREAM.isCompatibleWith(actualType)) {
			checkSse(body, schema, ids, validator, problems);
		}
		else {
			JsonNode json = jsonMapper.readTree(body);
			validator.validate(json, schema).forEach(e -> problems.add("스키마: " + e));
			if (status >= 400 && !requestId.equals(json.path("request_id").asString())) {
				problems.add("request_id " + json.path("request_id") + " ≠ 보낸 X-Request-Id " + requestId);
			}
			// 이후 operation 의 경로 파라미터로 쓸 ID (먼저 얻은 값 유지)
			if (status / 100 == 2 && json.isObject()) {
				for (String key : List.of("conversation_id", "message_id")) {
					if (json.hasNonNull(key)) {
						ids.putIfAbsent(key, json.get(key).asString());
					}
				}
			}
		}
		return new Call(op, variant, uri, expected, status, defined, problems);
	}

	/** SSE 원문 검증: 이벤트마다 data.type == 이벤트 이름, done 수신·ID 형식. done 의 ID 는 이후 호출에 쓴다(우선). */
	private void checkSse(String body, JsonNode schema, Map<String, String> ids, OpenApiSchemaValidator validator,
			List<String> problems) {
		validator.validate(jsonMapper.getNodeFactory().stringNode(body), schema).forEach(e -> problems.add("스키마: " + e));
		List<String> events = new ArrayList<>();
		JsonNode done = null;
		for (String block : body.split("\\r?\\n\\r?\\n")) {
			String event = null;
			StringBuilder data = new StringBuilder();
			for (String line : block.split("\\r?\\n")) {
				if (line.startsWith("event:")) {
					event = line.substring(6).trim();
				}
				else if (line.startsWith("data:")) {
					data.append(line.substring(5).trim());
				}
			}
			if (event == null || data.isEmpty()) {
				continue; // keep-alive 주석 등
			}
			events.add(event);
			JsonNode json = jsonMapper.readTree(data.toString());
			if (!event.equals(json.path("type").asString())) {
				problems.add("SSE " + event + " 의 data.type=" + json.path("type"));
			}
			if ("done".equals(event)) {
				done = json;
			}
		}
		if (done == null) {
			problems.add("SSE done 이벤트 없음: " + events);
			return;
		}
		for (String key : List.of("conversation_id", "message_id")) {
			try {
				ids.put(key, UUID.fromString(done.path(key).asString()).toString());
			}
			catch (IllegalArgumentException e) {
				problems.add("done." + key + " 가 UUID 아님: " + done.path(key));
			}
		}
	}

	// ---------------------------------------------------------------- 보조

	private static int successCode(Op op) {
		return op.node().path("responses").propertyNames().stream()
				.filter(c -> c.startsWith("2")).mapToInt(Integer::parseInt).min()
				.orElseThrow(() -> new AssertionError(op.label() + " 에 2xx 응답 정의 없음"));
	}

	private static List<String> pathParamNames(Op op, OpenApiSchemaValidator validator) {
		List<String> names = new ArrayList<>();
		for (JsonNode raw : op.node().path("parameters")) {
			JsonNode p = validator.resolve(raw);
			if ("path".equals(p.path("in").asString())) {
				names.add(p.path("name").asString());
			}
		}
		return names;
	}

	/** 경로 변수 camelCase → 응답 필드 snake_case (conversationId → conversation_id). */
	private static String snake(String camel) {
		return camel.replaceAll("([a-z0-9])([A-Z])", "$1_$2").toLowerCase();
	}

	private static String report(List<Op> ops, List<Call> calls) {
		StringBuilder sb = new StringBuilder();
		long covered = calls.stream().filter(c -> c.variant().name().equals("정상") && c.passed()).count();
		sb.append("## SwaggerApiTest — /v3/api-docs 기반 호출 결과\n\n");
		sb.append("명세 operation ").append(ops.size()).append("개, 정상 호출 성공 ").append(covered)
				.append("개 → 커버리지 ").append(ops.isEmpty() ? 0 : covered * 100 / ops.size()).append("%. 전체 호출 ")
				.append(calls.size()).append("건, 통과 ").append(calls.stream().filter(Call::passed).count()).append("건.\n\n");
		sb.append("| # | operationId | 요청 | 입력 | 기대 | 실제 | 명세 responses | 검증 |\n|---|---|---|---|---|---|---|---|\n");
		int i = 1;
		for (Call c : calls) {
			sb.append("| ").append(i++).append(" | ").append(c.op().id()).append(" | `").append(c.op().method().toUpperCase())
					.append(' ').append(c.uri()).append("` | ").append(c.variant().name()).append(" | ").append(c.expected())
					.append(" | ").append(c.actual()).append(" | ").append(String.join("·", c.definedCodes())).append(" | ")
					.append(c.passed() ? "통과" : "실패: " + String.join("; ", c.problems())).append(" |\n");
		}
		return sb.toString();
	}
}
