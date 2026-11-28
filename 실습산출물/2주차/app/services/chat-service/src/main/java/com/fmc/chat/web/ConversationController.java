package com.fmc.chat.web;

import java.util.List;
import java.util.UUID;
import java.util.concurrent.Callable;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import com.fmc.chat.service.ConversationService;
import com.fmc.chat.web.dto.Dtos.ConversationDto;
import com.fmc.chat.web.dto.Dtos.ConversationPage;
import com.fmc.chat.web.dto.Dtos.CreateConversationRequest;
import com.fmc.chat.web.dto.Dtos.FeedbackDto;
import com.fmc.chat.web.dto.Dtos.FeedbackPage;
import com.fmc.chat.web.dto.Dtos.FeedbackRequest;
import com.fmc.chat.web.dto.Dtos.MessageDto;
import com.fmc.chat.web.dto.Dtos.PageDto;

import com.fmc.chat.web.dto.Dtos.ApiError;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

/**
 * 대화·메시지·피드백 REST (chat.yaml). JPA 는 블로킹이므로 모든 호출을 boundedElastic 으로 넘긴다.
 *
 * <p>page/size 범위(0 이상, 1~50)는 서비스에서 검사해 400 {@code {code,message,request_id}}로 응답한다.
 *
 * <p>OpenAPI(Swagger) 표시: 각 operation 의 응답 코드(200/201/400/404)와 스키마를 계약 chat.yaml 과 같게 적는다.
 * 오류 응답은 모두 {@link ApiError}(Error 스키마). 이 정보로 Swagger UI 가 응답 예시를 보여 주고,
 * {@code SwaggerApiTest}가 명세대로 호출·검증한다.
 */
@RestController
public class ConversationController {

	private static final String JSON = "application/json";

	private final ConversationService service;

	public ConversationController(ConversationService service) {
		this.service = service;
	}

	@Tag(name = "conversation")
	@Operation(operationId = "createConversation", summary = "새 대화 만들기", responses = {
			@ApiResponse(responseCode = "201", description = "생성됨",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ConversationDto.class))),
			@ApiResponse(responseCode = "400", description = "요청 형식 오류(mode 누락·허용값 아님)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))) })
	@PostMapping("/api/chat/conversations")
	@ResponseStatus(HttpStatus.CREATED)
	public Mono<ConversationDto> create(@Valid @RequestBody CreateConversationRequest request) {
		return blocking(() -> service.create(request.mode()));
	}

	@Tag(name = "conversation")
	@Operation(operationId = "listConversations", summary = "대화 목록(최근 순, 관리 화면 리테일 SCR-04)", responses = {
			@ApiResponse(responseCode = "200", description = "대화 페이지",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ConversationPage.class))),
			@ApiResponse(responseCode = "400", description = "요청 형식 오류(size>50, page<0, rating 허용값 아님)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))) })
	@GetMapping("/api/chat/conversations")
	public Mono<PageDto<ConversationDto>> list(
			@Parameter(description = "피드백 필터(리테일 AC-FR17-2): up/down = 그 평가가 달린 대화, none = 피드백 없는 대화",
					schema = @Schema(type = "string", allowableValues = { "up", "down", "none" }))
			@RequestParam(required = false) String rating,
			@Parameter(description = "페이지 번호(0부터)", schema = @Schema(type = "integer", minimum = "0", defaultValue = "0"))
			@RequestParam(defaultValue = "0") int page,
			@Parameter(description = "페이지 크기(1~50)", schema = @Schema(type = "integer", minimum = "1", maximum = "50", defaultValue = "20"))
			@RequestParam(defaultValue = "20") int size) {
		return blocking(() -> service.list(rating, page, size));
	}

	@Tag(name = "conversation")
	@Operation(operationId = "listMessages", summary = "대화의 메시지(작성 시각 순, 리테일 AC-FR15-2)", responses = {
			@ApiResponse(responseCode = "200", description = "메시지 목록",
					content = @Content(mediaType = JSON, array = @ArraySchema(schema = @Schema(implementation = MessageDto.class)))),
			@ApiResponse(responseCode = "404", description = "대상 없음(대화가 없음)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))) })
	@GetMapping("/api/chat/conversations/{conversationId}/messages")
	public Mono<List<MessageDto>> messages(@PathVariable UUID conversationId) {
		return blocking(() -> service.messages(conversationId));
	}

	@Tag(name = "feedback")
	@Operation(operationId = "putFeedback", summary = "답변 피드백 저장(재평가는 덮어쓰기, 리테일 AC-FR16-1)", responses = {
			@ApiResponse(responseCode = "200", description = "저장됨",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = FeedbackDto.class))),
			@ApiResponse(responseCode = "400", description = "요청 형식 오류(rating 허용값 아님, reason 500자 초과, 답변이 아닌 메시지)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))),
			@ApiResponse(responseCode = "404", description = "대상 없음(메시지가 없음)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))) })
	@PutMapping("/api/chat/messages/{messageId}/feedback")
	public Mono<FeedbackDto> putFeedback(@PathVariable UUID messageId, @Valid @RequestBody FeedbackRequest request) {
		return blocking(() -> service.putFeedback(messageId, request.rating(), request.reason()));
	}

	@Tag(name = "feedback")
	@Operation(operationId = "listFeedback", summary = "피드백 목록(최근 순)", responses = {
			@ApiResponse(responseCode = "200", description = "피드백 페이지",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = FeedbackPage.class))),
			@ApiResponse(responseCode = "400", description = "요청 형식 오류(size>50, page<0, rating 허용값 아님)",
							content = @Content(mediaType = JSON, schema = @Schema(implementation = ApiError.class))) })
	@GetMapping("/api/chat/feedback")
	public Mono<PageDto<FeedbackDto>> listFeedback(
			@Parameter(description = "평가 필터", schema = @Schema(type = "string", allowableValues = { "up", "down" }))
			@RequestParam(required = false) String rating,
			@Parameter(description = "페이지 번호(0부터)", schema = @Schema(type = "integer", minimum = "0", defaultValue = "0"))
			@RequestParam(defaultValue = "0") int page,
			@Parameter(description = "페이지 크기(1~50)", schema = @Schema(type = "integer", minimum = "1", maximum = "50", defaultValue = "20"))
			@RequestParam(defaultValue = "20") int size) {
		return blocking(() -> service.listFeedback(rating, page, size));
	}

	private static <T> Mono<T> blocking(Callable<T> call) {
		return Mono.fromCallable(call).subscribeOn(Schedulers.boundedElastic());
	}
}
