package com.fmc.chat.support;

import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.MDC;
import org.springframework.web.server.ServerWebExchange;

/**
 * X-Request-Id(리테일 NFR-06) 도우미.
 *
 * <p>리액티브 체인은 스레드가 바뀌므로 MDC 를 요청 전체에 걸어 둘 수 없다. 그래서 로그를 남기는 지점에서
 * {@link #log(String, Runnable)}로 잠깐 MDC 에 {@code requestId}를 넣고 지운다. 구조화 JSON 로그
 * ({@code logging.structured.format.console})에 MDC 값이 필드로 함께 찍힌다.
 */
public final class RequestIds {

	public static final String HEADER = "X-Request-Id";
	/** 교환(exchange) 속성 키 — {@link com.fmc.chat.web.RequestIdFilter}가 넣는다. */
	public static final String ATTRIBUTE = RequestIds.class.getName() + ".requestId";
	public static final String MDC_KEY = "requestId";
	private static final int MAX_LENGTH = 64; // chat.message.request_id VARCHAR(64)

	private RequestIds() {
	}

	/** 들어온 값이 없거나 비정상이면 새 UUID 를 만든다. */
	public static String resolve(String incoming) {
		if (incoming == null || incoming.isBlank()) {
			return UUID.randomUUID().toString();
		}
		String trimmed = incoming.trim();
		return trimmed.length() > MAX_LENGTH ? trimmed.substring(0, MAX_LENGTH) : trimmed;
	}

	public static String from(ServerWebExchange exchange) {
		String id = exchange.getAttribute(ATTRIBUTE);
		return id != null ? id : resolve(exchange.getRequest().getHeaders().getFirst(HEADER));
	}

	/** requestId 를 MDC 에 넣은 채로 로그 문장을 실행한다. */
	public static void log(String requestId, Runnable logStatement) {
		try (MDC.MDCCloseable ignored = MDC.putCloseable(MDC_KEY, requestId)) {
			logStatement.run();
		}
	}

	public static void info(Logger log, String requestId, String format, Object... args) {
		log(requestId, () -> log.info(format, args));
	}

	public static void warn(Logger log, String requestId, String format, Object... args) {
		log(requestId, () -> log.warn(format, args));
	}
}
