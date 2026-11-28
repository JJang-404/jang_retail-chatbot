package com.fmc.chat.config;

import java.util.List;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.servers.Server;
import io.swagger.v3.oas.models.tags.Tag;

/**
 * OpenAPI 문서 머리(info·servers·tags) — springdoc 이 컨트롤러에서 만든 paths 와 합쳐 {@code /v3/api-docs}로 내보낸다.
 *
 * <ul>
 *   <li><b>servers = {@code /} 하나(상대 경로)</b>: springdoc 은 servers 가 비어 있을 때만 요청 URL 로 서버 주소를
 *       만든다(springdoc FAQ "How is server URL generated?" — 서버 정의가 있으면 그것을 쓴다). 상대 경로로 고정하면
 *       <ul>
 *         <li>api-gateway 통합 Swagger UI(같은 출처 {@code http://localhost:8080})의 Try it out 이
 *             {@code http://localhost:8080/api/chat/...}로 나가 게이트웨이 라우팅을 그대로 탄다.</li>
 *         <li>서비스 자체 UI({@code http://localhost:8081/swagger-ui/index.html})로 직접 띄워도 같은 출처로 호출된다.</li>
 *       </ul>
 *   </li>
 *   <li>info 는 설계 계약 {@code P3_설계/api/chat.yaml}의 제목·버전과 맞춘다.</li>
 *   <li>tags 순서·설명도 계약과 같게 둬 UI 에서 chat → conversation → feedback 순으로 보이게 한다.</li>
 * </ul>
 */
@Configuration(proxyBeanMethods = false)
public class OpenApiConfig {

	/** build.gradle 의 {@code version}·chat.yaml 의 {@code info.version}과 같게 유지한다. */
	public static final String API_VERSION = "0.1.0";

	@Bean
	OpenAPI chatServiceOpenApi() {
		return new OpenAPI()
				.info(new Info()
						.title("chat-service API (FMC)")
						.version(API_VERSION)
						.description("""
								채팅 스트림 중계, 대화·메시지·피드백 저장·조회 (FMC W1-P4-02, 설계 계약 P3_설계/api/chat.yaml).

								- `POST /api/chat/stream`: fmc-agent 의 SSE 이벤트(agent·citation·token·done·error)를 \
								내용 변경 없이 중계하고 done 시점에 메시지를 저장한다(text/event-stream). \
								done 의 refusal·sql·clarify·simulated 는 그대로 전달된다.
								- `mode` 는 `operator` 하나(ADR-202).
								- JSON 필드는 snake_case, 오류는 모두 `{code, message, request_id}`.
								- 서비스 자체 UI: `/swagger-ui/index.html`, 명세: `/v3/api-docs`. \
								게이트웨이 입구는 `http://fmc.localhost:8080`(ADR-004).
								"""))
				.servers(List.of(new Server().url("/")
						.description("같은 출처(상대 경로) — 게이트웨이 경유 http://fmc.localhost:8080, 직접 띄우면 이 서비스 주소")))
				.tags(List.of(
						new Tag().name("chat").description("채팅 스트림"),
						new Tag().name("conversation").description("대화·메시지 이력"),
						new Tag().name("feedback").description("답변 피드백")));
	}
}
