// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/RoutingTests.java 복사 → FMC로 고침 (W1-P4-02)
// 바뀐 점: catalog 라우트 시험 → fmc 라우트(GET만) 시험, 쓰기 메서드 404·/healthz 비노출 시험 추가.
package com.fmc.gateway;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;

import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
import static com.github.tomakehurst.wiremock.client.WireMock.any;
import static com.github.tomakehurst.wiremock.client.WireMock.anyUrl;
import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.getRequestedFor;
import static com.github.tomakehurst.wiremock.client.WireMock.equalToJson;
import static com.github.tomakehurst.wiremock.client.WireMock.post;
import static com.github.tomakehurst.wiremock.client.WireMock.postRequestedFor;
import static com.github.tomakehurst.wiremock.client.WireMock.putRequestedFor;
import static com.github.tomakehurst.wiremock.client.WireMock.urlEqualTo;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static org.assertj.core.api.Assertions.assertThat;

/**
 * ① 경로별 라우팅 — FMC 설계서 §2.1 라우팅 표와 1:1로 대조한다.
 * 경로 변환이 없으므로 하위 서비스가 받은 경로·쿼리가 게이트웨이에 들어온 것과 같아야 한다.
 */
@ExtendWith(OutputCaptureExtension.class)
class RoutingTests extends GatewayTestBase {

