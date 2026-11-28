// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/GatewayErrorHandlerTest.java 복사 → FMC로 고침 (W1-P4-02)
// ── 이 파일 한눈에 ──
// 이 파일은 게이트웨이의 "오류 분류표"가 문서에 적힌 대로인지 확인하는 빠른 단위 테스트입니다.
// 예외(문제 상황)별로 어떤 HTTP 상태와 오류 코드로 바뀌는지 확인합니다: 시간 초과 504, 연결 실패 503, 그 밖의 통신 오류 502, 경로 없음 404, 예상 못한 오류 500.
// 오류 JSON 본문이 code, message, request_id 3개 항목으로 만들어지고 따옴표·줄바꿈이 깨지지 않게 처리되는지도 봅니다.
// 서버를 띄우지 않고 분류 규칙만 직접 호출하므로 매우 빠르게 끝납니다.
// 사용자와 화면 개발자에게 약속한 오류 응답 규칙이 코드 수정 중에 조용히 바뀌는 일을 막아 줍니다.
// 패키지 선언: 이 파일이 속한 폴더(묶음) 이름을 알려 줍니다.
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언) — 입출력(통신 포함) 중 생기는 오류 종류
import java.io.IOException;
// import: 연결을 맺지 못했을 때 생기는 오류 종류
import java.net.ConnectException;
// import: 정해진 시간 안에 끝나지 않았을 때 생기는 오류 종류
import java.util.concurrent.TimeoutException;

// import: 테스트에 사람이 읽기 쉬운 이름을 붙이는 표시(@DisplayName)
import org.junit.jupiter.api.DisplayName;
// import: 메서드가 테스트임을 알리는 표시(@Test)
import org.junit.jupiter.api.Test;

// import: HTTP 상태 코드(404, 504 등)를 이름으로 다루는 도구
import org.springframework.http.HttpStatus;
// import: "이 상태 코드로 응답하라"는 뜻을 담은 예외(문제 상황) 종류
import org.springframework.web.server.ResponseStatusException;

// import static(클래스 이름을 생략하고 기능 이름만으로 쓰겠다는 선언) — assertThat(기대한 값과 실제 값이 같은지 확인, 다르면 테스트 실패) 도구
import static org.assertj.core.api.Assertions.assertThat;

/**
 * 오류 분류 단위 테스트 — 예외 → (HTTP 상태, code) 표가 문서(GatewayErrorHandler javadoc)와 같은지.
 * Spring 컨텍스트 없이 빠르게 돈다.
 */
// 클래스 선언: 이 테스트 묶음의 이름. 다른 테스트와 달리 공통 준비물을 물려받지 않아 게이트웨이를 띄우지 않는다.
class GatewayErrorHandlerTest {

	// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 아래 메서드가 실행할 테스트임을 알린다
	@Test
	// 어노테이션: 테스트 결과 화면에 보여 줄 한글 설명 이름
	@DisplayName("게이트웨이 응답 타임아웃(ResponseStatusException 504 ← TimeoutException) → 504 UPSTREAM_TIMEOUT")
	// 테스트 메서드 선언: 시간 초과 상황이 504 / UPSTREAM_TIMEOUT으로 분류되는지 확인
	void timeout() {
		// "504 상태 + 시간 초과가 원인"인 문제 상황을 하나 만든다(게이트웨이가 응답을 너무 오래 기다렸을 때 실제로 생기는 모양)
		var e = new ResponseStatusException(HttpStatus.GATEWAY_TIMEOUT, "Response took longer than timeout",
				// 원인(cause)으로 시간 초과 오류를 붙인다
				new TimeoutException());
		// 분류 결과의 HTTP 상태 번호가 504인지 확인한다
		assertThat(GatewayErrorHandler.classify(e).status().value()).isEqualTo(504);
		// 분류 결과의 오류 코드가 "UPSTREAM_TIMEOUT"인지 확인한다
		assertThat(GatewayErrorHandler.classify(e).code()).isEqualTo("UPSTREAM_TIMEOUT");
		// 상태 정보 없이 시간 초과 오류만 단독으로 와도 같은 코드로 분류되는지 확인한다
		assertThat(GatewayErrorHandler.classify(new TimeoutException()).code()).isEqualTo("UPSTREAM_TIMEOUT");
	} // ← 이 테스트 끝

