package com.fmc.chat;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Swagger UI 노출 확인(springdoc-openapi-starter-webflux-ui 3.2.0).
 *
 * <table>
 *   <caption>확인하는 URL</caption>
 *   <tr><th>URL</th><th>기대</th></tr>
 *   <tr><td>{@code /swagger-ui.html}</td><td>3xx → {@code /swagger-ui/index.html} (springdoc.swagger-ui.path 기본값)</td></tr>
 *   <tr><td>{@code /swagger-ui/index.html}</td><td>200 text/html, swagger-ui 번들 포함</td></tr>
 *   <tr><td>{@code /v3/api-docs/swagger-config}</td><td>200 JSON, UI 가 읽을 명세 url = {@code /v3/api-docs}</td></tr>
 *   <tr><td>{@code /v3/api-docs}</td><td>200, info(title·version·description) 와 servers = {@code [{url: "/"}]}</td></tr>
 * </table>
 */
class SwaggerUiTest extends IntegrationTestBase {

	@Autowired
	JsonMapper jsonMapper;

	@Test
	@DisplayName("/swagger-ui.html 은 /swagger-ui/index.html 로 리다이렉트하고, index.html 은 200 + swagger-ui 를 포함한다")
	void swaggerUiIsServed() {
		webTestClient.get().uri("/swagger-ui.html").exchange()
				.expectStatus().is3xxRedirection()
				.expectHeader().value("Location", loc -> assertThat(loc).endsWith("/swagger-ui/index.html"));

		byte[] html = webTestClient.get().uri("/swagger-ui/index.html").exchange()
				.expectStatus().isOk()
				.expectHeader().contentTypeCompatibleWith(MediaType.TEXT_HTML)
				.expectBody().returnResult().getResponseBody();
		assertThat(new String(html, StandardCharsets.UTF_8)).contains("swagger-ui", "Swagger UI");
	}

	@Test
	@DisplayName("/v3/api-docs/swagger-config 200 — UI 가 이 서비스의 /v3/api-docs 를 읽는다")
	void swaggerConfigPointsToApiDocs() {
		JsonNode config = jsonMapper.readTree(webTestClient.get().uri("/v3/api-docs/swagger-config").exchange()
				.expectStatus().isOk()
				.expectHeader().contentTypeCompatibleWith(MediaType.APPLICATION_JSON)
				.expectBody(byte[].class).returnResult().getResponseBody());
		assertThat(config.path("url").asString()).isEqualTo("/v3/api-docs");
		assertThat(config.path("configUrl").asString()).isEqualTo("/v3/api-docs/swagger-config");
	}

	@Test
	@DisplayName("/v3/api-docs 의 info 가 채워져 있고 servers 는 상대 경로 '/' 하나다")
	void apiDocsInfoAndRelativeServer() {
		JsonNode docs = jsonMapper.readTree(webTestClient.get().uri("/v3/api-docs").exchange()
				.expectStatus().isOk()
				.expectBody(byte[].class).returnResult().getResponseBody());
		assertThat(docs.path("info").path("title").asString()).isEqualTo("chat-service API (FMC)"); // chat.yaml info.title 과 같다
		assertThat(docs.path("info").path("version").asString()).isEqualTo("0.1.0");
		assertThat(docs.path("info").path("description").asString()).isNotBlank();
		assertThat(docs.path("servers")).hasSize(1);
		assertThat(docs.path("servers").get(0).path("url").asString()).isEqualTo("/");
		// 모든 operation 에 summary 가 있다
		docs.path("paths").properties().forEach(p -> p.getValue().properties().forEach(m ->
				assertThat(m.getValue().path("summary").asString()).as(m.getKey() + " " + p.getKey() + " summary").isNotBlank()));
		// SSE 엔드포인트는 text/event-stream 으로 표시
		assertThat(docs.at("/paths/~1api~1chat~1stream/post/responses/200/content").has("text/event-stream")).isTrue();
	}
}
