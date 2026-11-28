// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/CorsAndHealthTests.java 복사 → FMC로 고침 (W1-P4-02)
// 바뀐 점: 허용 출처 Vite 5173 → fmc-web 5183, catalog 경로 → /api/fmc/equipment.
package com.fmc.gateway;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import org.springframework.http.HttpHeaders;

import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static org.assertj.core.api.Assertions.assertThat;

/**
 * ⑤ CORS 허용/거부(개발용 fmc-web http://localhost:5183 만 허용)와 헬스 프로브.
 */
class CorsAndHealthTests extends GatewayTestBase {

	private static final String WEB_DEV = "http://localhost:5183";

	private static final String EVIL = "http://evil.example.com";

	@Test
	@DisplayName("허용 출처의 preflight(POST /api/chat/stream) → 200 + Allow-Origin")
	void preflightFromWebDevAllowed() {
		client.options().uri("/api/chat/stream")
				.header(HttpHeaders.ORIGIN, WEB_DEV)
				.header(HttpHeaders.ACCESS_CONTROL_REQUEST_METHOD, "POST")
				.header(HttpHeaders.ACCESS_CONTROL_REQUEST_HEADERS, "content-type,x-request-id")
				.exchange()
				.expectStatus().isOk()
				.expectHeader().valueEquals(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, WEB_DEV);
		assertThat(CHAT.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("허용 출처의 preflight(PUT 피드백) → 200 + Allow-Origin")
	void preflightPutFeedbackAllowed() {
		client.options().uri("/api/chat/messages/m-1/feedback")
				.header(HttpHeaders.ORIGIN, WEB_DEV)
				.header(HttpHeaders.ACCESS_CONTROL_REQUEST_METHOD, "PUT")
				.exchange()
				.expectStatus().isOk()
				.expectHeader().valueEquals(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, WEB_DEV);
	}

	@Test
	@DisplayName("허용 출처의 실제 요청(GET /api/fmc/equipment) → Allow-Origin, X-Request-Id 노출")
	void simpleRequestFromWebDevAllowed() {
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"items\":[]}")));
		client.get().uri("/api/fmc/equipment")
				.header(HttpHeaders.ORIGIN, WEB_DEV)
				.exchange()
				.expectStatus().isOk()
				.expectHeader().valueEquals(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN, WEB_DEV)
				.expectHeader().value(HttpHeaders.ACCESS_CONTROL_EXPOSE_HEADERS,
						v -> assertThat(v).containsIgnoringCase("X-Request-Id"));
	}

	@Test
	@DisplayName("허용하지 않은 출처의 preflight → 403, Allow-Origin 없음")
	void preflightFromOtherOriginRejected() {
		client.options().uri("/api/chat/stream")
				.header(HttpHeaders.ORIGIN, EVIL)
				.header(HttpHeaders.ACCESS_CONTROL_REQUEST_METHOD, "POST")
				.exchange()
				.expectStatus().isForbidden()
				.expectHeader().doesNotExist(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN);
	}

	@Test
	@DisplayName("허용하지 않은 출처의 실제 요청 → 403, 하위 서비스로 보내지 않음")
	void simpleRequestFromOtherOriginRejected() {
		client.get().uri("/api/fmc/equipment")
				.header(HttpHeaders.ORIGIN, EVIL)
				.exchange()
				.expectStatus().isForbidden()
				.expectHeader().doesNotExist(HttpHeaders.ACCESS_CONTROL_ALLOW_ORIGIN);
		assertThat(FMC.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("/actuator/health, /health/liveness, /health/readiness → 200 UP")
	void healthProbes() {
		for (String path : new String[] { "/actuator/health", "/actuator/health/liveness", "/actuator/health/readiness" }) {
			client.get().uri(path).exchange()
					.expectStatus().isOk()
					.expectBody().jsonPath("$.status").isEqualTo("UP");
		}
	}

}