	// 어노테이션: 아래 메서드가 실행할 테스트임을 알린다
	@Test
	// 어노테이션: 테스트 결과 화면에 보여 줄 한글 설명 이름
	@DisplayName("연결 실패(ConnectException, Netty ConnectTimeoutException) → 503 UPSTREAM_UNAVAILABLE")
	// 테스트 메서드 선언: 하위 서비스에 연결하지 못한 상황이 503 / UPSTREAM_UNAVAILABLE로 분류되는지 확인
	void connectFailure() {
		// 연결 거부(refused) 오류의 분류 결과 상태 번호가 503인지 확인한다
		assertThat(GatewayErrorHandler.classify(new ConnectException("refused")).status().value()).isEqualTo(503);
		// 통신 도구(Netty)가 내는 "연결 시간 초과" 오류를 하나 만든다(연결 오류의 한 종류)
		var nettyConnectTimeout = new io.netty.channel.ConnectTimeoutException("connection timed out after 2000 ms");
		// 그 오류를 다른 오류로 한 번 감싸도(원인 사슬 속에 있어도) 분류가 찾아내는지, 오류 코드 확인을 시작한다
		assertThat(GatewayErrorHandler.classify(new RuntimeException(nettyConnectTimeout)).code())
				// 오류 코드가 "UPSTREAM_UNAVAILABLE"이어야 한다
				.isEqualTo("UPSTREAM_UNAVAILABLE");
	} // ← 이 테스트 끝

	// 어노테이션: 아래 메서드가 실행할 테스트임을 알린다
	@Test
	// 어노테이션: 테스트 결과 화면에 보여 줄 한글 설명 이름
	@DisplayName("그 밖의 입출력 오류 → 502 UPSTREAM_ERROR, 라우트 없음 → 404 NOT_FOUND, 나머지 → 500 INTERNAL")
	// 테스트 메서드 선언: 나머지 세 종류(통신 오류, 경로 없음, 예상 못 한 오류)의 분류를 확인
	void others() {
		// 통신 도중 연결이 일찍 닫힌 오류의 분류 결과 상태 번호 확인을 시작한다
		assertThat(GatewayErrorHandler.classify(new IOException("Connection prematurely closed")).status().value())
				// 상태 번호가 502(하위 서비스 응답 깨짐)여야 한다
				.isEqualTo(502);
		// "404 경로 없음" 상태 예외의 분류 결과 오류 코드 확인을 시작한다
		assertThat(GatewayErrorHandler.classify(new ResponseStatusException(HttpStatus.NOT_FOUND)).code())
				// 오류 코드가 "NOT_FOUND"여야 한다
				.isEqualTo("NOT_FOUND");
		// 어디에도 해당하지 않는 예상 못 한 오류(IllegalStateException)의 오류 코드가 "INTERNAL"(내부 오류)인지 확인한다
		assertThat(GatewayErrorHandler.classify(new IllegalStateException()).code()).isEqualTo("INTERNAL");
	} // ← 이 테스트 끝

	// 어노테이션: 아래 메서드가 실행할 테스트임을 알린다
	@Test
	// 어노테이션: 테스트 결과 화면에 보여 줄 한글 설명 이름
	@DisplayName("JSON 본문은 {code, message, request_id} 3필드이며 특수문자를 이스케이프한다")
	// 테스트 메서드 선언: 오류 JSON 글자가 정확한 모양으로 만들어지는지 확인
	void json() {
		// 메시지에 따옴표(")와 줄바꿈이 들어 있어도 JSON 글자를 만들 수 있는지, 만들어진 결과 확인을 시작한다
		assertThat(GatewayErrorHandler.toJson("X", "a\"b\nc", "rid"))
				// 기대 결과: 따옴표는 \" 로, 줄바꿈은 \n 글자로 바뀌어 세 항목이 정해진 순서로 들어간 JSON 글자
				.isEqualTo("{\"code\":\"X\",\"message\":\"a\\\"b\\nc\",\"request_id\":\"rid\"}");
	} // ← 이 테스트 끝

} // ← 클래스 끝
