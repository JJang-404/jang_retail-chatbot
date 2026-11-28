package com.fmc.chat;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.yaml.snakeyaml.Yaml;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 계약 대조: 실행 중인 앱의 {@code /v3/api-docs}(springdoc) ↔ 설계 정본 {@code P3_설계/api/chat.yaml}.
 *
 * <p>출처(J-6): 리테일 ApiContractTest 복사 후 FMC 스키마 필드 대조(schemaFieldsMatchContract)를 추가.
 *
 * <p>비교 대상: 경로 + HTTP 메서드 집합, 응답 코드, 주요 스키마의 필드·required.
 * 산출물: {@code build/contract/api-docs.json}, {@code build/contract/contract-diff.md}(보고용 표).
 * chat.yaml 은 서비스 폴더 밖(1주차/P3_설계)에 있으므로 찾지 못하면 건너뛴다.
 */
class ApiContractTest extends IntegrationTestBase {

	private static final Set<String> METHODS = Set.of("get", "post", "put", "patch", "delete");

	@Autowired
	JsonMapper jsonMapper;

	@Test
	@DisplayName("/v3/api-docs 의 경로·메서드가 chat.yaml 과 같다")
	void apiDocsMatchContract() throws IOException {
		byte[] body = webTestClient.get().uri("/v3/api-docs").exchange()
				.expectStatus().isOk()
				.expectBody().returnResult().getResponseBody();
		assertThat(body).isNotNull();
		Path out = Path.of("build", "contract");
		Files.createDirectories(out);
		JsonNode docs = jsonMapper.readTree(body);
		Files.writeString(out.resolve("api-docs.json"), jsonMapper.writerWithDefaultPrettyPrinter().writeValueAsString(docs));

		Set<String> implemented = new TreeSet<>();
		docs.get("paths").properties().forEach(p -> p.getValue().propertyNames().forEach(m -> {
			if (METHODS.contains(m)) {
				implemented.add(m.toUpperCase() + " " + p.getKey());
			}
		}));

		// snake_case 필드명이 문서에도 나오는지(대표 스키마)
		String docsText = new String(body);
		assertThat(docsText).contains("\"conversation_id\"", "\"message_id\"", "\"created_at\"", "\"request_id\"",
				"\"updated_at\"", "\"ttft_ms\"");
		// 경로 변수 이름 conversationId·messageId 는 계약에서도 camelCase 이므로 본문 필드만 본다
		assertThat(docsText).doesNotContain("\"createdAt\"", "\"updatedAt\"", "\"requestId\"", "\"ttftMs\"");

		Path contractPath = Path.of("..", "..", "..", "P3_설계", "api", "chat.yaml");
		assumeTrue(Files.exists(contractPath), "chat.yaml 을 찾을 수 없어 건너뜀: " + contractPath.toAbsolutePath());
		Map<String, Object> contract = new Yaml().load(Files.readString(contractPath));
		@SuppressWarnings("unchecked")
		Map<String, Map<String, Object>> paths = (Map<String, Map<String, Object>>) contract.get("paths");
		Set<String> expected = new TreeSet<>();
		paths.forEach((path, ops) -> ops.keySet().forEach(m -> {
			if (METHODS.contains(m)) {
				expected.add(m.toUpperCase() + " " + path);
			}
		}));

		// 보고용 대조표
		Set<String> all = new TreeSet<>(expected);
		all.addAll(implemented);
		StringBuilder table = new StringBuilder("| 엔드포인트 | 계약(chat.yaml) | 구현(/v3/api-docs) | 일치 |\n|---|---|---|---|\n");
		for (String op : all) {
			boolean inContract = expected.contains(op);
			boolean inImpl = implemented.contains(op);
			table.append("| `").append(op).append("` | ").append(inContract ? "있음" : "없음").append(" | ")
					.append(inImpl ? "있음" : "없음").append(" | ").append(inContract == inImpl ? "O" : "X").append(" |\n");
		}
		Files.writeString(out.resolve("contract-diff.md"), table.toString());

		assertThat(implemented).isEqualTo(expected);
	}

