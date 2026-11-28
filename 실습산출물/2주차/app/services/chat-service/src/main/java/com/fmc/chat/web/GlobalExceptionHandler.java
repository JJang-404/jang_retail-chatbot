package com.fmc.chat.web;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.bind.support.WebExchangeBindException;
import org.springframework.web.method.annotation.HandlerMethodValidationException;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.ServerWebInputException;

import com.fmc.chat.support.ApiException;
import com.fmc.chat.support.RequestIds;
import com.fmc.chat.web.dto.Dtos.ApiError;

/**
 * 오류 응답을 계약의 Error 스키마 {@code {code, message, request_id}} 로 통일한다(설계 §3.2, 리테일 AC-FR13-2).
 *
 * <table>
 *   <caption>코드</caption>
 *   <tr><th>예외</th><th>상태</th><th>code</th></tr>
 *   <tr><td>요청 본문 검증 실패·형식 오류</td><td>400</td><td>BAD_REQUEST</td></tr>
 *   <tr><td>{@link ApiException}</td><td>지정값</td><td>지정값(예: NOT_FOUND)</td></tr>
 *   <tr><td>그 밖의 예외</td><td>500</td><td>INTERNAL</td></tr>
 * </table>
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

	private static final Logger log = LoggerFactory.getLogger(GlobalExceptionHandler.class);

	@ExceptionHandler(ApiException.class)
	ResponseEntity<ApiError> handleApi(ApiException ex, ServerWebExchange exchange) {
		return body(ex.status(), ex.code(), ex.getMessage(), exchange);
	}

	@ExceptionHandler(WebExchangeBindException.class)
	ResponseEntity<ApiError> handleBind(WebExchangeBindException ex, ServerWebExchange exchange) {
		String detail = ex.getFieldErrors().stream()
				.map(e -> e.getField() + ": " + e.getDefaultMessage())
				.reduce((a, b) -> a + "; " + b)
				.orElse("요청 형식 오류");
		return body(HttpStatus.BAD_REQUEST, "BAD_REQUEST", detail, exchange);
	}

	@ExceptionHandler(HandlerMethodValidationException.class)
	ResponseEntity<ApiError> handleMethodValidation(HandlerMethodValidationException ex, ServerWebExchange exchange) {
		return body(HttpStatus.BAD_REQUEST, "BAD_REQUEST", "요청 파라미터 검증 실패", exchange);
	}

	@ExceptionHandler(ServerWebInputException.class)
	ResponseEntity<ApiError> handleInput(ServerWebInputException ex, ServerWebExchange exchange) {
		return body(HttpStatus.BAD_REQUEST, "BAD_REQUEST", "요청 형식 오류: " + ex.getReason(), exchange);
	}

	@ExceptionHandler(ResponseStatusException.class)
	ResponseEntity<ApiError> handleStatus(ResponseStatusException ex, ServerWebExchange exchange) {
		HttpStatus status = HttpStatus.resolve(ex.getStatusCode().value());
		if (status == null) {
			status = HttpStatus.INTERNAL_SERVER_ERROR;
		}
		return body(status, status.name(), ex.getReason() != null ? ex.getReason() : status.getReasonPhrase(), exchange);
	}

	@ExceptionHandler(Exception.class)
	ResponseEntity<ApiError> handleOther(Exception ex, ServerWebExchange exchange) {
		String requestId = RequestIds.from(exchange);
		RequestIds.log(requestId, () -> log.error("처리되지 않은 예외", ex));
		return body(HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL", "내부 오류", exchange);
	}

	private static ResponseEntity<ApiError> body(HttpStatus status, String code, String message,
			ServerWebExchange exchange) {
		return ResponseEntity.status(status)
				.contentType(MediaType.APPLICATION_JSON)
				.body(new ApiError(code, message, RequestIds.from(exchange)));
	}
}
