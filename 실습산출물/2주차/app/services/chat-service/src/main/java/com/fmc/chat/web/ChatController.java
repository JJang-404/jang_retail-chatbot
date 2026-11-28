package com.fmc.chat.web;

import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ServerWebExchange;

import com.fmc.chat.service.ChatStreamService;
import com.fmc.chat.support.RequestIds;
import com.fmc.chat.web.dto.Dtos.ChatRequest;

import com.fmc.chat.web.dto.Dtos.ApiError;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.enums.ParameterIn;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import reactor.core.publisher.Flux;

/**
 * {@code POST /api/chat/stream} — 질문을 보내고 답변을 SSE 로 받는다(chat.yaml streamChat).
 *
 * <p>본문 검증 실패는 스트림 시작 전 400 JSON({@code {code,message,request_id}}). 스트림 시작 후의
 * 하위 서비스 오류·타임아웃은 {@code error} 이벤트로 알리고 닫는다(리테일 AC-FR13-2).
 *
 * <p>OpenAPI(Swagger) 표시: 200 은 {@code text/event-stream}(각 이벤트 data 는 계약 StreamEvent JSON),
 * 400·504 는 Error 스키마. 응답 코드는 계약 chat.yaml streamChat 과 같다.
 */
@RestController
@Validated
@Tag(name = "chat", description = "채팅 스트림")
public class ChatController {

	private final ChatStreamService streamService;

	public ChatController(ChatStreamService streamService) {
		this.streamService = streamService;
	}

	@Operation(operationId = "streamChat", summary = "질문을 보내고 답변을 SSE로 받는다",
			description = "응답은 text/event-stream. 이벤트 이름 agent·token·citation·done·error, 각 data 는 "
					+ "{\"type\": ...} JSON(계약 StreamEvent). done 에 conversation_id·message_id 가 붙는다. "
					+ "15초마다 `: keep-alive` 주석 줄. Swagger UI 는 스트림이 끝난 뒤 전체 원문을 한 번에 보여 준다.",
			responses = {
					@ApiResponse(responseCode = "200", description = "SSE 스트림(text/event-stream). 15초마다 keep-alive 주석 줄",
							content = @Content(mediaType = MediaType.TEXT_EVENT_STREAM_VALUE,
									schema = @Schema(type = "string", description = "SSE 원문: `event: <이름>` + `data: <StreamEvent JSON>`",
											example = "event: token\ndata: {\"type\":\"token\",\"text\":\"EQP-03 수집기 구간이 \"}\n\n"))),
					@ApiResponse(responseCode = "400", description = "요청 형식 오류(스트림 시작 전)",
							content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
									schema = @Schema(implementation = ApiError.class))),
					@ApiResponse(responseCode = "504", description = "스트림 시작 전 하위 서비스 타임아웃",
							content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
									schema = @Schema(implementation = ApiError.class))) })
	@PostMapping(path = "/api/chat/stream", consumes = MediaType.APPLICATION_JSON_VALUE,
			produces = MediaType.TEXT_EVENT_STREAM_VALUE)
	public Flux<ServerSentEvent<String>> stream(@Valid @RequestBody ChatRequest request,
			@Parameter(in = ParameterIn.HEADER, name = RequestIds.HEADER, description = "없으면 api-gateway(또는 이 서비스)가 부여")
			@RequestHeader(name = RequestIds.HEADER, required = false) String requestIdHeader,
			ServerWebExchange exchange) {
		// requestIdHeader 는 계약 문서화용. 실제 값은 RequestIdFilter 가 정한 것(없으면 새 UUID)을 쓴다.
		return streamService.stream(request, RequestIds.from(exchange));
	}
}