	@Test
	@DisplayName("GET /api/fmc/** → fmc-data, 경로·쿼리 그대로 (fmc 라우트)")
	void fmcRoute(CapturedOutput output) {
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/alerts"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"from\":\"fmc\"}")));

		client.get().uri("/api/fmc/alerts?equipment_id=EQP-03&limit=50").exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.from").isEqualTo("fmc");

		FMC.verify(1, getRequestedFor(urlEqualTo("/api/fmc/alerts?equipment_id=EQP-03&limit=50")));
		assertThat(CHAT.getAllServeEvents()).isEmpty();
		awaitOutputContains(output, "route=fmc)");
	}

	@ParameterizedTest(name = "{0} /api/fmc/alerts → 404 NOT_FOUND, fmc-data에 안 감")
	@ValueSource(strings = { "POST", "PUT", "DELETE", "PATCH" })
	@DisplayName("/api/fmc/** 쓰기 메서드는 라우트가 없어 404 JSON (설계서 §2.2 쓰기 경로)")
	void fmcWriteMethodsAreNotRouted(String method) {
		FMC.stubFor(any(anyUrl()).willReturn(aResponse().withStatus(200)));

		var spec = client.method(HttpMethod.valueOf(method)).uri("/api/fmc/alerts")
				.header(RequestIdWebFilter.HEADER, "rid-fmc-" + method);
		var response = method.equals("DELETE") ? spec.exchange()
				: spec.contentType(MediaType.APPLICATION_JSON).bodyValue("{}").exchange();
		response.expectStatus().isNotFound()
				.expectHeader().contentType(MediaType.APPLICATION_JSON)
				.expectBody()
				.jsonPath("$.code").isEqualTo("NOT_FOUND")
				.jsonPath("$.request_id").isEqualTo("rid-fmc-" + method);

		assertThat(FMC.getAllServeEvents()).isEmpty();
		assertThat(CHAT.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("POST /api/fmc/sql → fmc-data, 본문 그대로 (fmc-sql 라우트, W1-P3-06)")
	void fmcSqlRoute(CapturedOutput output) {
		FMC.stubFor(post(urlEqualTo("/api/fmc/sql"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"row_count\":1}")));
		String body = "{\"sql\":\"SELECT equipment_id FROM ops.alert LIMIT 5\"}";

		client.post().uri("/api/fmc/sql").contentType(MediaType.APPLICATION_JSON).bodyValue(body).exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.row_count").isEqualTo(1);

		FMC.verify(1, postRequestedFor(urlEqualTo("/api/fmc/sql")).withRequestBody(equalToJson(body)));
		awaitOutputContains(output, "route=fmc-sql)");
	}

	@Test
	@DisplayName("PUT /api/fmc/preprocess/config → fmc-data (fmc-preprocess 라우트, W1-P3-06)")
	void fmcPreprocessRoute(CapturedOutput output) {
		FMC.stubFor(any(urlEqualTo("/api/fmc/preprocess/config"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"settle_s\":2}")));
		String body = "{\"settle_s\":2}";

		client.put().uri("/api/fmc/preprocess/config").contentType(MediaType.APPLICATION_JSON).bodyValue(body).exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.settle_s").isEqualTo(2);

		FMC.verify(1, putRequestedFor(urlEqualTo("/api/fmc/preprocess/config")).withRequestBody(equalToJson(body)));
		awaitOutputContains(output, "route=fmc-preprocess)");
	}

	@ParameterizedTest(name = "{0} → 404, fmc-data에 안 감")
	@ValueSource(strings = { "PUT /api/fmc/sql", "DELETE /api/fmc/sql", "POST /api/fmc/preprocess/config",
			"DELETE /api/fmc/preprocess/config", "POST /api/fmc/sql/examples", "PUT /api/fmc/equipment" })
	@DisplayName("쓰기 경로는 POST /sql·PUT /preprocess/config 둘만 — 다른 메서드·경로 조합은 404")
	void onlyTwoFmcWritesAreRouted(String methodAndPath) {
		FMC.stubFor(any(anyUrl()).willReturn(aResponse().withStatus(200)));
		String[] mp = methodAndPath.split(" ");

		var spec = client.method(HttpMethod.valueOf(mp[0])).uri(mp[1]);
		var response = mp[0].equals("DELETE") ? spec.exchange()
				: spec.contentType(MediaType.APPLICATION_JSON).bodyValue("{}").exchange();
		response.expectStatus().isNotFound().expectBody().jsonPath("$.code").isEqualTo("NOT_FOUND");

		assertThat(FMC.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("GET /api/demo/state → fmc-live /demo/state (demo 라우트, 앞 /api만 뗌)")
	void demoStateRoute(CapturedOutput output) {
		DEMO.stubFor(get(urlEqualTo("/demo/state"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"running\":true}")));

		client.get().uri("/api/demo/state").header(RequestIdWebFilter.HEADER, "rid-demo").exchange()
				.expectStatus().isOk()
				.expectHeader().valueEquals(RequestIdWebFilter.HEADER, "rid-demo")
				.expectBody().jsonPath("$.running").isEqualTo(true);

		DEMO.verify(1, getRequestedFor(urlEqualTo("/demo/state")));
		assertThat(FMC.getAllServeEvents()).isEmpty();
		assertThat(CHAT.getAllServeEvents()).isEmpty();
		awaitOutputContains(output, "route=demo)");
	}

	@ParameterizedTest(name = "POST /api/demo/{0} → fmc-live /demo/{0}, 본문 그대로")
	@ValueSource(strings = { "inject", "clear" })
	@DisplayName("POST /api/demo/inject·clear → fmc-live /demo/inject·clear")
	void demoPostRoutes(String action) {
		DEMO.stubFor(post(urlEqualTo("/demo/" + action))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"ok\":true}")));
		String body = "{\"equipment_id\":\"EQP-03\",\"kind\":\"A07\"}";

		client.post().uri("/api/demo/" + action).contentType(MediaType.APPLICATION_JSON).bodyValue(body).exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.ok").isEqualTo(true);

		DEMO.verify(1, postRequestedFor(urlEqualTo("/demo/" + action)).withRequestBody(equalToJson(body)));
		assertThat(FMC.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("DELETE /api/demo/** 는 Method=GET,POST 조건 밖이라 404, fmc-live에 안 감")
	void demoDeleteIsNotRouted() {
		DEMO.stubFor(any(anyUrl()).willReturn(aResponse().withStatus(200)));

		client.delete().uri("/api/demo/clear").exchange().expectStatus().isNotFound();

		assertThat(DEMO.getAllServeEvents()).isEmpty();
	}

	@Test
	@DisplayName("GET /api/chat/** → chat-service (chat 라우트)")
	void chatRoute(CapturedOutput output) {
		CHAT.stubFor(get(urlEqualTo("/api/chat/conversations?page=0&size=20"))
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("{\"from\":\"chat\"}")));

		client.get().uri("/api/chat/conversations?page=0&size=20").exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.from").isEqualTo("chat");

		CHAT.verify(1, getRequestedFor(urlEqualTo("/api/chat/conversations?page=0&size=20")));
		assertThat(FMC.getAllServeEvents()).isEmpty();
		awaitOutputContains(output, "route=chat)");
	}

	@Test
	@DisplayName("POST /api/chat/stream → chat-stream 라우트(chat보다 먼저 평가)")
	void chatStreamRouteWinsOverChat(CapturedOutput output) {
		CHAT.stubFor(post(urlEqualTo("/api/chat/stream"))
				.willReturn(aResponse().withHeader("Content-Type", "text/event-stream")
						.withBody("event: done\ndata: {}\n\n")));

		client.post().uri("/api/chat/stream")
				.contentType(MediaType.APPLICATION_JSON)
				.bodyValue("{\"message\":\"EQP-03 데이터가 안 들어와요\",\"mode\":\"operator\"}")
				.exchange()
				.expectStatus().isOk()
				.expectBody(String.class).value(body -> assertThat(body).contains("event: done"));

		CHAT.verify(1, postRequestedFor(urlEqualTo("/api/chat/stream")));
		awaitOutputContains(output, "route=chat-stream)");
	}

	@Test
	@DisplayName("GET /api/chat/stream 은 Method=POST 조건에 안 맞아 chat 라우트로 간다")
	void getOnStreamPathFallsBackToChatRoute(CapturedOutput output) {
		CHAT.stubFor(any(anyUrl()).willReturn(aResponse().withStatus(405)));

		client.get().uri("/api/chat/stream").exchange().expectStatus().isEqualTo(405);

		CHAT.verify(1, getRequestedFor(urlEqualTo("/api/chat/stream")));
		awaitOutputContains(output, "GET /api/chat/stream -> 405", "route=chat)");
	}

	@ParameterizedTest(name = "{0} → 404 JSON")
	@ValueSource(strings = { "/api/unknown/thing", "/api/catalog/products", "/healthz", "/api/docs/swagger-ui/index.html" })
	@DisplayName("라우트가 없는 경로(리테일 catalog·docs, fmc-data /healthz 포함) → 404 {code, message, request_id}")
	void noRouteReturns404Json(String path) {
		client.get().uri(path)
				.header(RequestIdWebFilter.HEADER, "rid-404")
				.exchange()
				.expectStatus().isNotFound()
				.expectHeader().contentType(MediaType.APPLICATION_JSON)
				.expectHeader().valueEquals(RequestIdWebFilter.HEADER, "rid-404")
				.expectBody()
				.jsonPath("$.code").isEqualTo("NOT_FOUND")
				.jsonPath("$.message").isNotEmpty()
				.jsonPath("$.request_id").isEqualTo("rid-404");

		assertThat(CHAT.getAllServeEvents()).isEmpty();
		assertThat(FMC.getAllServeEvents()).isEmpty();
		assertThat(DEMO.getAllServeEvents()).isEmpty();
	}

}
