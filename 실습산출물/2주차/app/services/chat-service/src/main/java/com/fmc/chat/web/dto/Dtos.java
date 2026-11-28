package com.fmc.chat.web.dto;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.media.Schema.RequiredMode;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * chat.yaml 계약(FMC)의 요청·응답 스키마. JSON 필드는 snake_case.
 *
 * <p>출처(J-6): 리테일 {@code com.retail.chat.web.dto.Dtos} 복사 후 FMC 로 수정 —
 * {@code mode} 는 {@code operator} 하나(ADR-202), 리테일 문구 옵션(CopyOptions·options) 삭제,
 * Message 에 {@code sql}(FMC-F004-AC1) 추가, 계약 Message 에 없는 {@code needs_review} 는 응답에서 뺐다(DB 에는 저장 — done 에는 그대로 실림).
 *
 * <p>여러 단어 필드에는 {@code @JsonProperty("snake_case")}를 직접 붙였다. 전역 설정
 * {@code spring.jackson.property-naming-strategy=SNAKE_CASE}와 결과가 같지만, springdoc 이 만드는
 * {@code /v3/api-docs} 스키마에도 같은 이름이 나오게 하려는 것이다(Jackson 3 전역 설정을 springdoc 이 읽는지는 확인 필요).
 *
 * <p>{@code @Schema}는 OpenAPI(Swagger) 문서용이다. 계약의 {@code required}·{@code enum}을 그대로 적어
 * Swagger UI 와 {@code SwaggerApiTest}(명세 기반 호출·응답 검증)가 같은 기준을 쓰게 한다. 동작은 바꾸지 않는다.
 */
public final class Dtos {

	/** FMC 의 유일한 모드(작업자, ADR-202). DB CHECK (mode IN ('operator'))와 같다. */
	public static final String MODE_OPERATOR = "operator";

	private Dtos() {
	}

	/** {@code POST /api/chat/stream} 요청 (ChatRequest). */
	public record ChatRequest(
			@Schema(description = "없으면 새 대화를 만든다") @JsonProperty("conversation_id") UUID conversationId,
			@Schema(description = "질문(1~2000자)", example = "EQP-03 데이터가 안 들어와요") @NotBlank @Size(min = 1, max = 2000) String message,
			@Schema(allowableValues = { MODE_OPERATOR }, example = MODE_OPERATOR)
			@NotNull @Pattern(regexp = MODE_OPERATOR) String mode) {
	}

	/** {@code POST /api/chat/conversations} 요청. */
	public record CreateConversationRequest(
			@Schema(allowableValues = { MODE_OPERATOR }, example = MODE_OPERATOR)
			@NotNull @Pattern(regexp = MODE_OPERATOR) String mode) {
	}

	/** Conversation 스키마. */
	@JsonInclude(JsonInclude.Include.NON_NULL)
	@Schema(name = "Conversation")
	public record ConversationDto(
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("conversation_id") UUID conversationId,
			@Schema(requiredMode = RequiredMode.REQUIRED, allowableValues = { MODE_OPERATOR }) String mode,
			@Schema(description = "첫 답변 뒤 비동기로 채워지는 20자 이내 요약") String title,
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("created_at") OffsetDateTime createdAt) {
	}

	/** 페이지 응답(ConversationPage, 피드백 페이지 공통 모양). */
	public record PageDto<T>(List<T> items, int page, int size, long total) {
	}

	/** OpenAPI 문서용 — {@code PageDto<ConversationDto>}의 모양(계약 ConversationPage). 코드에서는 쓰지 않는다. */
	@Schema(name = "ConversationPage")
	public record ConversationPage(
			@Schema(requiredMode = RequiredMode.REQUIRED) List<ConversationDto> items,
			@Schema(requiredMode = RequiredMode.REQUIRED) int page,
			@Schema(requiredMode = RequiredMode.REQUIRED) int size,
			@Schema(requiredMode = RequiredMode.REQUIRED) long total) {
	}

	/** OpenAPI 문서용 — {@code PageDto<FeedbackDto>}의 모양(계약 listFeedback 200). 코드에서는 쓰지 않는다. */
	@Schema(name = "FeedbackPage")
	public record FeedbackPage(
			@Schema(requiredMode = RequiredMode.REQUIRED) List<FeedbackDto> items,
			@Schema(requiredMode = RequiredMode.REQUIRED) int page,
			@Schema(requiredMode = RequiredMode.REQUIRED) int size,
			@Schema(requiredMode = RequiredMode.REQUIRED) long total) {
	}

	/** Message 스키마. citations 는 citation 이벤트 data 객체 배열. */
	@JsonInclude(JsonInclude.Include.NON_NULL)
	@Schema(name = "Message")
	public record MessageDto(
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("message_id") UUID messageId,
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("conversation_id") UUID conversationId,
			@Schema(requiredMode = RequiredMode.REQUIRED, allowableValues = { "user", "assistant" }) String role,
			@Schema(requiredMode = RequiredMode.REQUIRED) String content,
			@Schema(description = "citation 이벤트 data 객체 배열(답변에만)") List<Map<String, Object>> citations,
			List<String> route,
			@Schema(description = "F2 답변이면 실행한 SQL(FMC-F004-AC1). 없으면 null", nullable = true) String sql,
			@JsonProperty("request_id") String requestId,
			@JsonProperty("ttft_ms") Integer ttftMs,
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("created_at") OffsetDateTime createdAt) {
	}

	/** FeedbackRequest 스키마. */
	public record FeedbackRequest(
			@Schema(allowableValues = { "up", "down" }, example = "up") @NotNull @Pattern(regexp = "up|down") String rating,
			@Size(max = 500) String reason) {
	}

	/** Feedback 스키마. */
	@JsonInclude(JsonInclude.Include.NON_NULL)
	@Schema(name = "Feedback")
	public record FeedbackDto(
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("message_id") UUID messageId,
			@Schema(requiredMode = RequiredMode.REQUIRED, allowableValues = { "up", "down" }) String rating,
			String reason,
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("updated_at") OffsetDateTime updatedAt) {
	}

	/** Error 스키마 — 모든 오류 응답과 SSE error 이벤트의 공통 필드. */
	@Schema(name = "Error")
	public record ApiError(
			@Schema(requiredMode = RequiredMode.REQUIRED, example = "BAD_REQUEST") String code,
			@Schema(requiredMode = RequiredMode.REQUIRED) String message,
			@Schema(requiredMode = RequiredMode.REQUIRED) @JsonProperty("request_id") String requestId) {
	}

	/** agent.yaml AgentRequest — fmc-agent 로 보내는 본문. */
	@JsonInclude(JsonInclude.Include.NON_NULL)
	public record AgentRequest(
			@JsonProperty("conversation_id") UUID conversationId,
			String message,
			String mode,
			List<HistoryTurn> history) {
	}

	/** agent.yaml HistoryTurn. */
	public record HistoryTurn(String role, String content) {
	}
}
