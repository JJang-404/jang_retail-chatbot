package com.fmc.chat.support;

import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.JsonNodeType;
import tools.jackson.databind.node.ObjectNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 테스트용 최소 OpenAPI 3.1 스키마 검증기·예시 생성기 — 외부 라이브러리 없이 {@code SwaggerApiTest}가 쓴다.
 *
 * <p><b>검증</b>({@link #validate}): 실제 응답 JSON 이 명세 스키마를 만족하는지 본다.
 * <ul>
 *   <li>{@code $ref}({@code #/components/...}) 해석, {@code allOf} 전부 / {@code oneOf}·{@code anyOf} 하나 이상</li>
 *   <li>{@code type}: string·integer·number·boolean·array·object (3.1 의 배열 형태 {@code ["string","null"]} 포함)</li>
 *   <li>{@code required} 필드 존재, {@code enum}·{@code const}, {@code format} uuid·date-time 파싱</li>
 *   <li>object 의 정의된 properties 와 array 의 items 는 재귀 검증(정의되지 않은 추가 필드는 허용)</li>
 * </ul>
 * minLength·pattern 같은 세부 제약은 보지 않는다(요청 검증은 서버의 Bean Validation 이 맡는다).
 *
 * <p><b>예시 생성</b>({@link #sample}): 요청 본문을 명세에서 만든다. required 속성만 채우고,
 * 값은 example → default → enum 첫 값 → 타입별 기본값 순으로 고른다.
 */
public final class OpenApiSchemaValidator {

	private final JsonNode root;
	private final JsonMapper mapper;

	public OpenApiSchemaValidator(JsonNode openApiRoot, JsonMapper mapper) {
		this.root = openApiRoot;
		this.mapper = mapper;
	}

	/** {@code $ref}면 따라가서 실제 스키마(또는 parameter·response 객체)를 돌려준다. */
	public JsonNode resolve(JsonNode node) {
		JsonNode current = node;
		int guard = 0;
		while (current != null && current.has("$ref") && guard++ < 20) {
			String ref = current.get("$ref").asString();
			if (!ref.startsWith("#/")) {
				throw new IllegalArgumentException("외부 $ref 는 지원하지 않음: " + ref);
			}
			JsonNode target = root;
			for (String part : ref.substring(2).split("/")) {
				target = target.get(part.replace("~1", "/").replace("~0", "~"));
				if (target == null) {
					throw new IllegalArgumentException("$ref 를 찾을 수 없음: " + ref);
				}
			}
			current = target;
		}
		return current;
	}

	/** 값을 스키마로 검증하고 위반 목록을 돌려준다(빈 목록 = 통과). */
	public List<String> validate(JsonNode value, JsonNode schema) {
		List<String> errors = new ArrayList<>();
		validate(value, schema, "$", errors);
		return errors;
	}

	private void validate(JsonNode value, JsonNode rawSchema, String path, List<String> errors) {
		if (rawSchema == null || rawSchema.isEmpty()) {
			return; // 스키마 없음 = 무엇이든 허용
		}
		JsonNode schema = resolve(rawSchema);

		if (schema.has("allOf")) {
			for (JsonNode sub : schema.get("allOf")) {
				validate(value, sub, path, errors);
			}
		}
		for (String key : List.of("oneOf", "anyOf")) {
			if (schema.has(key)) {
				boolean any = false;
				for (JsonNode sub : schema.get(key)) {
					if (validate(value, sub).isEmpty()) {
						any = true;
						break;
					}
				}
				if (!any) {
					errors.add(path + ": " + key + " 중 어느 스키마도 만족하지 않음");
				}
			}
		}

		List<String> types = types(schema);
		if (value == null || value.isNull()) {
			if (!types.isEmpty() && !types.contains("null") && !schema.path("nullable").asBoolean(false)) {
				errors.add(path + ": null 은 허용되지 않음(type=" + types + ")");
			}
			return;
		}
		if (!types.isEmpty() && types.stream().noneMatch(t -> matchesType(value, t))) {
			errors.add(path + ": 타입 불일치(기대 " + types + ", 실제 " + value.getNodeType() + ")");
			return;
		}
		if (schema.has("enum")) {
			boolean found = false;
			for (JsonNode allowed : schema.get("enum")) {
				if (allowed.equals(value)) {
					found = true;
					break;
				}
			}
			if (!found) {
				errors.add(path + ": enum " + schema.get("enum") + " 에 없는 값 " + value);
			}
		}
		if (schema.has("const") && !schema.get("const").equals(value)) {
			errors.add(path + ": const " + schema.get("const") + " 와 다른 값 " + value);
		}
		if (value.getNodeType() == JsonNodeType.STRING && schema.has("format")) {
			checkFormat(value.asString(), schema.get("format").asString(), path, errors);
		}
		if (value.isObject()) {
			for (JsonNode req : schema.path("required")) {
				if (!value.has(req.asString())) {
					errors.add(path + ": 필수 필드 누락 '" + req.asString() + "'");
				}
			}
			JsonNode props = schema.path("properties");
			for (String name : props.propertyNames()) {
				if (value.has(name)) {
					validate(value.get(name), props.get(name), path + "." + name, errors);
				}
			}
		}
		if (value.isArray() && schema.has("items")) {
			int i = 0;
			for (JsonNode item : value) {
				validate(item, schema.get("items"), path + "[" + i++ + "]", errors);
			}
		}
	}

	private static List<String> types(JsonNode schema) {
		List<String> types = new ArrayList<>();
		JsonNode type = schema.get("type");
		if (type == null) {
			type = schema.get("types"); // swagger-core 가 3.1 다중 타입을 types 로 내보내는 경우
		}
		if (type == null) {
			return types;
		}
		if (type.isArray()) {
			type.forEach(t -> types.add(t.asString()));
		}
		else {
			types.add(type.asString());
		}
		return types;
	}

	private static boolean matchesType(JsonNode value, String type) {
		return switch (type) {
			case "string" -> value.getNodeType() == JsonNodeType.STRING;
			case "integer" -> value.isIntegralNumber();
			case "number" -> value.isNumber();
			case "boolean" -> value.isBoolean();
			case "array" -> value.isArray();
			case "object" -> value.isObject();
			case "null" -> value.isNull();
			default -> true;
		};
	}

	private static void checkFormat(String text, String format, String path, List<String> errors) {
		try {
			switch (format) {
				case "uuid" -> UUID.fromString(text);
				case "date-time" -> OffsetDateTime.parse(text);
				default -> {
					// 그 밖의 format 은 보지 않는다
				}
			}
		}
		catch (IllegalArgumentException | DateTimeParseException e) {
			errors.add(path + ": format " + format + " 아님 '" + text + "'");
		}
	}

	/** 명세 스키마에서 요청 예시 값을 만든다(required 속성만). */
	public JsonNode sample(JsonNode rawSchema) {
		JsonNode schema = resolve(rawSchema);
		if (schema.has("example")) {
			return schema.get("example");
		}
		if (schema.has("default")) {
			return schema.get("default");
		}
		if (schema.has("enum") && !schema.get("enum").isEmpty()) {
			return schema.get("enum").get(0);
		}
		List<String> types = types(schema);
		String type = types.isEmpty() ? (schema.has("properties") ? "object" : "string") : types.get(0);
		return switch (type) {
			case "object" -> {
				ObjectNode node = mapper.createObjectNode();
				for (JsonNode req : schema.path("required")) {
					String name = req.asString();
					node.set(name, sample(schema.path("properties").path(name)));
				}
				yield node;
			}
			case "array" -> mapper.createArrayNode();
			case "integer" -> mapper.getNodeFactory().numberNode(schema.path("minimum").asInt(1));
			case "number" -> mapper.getNodeFactory().numberNode(schema.path("minimum").asDouble(1.0));
			case "boolean" -> mapper.getNodeFactory().booleanNode(false);
			default -> mapper.getNodeFactory().stringNode(
					"uuid".equals(schema.path("format").asString("")) ? UUID.randomUUID().toString() : "swagger-test");
		};
	}
}