	@Test
	@DisplayName("/v3/api-docs 의 operation 별 응답 코드가 chat.yaml 과 같다(Swagger UI 에 200/201/400/404/504 표시)")
	@SuppressWarnings("unchecked")
	void responseCodesMatchContract() throws IOException {
		JsonNode docs = jsonMapper.readTree(webTestClient.get().uri("/v3/api-docs").exchange()
				.expectStatus().isOk()
				.expectBody(byte[].class).returnResult().getResponseBody());
		Path contractPath = Path.of("..", "..", "..", "P3_설계", "api", "chat.yaml");
		assumeTrue(Files.exists(contractPath), "chat.yaml 을 찾을 수 없어 건너뜀: " + contractPath.toAbsolutePath());
		Map<String, Object> contract = new Yaml().load(Files.readString(contractPath));
		Map<String, Map<String, Object>> paths = (Map<String, Map<String, Object>>) contract.get("paths");

		StringBuilder table = new StringBuilder("| 엔드포인트 | 계약 응답 코드 | 구현 응답 코드 | 일치 |\n|---|---|---|---|\n");
		Map<String, Set<String>> expected = new java.util.TreeMap<>();
		Map<String, Set<String>> actual = new java.util.TreeMap<>();
		paths.forEach((path, ops) -> ops.forEach((m, op) -> {
			if (!METHODS.contains(m)) {
				return;
			}
			String key = m.toUpperCase() + " " + path;
			Set<String> codes = new TreeSet<>();
			((Map<Object, Object>) ((Map<String, Object>) op).get("responses")).keySet().forEach(c -> codes.add(String.valueOf(c)));
			expected.put(key, codes);
			actual.put(key, new TreeSet<>(docs.path("paths").path(path).path(m).path("responses").propertyNames()));
		}));
		expected.forEach((k, codes) -> table.append("| `").append(k).append("` | ").append(String.join("·", codes))
				.append(" | ").append(String.join("·", actual.get(k))).append(" | ")
				.append(codes.equals(actual.get(k)) ? "O" : "X").append(" |\n"));
		Path out = Path.of("build", "contract");
		Files.createDirectories(out);
		Files.writeString(out.resolve("response-codes.md"), table.toString());

		assertThat(actual).isEqualTo(expected);
	}

	@Test
	@DisplayName("주요 스키마의 필드·required 가 chat.yaml 과 같다(FMC: mode=operator, Message.sql)")
	@SuppressWarnings("unchecked")
	void schemaFieldsMatchContract() throws IOException {
		JsonNode schemas = jsonMapper.readTree(webTestClient.get().uri("/v3/api-docs").exchange()
				.expectStatus().isOk()
				.expectBody(byte[].class).returnResult().getResponseBody()).path("components").path("schemas");
		Path contractPath = Path.of("..", "..", "..", "P3_설계", "api", "chat.yaml");
		assumeTrue(Files.exists(contractPath), "chat.yaml 을 찾을 수 없어 건너뜀: " + contractPath.toAbsolutePath());
		Map<String, Object> contract = new Yaml().load(Files.readString(contractPath));
		Map<String, Object> cSchemas = (Map<String, Object>) ((Map<String, Object>) contract.get("components")).get("schemas");

		StringBuilder table = new StringBuilder("| 스키마 | 계약 필드(required) | 구현 필드(required) | 일치 |\n|---|---|---|---|\n");
		boolean allMatch = true;
		for (String name : java.util.List.of("ChatRequest", "Conversation", "ConversationPage", "Message", "FeedbackRequest",
				"Feedback", "Error")) {
			Map<String, Object> c = (Map<String, Object>) cSchemas.get(name);
			Set<String> cProps = new TreeSet<>(((Map<String, Object>) c.get("properties")).keySet());
			Set<String> cReq = new TreeSet<>((java.util.List<String>) c.getOrDefault("required", java.util.List.of()));
			JsonNode impl = schemas.path(name);
			Set<String> iProps = new TreeSet<>(impl.path("properties").propertyNames());
			Set<String> iReq = new TreeSet<>();
			impl.path("required").forEach(n -> iReq.add(n.asString()));
			boolean match = cProps.equals(iProps) && cReq.equals(iReq);
			allMatch &= match;
			table.append("| ").append(name).append(" | ").append(cProps).append(" (").append(cReq).append(") | ")
					.append(iProps).append(" (").append(iReq).append(") | ").append(match ? "O" : "X").append(" |\n");
		}
		// mode 허용값: 계약 enum [operator] = 구현 enum [operator]
		JsonNode modeEnum = schemas.path("ChatRequest").path("properties").path("mode").path("enum");
		table.append("| ChatRequest.mode enum | [operator] | ").append(modeEnum).append(" | ")
				.append(modeEnum.size() == 1 && "operator".equals(modeEnum.get(0).asString()) ? "O" : "X").append(" |\n");
		Path out = Path.of("build", "contract");
		Files.createDirectories(out);
		Files.writeString(out.resolve("schema-diff.md"), table.toString());

		assertThat(allMatch).as(table.toString()).isTrue();
		assertThat(modeEnum).hasSize(1);
		assertThat(modeEnum.get(0).asString()).isEqualTo("operator");
	}
}
