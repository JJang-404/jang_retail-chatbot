package com.fmc.chat.web;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;

import com.fmc.chat.support.RequestIds;

import reactor.core.publisher.Mono;

/**
 * 모든 요청에 X-Request-Id 를 정한다(리테일 NFR-06, 설계 §3.2).
 * <ol>
 *   <li>들어온 헤더 값(api-gateway 가 부여)을 쓰고, 없으면 UUID 를 만든다.</li>
 *   <li>교환 속성에 넣어 컨트롤러·오류 처리기·오케스트레이터 호출이 같은 값을 쓰게 한다.</li>
 *   <li>응답 헤더에도 같은 값을 넣는다.</li>
 *   <li>요청 하나당 접근 로그 한 줄(JSON, requestId 포함)을 남긴다. actuator 프로브는 소음이라 뺀다.</li>
 * </ol>
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class RequestIdFilter implements WebFilter {

	private static final Logger log = LoggerFactory.getLogger(RequestIdFilter.class);

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
		String requestId = RequestIds.resolve(exchange.getRequest().getHeaders().getFirst(RequestIds.HEADER));
		exchange.getAttributes().put(RequestIds.ATTRIBUTE, requestId);
		exchange.getResponse().getHeaders().set(RequestIds.HEADER, requestId);

		String path = exchange.getRequest().getPath().value();
		long started = System.nanoTime();
		return chain.filter(exchange).doFinally(signal -> {
			if (path.startsWith("/actuator")) {
				return;
			}
			long elapsedMs = (System.nanoTime() - started) / 1_000_000;
			RequestIds.info(log, requestId, "{} {} -> {} ({} ms, {})", exchange.getRequest().getMethod(), path,
					exchange.getResponse().getStatusCode(), elapsedMs, signal);
		});
	}
}
