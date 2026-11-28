// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/OpenApiContractRoutingTests.java 복사 → FMC로 고침 (W1-P4-02)
// 바뀐 점: 계약 catalog.yaml → fmc-data.yaml, 게이트웨이 밖 경로(/healthz 등 /api 아래가 아닌 것)는 "노출 안 함(404)"으로 따로 대조,
//          대조 결과를 build/contract-table.md 로 남겨 검증 문서의 계약 대조표 증적으로 쓴다.
package com.fmc.gateway;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentSkipListMap;
import java.util.stream.Stream;

import com.github.tomakehurst.wiremock.WireMockServer;
import com.github.tomakehurst.wiremock.stubbing.ServeEvent;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.MethodSource;
import org.yaml.snakeyaml.Yaml;

import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;

import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
import static com.github.tomakehurst.wiremock.client.WireMock.any;
import static com.github.tomakehurst.wiremock.client.WireMock.anyUrl;
import static org.assertj.core.api.Assertions.assertThat;

/**
 * OpenAPI 계약 기반 라우팅 대조 (W1-P4-02 [요청] 5 "계약(OpenAPI)과 실제 엔드포인트 대조").
 *
 * <p>계약 {@code P3_설계/api/chat.yaml}·{@code fmc-data.yaml}의 복사본({@code src/test/resources/contracts/})에서
 * 경로·메서드 목록을 읽는다.
 * <ul>
 *   <li>{@code /api/} 아래 operation → 게이트웨이를 거쳐 담당 스텁만 받음, 메서드·경로 무변환, X-Request-Id 전달</li>
 *   <li>{@code /api/} 밖 operation(fmc-data {@code /healthz}) → 브라우저용이 아니므로 게이트웨이에서 404, 하위로 안 감</li>
 * </ul>
 * 복사본이 원본과 다르면 {@link #contractCopiesMatchRepositoryOriginals()}가 실패한다(계약이 바뀌면 복사본 갱신).
 */
class OpenApiContractRoutingTests extends GatewayTestBase {

	/** 테스트 리소스의 계약 복사본 → 담당 하위 서비스 이름(순서 고정). */
	static final Map<String, String> CONTRACTS = new LinkedHashMap<>(
			Map.of("contracts/chat.yaml", "chat", "contracts/fmc-data.yaml", "fmc"));

	/** 원본 계약 위치(Gradle 테스트 작업 디렉터리 = api-gateway 프로젝트 폴더 기준). */
	static final Path ORIGINAL_DIR = Path.of("../../../P3_설계/api");

	private static final Set<String> HTTP_METHODS = Set.of("get", "post", "put", "delete", "patch", "head", "options");

	/** 실행 결과 표(정렬 키 → 행). 마지막에 build/contract-table.md 로 쓴다. */
	private static final Map<String, String> TABLE = new ConcurrentSkipListMap<>();

	record Operation(String service, String method, String specPath, String requestPath, String operationId) {
		boolean viaGateway() {
			return specPath.startsWith("/api/");
		}

		@Override
		public String toString() {
			return service + " " + method.toUpperCase(Locale.ROOT) + " " + specPath + " (" + operationId + ")";
		}
	}

	static Stream<Operation> operations() {
		List<Operation> ops = new ArrayList<>();
		CONTRACTS.forEach((resource, service) -> {
			Map<String, Object> spec = loadYaml(resource);
			@SuppressWarnings("unchecked")
			Map<String, Map<String, Object>> paths = (Map<String, Map<String, Object>>) spec.get("paths");
			paths.forEach((path, item) -> item.forEach((key, value) -> {
				if (HTTP_METHODS.contains(key)) {
					@SuppressWarnings("unchecked")
					Object opId = ((Map<String, Object>) value).get("operationId");
					String requestPath = path.replaceAll("\\{([^}]+)}", "sample-$1");
					ops.add(new Operation(service, key, path, requestPath, String.valueOf(opId)));
				}
			}));
		});
		return ops.stream();
	}

	@SuppressWarnings("unchecked")
	static Map<String, Object> loadYaml(String resource) {
		try (InputStream in = OpenApiContractRoutingTests.class.getClassLoader().getResourceAsStream(resource)) {
			assertThat(in).as("테스트 리소스 " + resource).isNotNull();
			return new Yaml().load(in);
		}
		catch (IOException ex) {
			throw new UncheckedIOException(ex);
		}
	}

	@Test
	@DisplayName("계약 복사본(src/test/resources/contracts)이 원본 P3_설계/api/*.yaml과 바이트 단위로 같음")
	void contractCopiesMatchRepositoryOriginals() throws IOException {
		for (String resource : CONTRACTS.keySet()) {
			Path original = ORIGINAL_DIR.resolve(Path.of(resource).getFileName());
			assertThat(original).as("원본 계약 " + original.toAbsolutePath().normalize()).exists();
			byte[] copy;
			try (InputStream in = getClass().getClassLoader().getResourceAsStream(resource)) {
				copy = in.readAllBytes();
			}
			assertThat(copy).as(resource + " 가 원본과 다름 → 원본을 복사해 갱신하세요").isEqualTo(Files.readAllBytes(original));
		}
	}

