package com.fmc.chat.support;

import org.springframework.http.HttpStatus;

/**
 * 계약의 오류 응답({@code {code, message, request_id}})으로 바뀌는 예외.
 * {@link com.fmc.chat.web.GlobalExceptionHandler}가 상태 코드·JSON 으로 변환한다.
 */
public class ApiException extends RuntimeException {

	private final HttpStatus status;
	private final String code;

	public ApiException(HttpStatus status, String code, String message) {
		super(message);
		this.status = status;
		this.code = code;
	}

	public static ApiException badRequest(String code, String message) {
		return new ApiException(HttpStatus.BAD_REQUEST, code, message);
	}

	public static ApiException notFound(String code, String message) {
		return new ApiException(HttpStatus.NOT_FOUND, code, message);
	}

	public HttpStatus status() {
		return status;
	}

	public String code() {
		return code;
	}
}
