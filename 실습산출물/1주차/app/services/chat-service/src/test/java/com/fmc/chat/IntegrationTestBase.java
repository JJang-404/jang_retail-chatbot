package com.fmc.chat;

import org.junit.jupiter.api.BeforeEach;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webtestclient.autoconfigure.AutoConfigureWebTestClient;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.fmc.chat.service.TitleSummarizer;
import com.fmc.chat.support.StubOrchestrator;

/**
 * 통합 테스트 공통 설정 — 모든 하위 클래스가 같은 Spring 컨텍스트(=같은 PostgreSQL 컨테이너)를 재사용한다.
 * <ul>
 *   <li>PostgreSQL: Testcontainers {@code postgres:18.7} + Flyway V1 + ddl-auto=validate</li>
 *   <li>fmc-agent: {@link StubOrchestrator}(가짜 상류, Reactor Netty 임의 포트)</li>
 *   <li>무응답 한도 1초·한 턴 한도 4초·keep-alive 300ms 로 줄여 타임아웃·keep-alive 를 빠르게 시험</li>
 *   <li>제목 요약기({@link TitleSummarizer})는 모킹 — LiteLLM 을 부르지 않는다</li>
 * </ul>
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@AutoConfigureWebTestClient
@Import(TestcontainersConfiguration.class)
public abstract class IntegrationTestBase {

	@DynamicPropertySource
	static void properties(DynamicPropertyRegistry registry) {
		registry.add("chat.agent.base-url", StubOrchestrator::baseUrl);
		registry.add("chat.agent.idle-timeout", () -> "1s");
		registry.add("chat.agent.turn-timeout", () -> "4s");
		registry.add("chat.stream.keep-alive", () -> "300ms");
		registry.add("logging.structured.format.console", () -> "");
	}

	@Autowired
	protected WebTestClient webTestClient;

	@Autowired
	protected JdbcTemplate jdbc;

	@MockitoBean
	protected TitleSummarizer titleSummarizer;

	@BeforeEach
	void cleanDatabase() {
		jdbc.execute("TRUNCATE chat.feedback, chat.message, chat.conversation CASCADE");
		Mockito.reset(titleSummarizer);
		Mockito.when(titleSummarizer.summarize(Mockito.anyString(), Mockito.anyString())).thenReturn("테스트 제목");
	}
}