	@Test
	@DisplayName("명세 operation 목록: chat은 모두 /api/chat/ 아래, fmc-data의 /api 경로는 /api/fmc/ 아래 GET + 쓰기 2개(W1-P3-06)")
	void operationListIsLoaded() {
		List<Operation> ops = operations().toList();
		assertThat(ops.stream().filter(o -> o.service().equals("chat"))).isNotEmpty()
				.allMatch(o -> o.specPath().startsWith("/api/chat/"));
		assertThat(ops.stream().filter(o -> o.service().equals("fmc") && o.viaGateway())).isNotEmpty()
				.allMatch(o -> o.specPath().startsWith("/api/fmc/") && (o.method().equals("get") || FMC_WRITES.contains(
						o.method().toUpperCase(Locale.ROOT) + " " + o.specPath())));
		assertThat(ops.stream().filter(o -> o.service().equals("fmc") && !o.method().equals("get"))
				.map(o -> o.method().toUpperCase(Locale.ROOT) + " " + o.specPath()))
				.containsExactlyInAnyOrderElementsOf(FMC_WRITES);
	}

	/** fmc-data 계약에서 GET이 아닌 operation(게이트웨이가 이것만 연다) → 라우트 ID. */
	static final Map<String, String> FMC_WRITE_ROUTES = Map.of(
			"POST /api/fmc/sql", "fmc-sql", "PUT /api/fmc/preprocess/config", "fmc-preprocess");

	static final Set<String> FMC_WRITES = FMC_WRITE_ROUTES.keySet();

	@ParameterizedTest(name = "[{index}] {0}")
	@MethodSource("operations")
	@DisplayName("명세의 각 operation: /api 경로는 담당 서비스에 무변환 도달, 그 밖은 게이트웨이 404")
	void everySpecOperationMatchesGateway(Operation op) {
		boolean isChat = op.service().equals("chat");
		WireMockServer target = isChat ? CHAT : FMC;
		WireMockServer other = isChat ? FMC : CHAT;
		boolean stream = op.specPath().equals("/api/chat/stream");

		CHAT.stubFor(any(anyUrl()).willReturn(stream
				? aResponse().withHeader("Content-Type", "text/event-stream").withBody("event: done\ndata: {\"from\":\"chat\"}\n\n")
				: aResponse().withHeader("Content-Type", "application/json").withBody("{\"from\":\"chat\"}")));
		FMC.stubFor(any(anyUrl())
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"from\":\"fmc\"}")));

		String requestId = "rid-contract-" + op.operationId();
		var spec = client.method(HttpMethod.valueOf(op.method().toUpperCase(Locale.ROOT)))
				.uri(op.requestPath())
				.header(RequestIdWebFilter.HEADER, requestId);
		var response = (op.method().equals("post") || op.method().equals("put") || op.method().equals("patch"))
				? spec.contentType(MediaType.APPLICATION_JSON).bodyValue("{}").exchange()
				: spec.exchange();

		String yaml = isChat ? "chat.yaml" : "fmc-data.yaml";
		String endpoint = op.method().toUpperCase(Locale.ROOT) + " `" + op.specPath() + "`";
		String sortKey = yaml + " " + op.specPath() + " " + op.method();

		if (!op.viaGateway()) {
			// 게이트웨이 밖 경로(클러스터 안 프로브용) — 브라우저가 게이트웨이로 부르면 404, 하위로 새지 않음
			response.expectStatus().isNotFound()
					.expectBody().jsonPath("$.code").isEqualTo("NOT_FOUND");
			assertThat(target.getAllServeEvents()).isEmpty();
			assertThat(other.getAllServeEvents()).isEmpty();
			TABLE.put(sortKey, "| " + endpoint + " | " + yaml + " (" + op.operationId() + ", 클러스터 안 프로브) | 게이트웨이 라우트 없음 → 404 `NOT_FOUND` | 일치(게이트웨이 비노출) |");
			return;
		}

		response.expectStatus().isOk()
				.expectHeader().valueEquals(RequestIdWebFilter.HEADER, requestId)
				.expectBody(String.class)
				.value(body -> assertThat(body).contains("\"from\":\"" + op.service() + "\""));

		List<ServeEvent> received = target.getAllServeEvents();
		assertThat(received).as(op + " 를 담당 서비스가 1번 받음").hasSize(1);
		var req = received.get(0).getRequest();
		assertThat(req.getMethod().getName()).isEqualToIgnoringCase(op.method());
		assertThat(req.getUrl()).as("경로 무변환").isEqualTo(op.requestPath());
		assertThat(req.getHeader(RequestIdWebFilter.HEADER)).isEqualTo(requestId);
		assertThat(other.getAllServeEvents()).as(op + " 가 다른 서비스로 새지 않음").isEmpty();

		String route = stream ? "chat-stream" : (isChat ? "chat"
				: FMC_WRITE_ROUTES.getOrDefault(op.method().toUpperCase(Locale.ROOT) + " " + op.specPath(), "fmc"));
		String upstream = isChat ? "chat-service" : "fmc-data";
		TABLE.put(sortKey, "| " + endpoint + " | " + yaml + " (" + op.operationId() + ") | 라우트 `" + route + "` → "
				+ upstream + " 같은 메서드·경로, X-Request-Id 전달, 200 중계 | 일치 |");
	}

	@AfterAll
	static void writeTable() throws IOException {
		if (TABLE.isEmpty()) {
			return;
		}
		StringBuilder sb = new StringBuilder("| 엔드포인트 | 계약 | 구현(게이트웨이 실측) | 일치 |\n|---|---|---|---|\n");
		TABLE.values().forEach(row -> sb.append(row).append('\n'));
		Path out = Path.of("build/contract-table.md");
		Files.createDirectories(out.getParent());
		Files.writeString(out, sb.toString(), StandardCharsets.UTF_8);
	}

}
