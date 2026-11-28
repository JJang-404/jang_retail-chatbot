// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/TimeoutAndErrorTests.java 복사 → FMC로 고침 (W1-P4-02)
// 바뀐 점: catalog 5초 → fmc 5초, chat 10초 타임아웃 시험 추가.
package com.fmc.gateway;

import com.github.tomakehurst.wiremock.http.Fault;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import org.springframework.http.MediaType;

import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static org.assertj.core.api.Assertions.assertThat;

/**
 * ④ 라우트별 응답 타임아웃과 게이트웨이 오류 JSON (FMC 설계서 §2.1 fmc 5초·chat 10초, §2.2 오류 형식).
 */
class TimeoutAndErrorTests extends GatewayTestBase {

	private long timeoutCase(com.github.tomakehurst.wiremock.WireMockServer stub, String path, int delayMs, String rid) {
		stub.stubFor(get(urlPathEqualTo(path))
				.willReturn(aResponse().withFixedDelay(delayMs)
						.withHeader("Content-Type", "application/json").withBody("{}")));
		long start = System.nanoTime();
		var result = client.get().uri(path)
				.header(RequestIdWebFilter.HEADER, rid)
				.exchange()
				.expectStatus().isEqualTo(504)
				.expectHeader().contentType(MediaType.APPLICATION_JSON)
				.expectHeader().valueEquals(RequestIdWebFilter.HEADER, rid)
				.expectBody()
				.jsonPath("$.code").isEqualTo("UPSTREAM_TIMEOUT")
				.jsonPath("$.message").isNotEmpty()
				.jsonPath("$.request_id").isEqualTo(rid)
				.returnResult();
		long elapsedMs = (System.nanoTime() - start) / 1_000_000;
		System.out.printf("timeout %s: %d ms, body=%s%n", path, elapsedMs, new String(result.getResponseBodyContent()));
		return elapsedMs;
	}

	@Test
	@DisplayName("fmc가 5초를 넘기면(6.5초) 504 {code:UPSTREAM_TIMEOUT, message, request_id}")
	void fmcTimeoutReturns504Json() {
		long elapsedMs = timeoutCase(FMC, "/api/fmc/equipment", 6500, "req-timeout-fmc");
		assertThat(elapsedMs).isBetween(4_800L, 6_400L);
	}

	@Test
	@DisplayName("fmc가 5초 안에 응답하면(4초) 정상 중계")
	void fmcWithinTimeoutPasses() {
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment"))
				.willReturn(aResponse().withFixedDelay(4000)
						.withHeader("Content-Type", "application/json").withBody("{\"items\":[]}")));
		client.get().uri("/api/fmc/equipment").exchange().expectStatus().isOk();
	}

	@Test
	@DisplayName("chat REST가 10초를 넘기면(11.5초) 504 UPSTREAM_TIMEOUT")
	void chatTimeoutReturns504Json() {
		long elapsedMs = timeoutCase(CHAT, "/api/chat/conversations", 11500, "req-timeout-chat");
		assertThat(elapsedMs).isBetween(9_800L, 11_400L);
	}

	@Test
	@DisplayName("하위 응답이 중간에 끊기면 502 {code:UPSTREAM_ERROR}")
	void brokenUpstreamResponseReturns502Json() {
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment"))
				.willReturn(aResponse().withFault(Fault.EMPTY_RESPONSE)));
		client.get().uri("/api/fmc/equipment")
				.header(RequestIdWebFilter.HEADER, "req-502-1")
				.exchange()
				.expectStatus().isEqualTo(502)
				.expectBody()
				.jsonPath("$.code").isEqualTo("UPSTREAM_ERROR")
				.jsonPath("$.request_id").isEqualTo("req-502-1");
	}

	@Test
	@DisplayName("하위 서비스가 스스로 돌려준 오류(404 JSON)는 바꾸지 않고 그대로 중계")
	void upstreamErrorIsPassedThrough() {
		String upstreamBody = "{\"code\":\"EQUIPMENT_NOT_FOUND\",\"message\":\"없음\",\"request_id\":\"req-pass-1\"}";
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment/EQP-99/path"))
				.willReturn(aResponse().withStatus(404)
						.withHeader("Content-Type", "application/json").withBody(upstreamBody)));
		client.get().uri("/api/fmc/equipment/EQP-99/path")
				.header(RequestIdWebFilter.HEADER, "req-pass-1")
				.exchange()
				.expectStatus().isNotFound()
				.expectBody().json(upstreamBody);
	}

}
