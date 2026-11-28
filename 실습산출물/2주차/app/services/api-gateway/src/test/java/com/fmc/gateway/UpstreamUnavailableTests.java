// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/UpstreamUnavailableTests.java 복사 → FMC로 고침 (W1-P4-02)
// ── 이 파일 한눈에 ──
// 하위 서비스(chat·fmc-data)가 아예 꺼져 있어 연결 자체가 거부되는 상황을 일부러 만든다.
// 이때 게이트웨이가 알아보기 어려운 내부 오류를 내보내지 않고,
// 상태 코드 503과 약속된 JSON 모양({code, message, request_id})으로 정리해 돌려주는지 확인한다.
// 화면(프런트엔드)이 "서비스 점검 중" 같은 안내를 일관되게 보여 주려면 이 약속이 지켜져야 한다.
// 다른 테스트와 달리 가짜 서버를 쓰지 않고 "아무도 듣지 않는 포트"를 하위 주소로 쓰므로 따로 분리했다.
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언) — 입출력 오류를 나타내는 예외(오류 종류)
import java.io.IOException;
// 네트워크 포트를 임시로 열어 보는 도구(서버 소켓)
import java.net.ServerSocket;
// 시간 길이(몇 초)를 표현하는 도구
import java.time.Duration;

// 테스트 도구: 테스트 이름표를 붙이는 기능
import org.junit.jupiter.api.DisplayName;
// 테스트 도구: "이 메서드는 테스트다"라고 표시하는 기능
import org.junit.jupiter.api.Test;

// 스프링 도구: 설정 값을 코드 변수에 주입하는 기능
import org.springframework.beans.factory.annotation.Value;
// 스프링 도구: 테스트할 때 애플리케이션 전체를 실제로 띄우는 기능
import org.springframework.boot.test.context.SpringBootTest;
// 스프링 도구: 테스트 중에만 설정 값을 동적으로 바꿔 넣는 기능(등록 창구)
import org.springframework.test.context.DynamicPropertyRegistry;
// 스프링 도구: 위 설정 값 변경을 선언하는 표시
import org.springframework.test.context.DynamicPropertySource;
// 스프링 도구: 테스트용 웹 요청 보내기·응답 검사 도구
import org.springframework.test.web.reactive.server.WebTestClient;

/**
 * ④-보강: 하위 서비스에 연결할 수 없을 때 503 JSON.
 * 하위 주소를 "방금 비운 로컬 포트"로 두어 연결 거부(ConnectException)를 만든다. 별도 컨텍스트가 필요해 따로 둔다.
 */
// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 게이트웨이를 임의의 빈 포트로 실제 실행해 테스트하라는 뜻
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
// 클래스(관련 테스트를 묶는 상자) 시작: 하위 서비스 연결 불가 상황 테스트 모음
class UpstreamUnavailableTests {

	// 테스트 시작 전에 설정 값을 바꿔 넣을 메서드라는 표시
	@DynamicPropertySource
	// 하위 서비스 주소를 "죽은 주소"로 바꿔 넣는 메서드(없는 서버를 가리키게 만든다)
	static void deadUpstreams(DynamicPropertyRegistry registry) throws IOException {
		// 사용 중이 아닌 포트 번호를 담을 변수
		int deadPort;
		// 포트를 잠깐 열어 번호를 얻고, 블록이 끝나면 자동으로 닫는다
		try (ServerSocket socket = new ServerSocket(0)) {
			// 운영체제가 골라준 빈 포트 번호를 기억한다
			deadPort = socket.getLocalPort(); // 열었다 닫은 포트 → 아무도 듣지 않음
		} // ← 여기서 포트가 닫혀 아무도 듣지 않는 상태가 된다
		// chat-service 주소를 죽은 포트로 설정 → 연결하면 거부된다
		registry.add("CHAT_SERVICE_URL", () -> "http://127.0.0.1:" + deadPort);
		// fmc-data 주소도 같은 죽은 포트로 설정
		registry.add("FMC_DATA_URL", () -> "http://127.0.0.1:" + deadPort);
	} // ← 이 메서드 끝

	// 실제로 뜬 게이트웨이의 포트 번호를 아래 변수에 넣어 달라는 표시
	@Value("${local.server.port}")
	// 게이트웨이가 열린 포트 번호
	int port;

	// 아래 메서드가 테스트임을 표시
	@Test
	// 테스트 결과 화면에 보일 설명: 연결 거부면 503과 약속된 JSON이 와야 한다
	@DisplayName("연결 거부 → 503 {code:UPSTREAM_UNAVAILABLE, message, request_id}")
	// 테스트 본문 시작: 연결 거부 시 503 JSON 확인
	void connectionRefusedReturns503Json() {
		// 게이트웨이 주소로 요청을 보낼 테스트용 클라이언트를 만든다(응답 대기 최대 10초)
		WebTestClient.bindToServer().baseUrl("http://localhost:" + port).responseTimeout(Duration.ofSeconds(10)).build()
				// GET 요청(조회)을 보낸다
				.get().uri("/api/fmc/equipment")
				// 요청 번호(X-Request-Id)를 "req-503-1"로 직접 붙여 보낸다
				.header(RequestIdWebFilter.HEADER, "req-503-1")
				// 요청을 실제로 보내고 응답을 받는다
				.exchange()
				// 상태 코드가 503(서비스 이용 불가)인지 확인, 다르면 테스트 실패
				.expectStatus().isEqualTo(503)
				// 응답 헤더의 요청 번호가 보낸 값과 같은지 확인(추적용)
				.expectHeader().valueEquals(RequestIdWebFilter.HEADER, "req-503-1")
				// 이제 응답 본문(JSON)을 검사한다
				.expectBody()
				// code 항목이 UPSTREAM_UNAVAILABLE(하위 서비스 이용 불가)인지 확인
				.jsonPath("$.code").isEqualTo("UPSTREAM_UNAVAILABLE")
				// message 항목(사람이 읽는 설명)이 비어 있지 않은지 확인
				.jsonPath("$.message").isNotEmpty()
				// request_id 항목이 보낸 요청 번호와 같은지 확인
				.jsonPath("$.request_id").isEqualTo("req-503-1");
	} // ← 이 테스트 끝

} // ← 클래스 끝
