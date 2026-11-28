// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/GatewayTestBase.java 복사 → FMC로 고침 (W1-P4-02)
// 바뀐 점: 하위 스텁 catalog-service → fmc-data, 환경 변수 CATALOG_SERVICE_URL → FMC_DATA_URL.
// W1-P3-06: 시연 제어 대상 fmc-live 스텁(DEMO, FMC_LIVE_URL) 추가.
package com.fmc.gateway;

import java.time.Duration;
import java.util.Arrays;

import com.github.tomakehurst.wiremock.WireMockServer;
import org.junit.jupiter.api.BeforeEach;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.reactive.server.WebTestClient;

import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static org.assertj.core.api.Assertions.assertThat;

/**
 * 통합 테스트 공통 바탕.
 *
 * <p>하위 서비스 2개(chat-service, fmc-data)를 WireMock 스텁 서버 2대로 대신한다. 스텁은 JVM에서 한 번만 띄우고,
 * 게이트웨이의 {@code CHAT_SERVICE_URL}·{@code FMC_DATA_URL}을 스텁 주소로 바꿔 실제 포트(RANDOM_PORT)로 뜬
 * 게이트웨이에 HTTP로 요청한다. 하위 클래스가 같은 설정을 쓰므로 Spring 테스트 컨텍스트는 한 번만 만들어진다.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
abstract class GatewayTestBase {

	/** chat-service 스텁 (chat-stream·chat 라우트의 대상). */
	static final WireMockServer CHAT = new WireMockServer(wireMockConfig().dynamicPort());

	/** fmc-data 스텁 (fmc 라우트의 대상). */
	static final WireMockServer FMC = new WireMockServer(wireMockConfig().dynamicPort());

	/** fmc-live 스텁 (demo 라우트의 대상, W1-P3-06). */
	static final WireMockServer DEMO = new WireMockServer(wireMockConfig().dynamicPort());

	static {
		CHAT.start();
		FMC.start();
		DEMO.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> {
			CHAT.stop();
			FMC.stop();
			DEMO.stop();
		}));
	}

	@DynamicPropertySource
	static void upstreams(DynamicPropertyRegistry registry) {
		registry.add("CHAT_SERVICE_URL", CHAT::baseUrl);
		registry.add("FMC_DATA_URL", FMC::baseUrl);
		registry.add("FMC_LIVE_URL", DEMO::baseUrl);
		registry.add("LOG_FORMAT", () -> "ecs");
	}

	@Value("${local.server.port}")
	int port;

	WebTestClient client;

	@BeforeEach
	void resetStubsAndClient() {
		CHAT.resetAll();
		FMC.resetAll();
		DEMO.resetAll();
		client = WebTestClient.bindToServer()
				.baseUrl(baseUrl())
				.responseTimeout(Duration.ofSeconds(30))
				.build();
	}

	String baseUrl() {
		return "http://localhost:" + port;
	}

	/**
	 * 로그에 기대 문자열이 나타날 때까지 최대 3초 기다린다.
	 * 접근 로그는 응답이 끝난 뒤 서버 스레드의 doFinally에서 쓰이므로 클라이언트가 응답을 받은 순간엔 아직 없을 수 있다.
	 */
	static void awaitOutputContains(CapturedOutput output, String... needles) {
		long deadline = System.nanoTime() + Duration.ofSeconds(3).toNanos();
		while (System.nanoTime() < deadline) {
			String out = output.getOut();
			if (Arrays.stream(needles).allMatch(out::contains)) {
				return;
			}
			try {
				Thread.sleep(50);
			}
			catch (InterruptedException ex) {
				Thread.currentThread().interrupt();
				break;
			}
		}
		assertThat(output.getOut()).contains(needles);
	}

}
