package com.fmc.chat.support;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * {@link OpenApiSchemaValidator} 자체 검사 — SwaggerApiTest 의 "스키마 통과"가 빈 검증이 아님을 보인다.
 * 계약 Feedback·Error 와 같은 모양의 작은 명세로 통과 1건, 위반 5종(필수 누락·타입·enum·uuid·$ref 배열 항목)을 확인한다.
 */
class OpenApiSchemaValidatorTest {

	private static final JsonMapper MAPPER = JsonMapper.builder().build();

	private static final String SPEC = """
			{"components":{"schemas":{
			  "Feedback":{"type":"object","required":["message_id","rating","updated_at"],"properties":{
			    "message_id":{"type":"string","format":"uuid"},
			    "rating":{"type":"string","enum":["up","down"]},
			    "reason":{"type":"string"},
			    "updated_at":{"type":"string","format":"date-time"}}},
			  "FeedbackPage":{"type":"object","required":["items","total"],"properties":{
			    "items":{"type":"array","items":{"$ref":"#/components/schemas/Feedback"}},
			    "total":{"type":"integer","format":"int64"}}}}}}
			""";

	private final JsonNode root = MAPPER.readTree(SPEC);
	private final OpenApiSchemaValidator validator = new OpenApiSchemaValidator(root, MAPPER);
	private final JsonNode feedback = MAPPER.readTree("{\"$ref\":\"#/components/schemas/Feedback\"}");
	private final JsonNode page = MAPPER.readTree("{\"$ref\":\"#/components/schemas/FeedbackPage\"}");

	private static final String OK = "{\"message_id\":\"6f1c2a3b-1111-4222-8333-944455556666\",\"rating\":\"up\","
			+ "\"updated_at\":\"2026-11-14T10:00:00Z\"}";

	@Test
	@DisplayName("명세에 맞는 값은 위반 0건")
	void validPasses() {
		assertThat(validator.validate(MAPPER.readTree(OK), feedback)).isEmpty();
		assertThat(validator.validate(MAPPER.readTree("{\"items\":[" + OK + "],\"total\":1}"), page)).isEmpty();
	}

	@Test
	@DisplayName("필수 누락·타입·enum·uuid·배열 항목 위반을 잡는다")
	void violationsDetected() {
		assertThat(validator.validate(MAPPER.readTree("{\"rating\":\"up\",\"updated_at\":\"2026-11-14T10:00:00Z\"}"), feedback))
				.anyMatch(e -> e.contains("필수 필드 누락 'message_id'"));
		assertThat(validator.validate(MAPPER.readTree(OK.replace("\"up\"", "1")), feedback))
				.anyMatch(e -> e.contains("타입 불일치"));
		assertThat(validator.validate(MAPPER.readTree(OK.replace("\"up\"", "\"meh\"")), feedback))
				.anyMatch(e -> e.contains("enum"));
		assertThat(validator.validate(MAPPER.readTree(OK.replace("6f1c2a3b-1111-4222-8333-944455556666", "abc")), feedback))
				.anyMatch(e -> e.contains("format uuid"));
		assertThat(validator.validate(MAPPER.readTree("{\"items\":[{\"rating\":\"up\"}],\"total\":\"1\"}"), page))
				.anyMatch(e -> e.startsWith("$.items[0]"))
				.anyMatch(e -> e.startsWith("$.total"));
	}

	@Test
	@DisplayName("요청 예시 생성: required 속성만, enum 첫 값")
	void sampleUsesRequiredAndEnum() {
		JsonNode sample = validator.sample(feedback);
		assertThat(sample.propertyNames()).containsExactlyInAnyOrder("message_id", "rating", "updated_at");
		assertThat(sample.get("rating").asString()).isEqualTo("up");
	}
}
