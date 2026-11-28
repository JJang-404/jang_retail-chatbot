// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/RequestIdTests.java 복사 → FMC로 고침 (W1-P4-02)
// ── 이 파일 한눈에 ──
// 모든 요청에 붙는 추적 번호(X-Request-Id 헤더)가 제대로 만들어지고 전달되는지 확인하는 테스트입니다.
// 번호가 없으면 게이트웨이가 새로 만들고(UUID), 있고 안전하면 그대로 보존해야 합니다.
// 같은 번호가 하위 서비스로 가는 요청, 사용자에게 돌아가는 응답, 서버 로그에 모두 한 개씩만 실려야 합니다.
// 공백·긴 글자처럼 위험한 번호는 버리고 새 번호로 바꿔야 합니다.
// 문제가 생겼을 때 한 요청의 흐름을 로그에서 끝까지 따라가려면 이 번호가 꼭 필요합니다(FMC 설계서 §2.2 요청 ID).

// package(이 파일이 속한 폴더 묶음 이름)
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언): 값 여러 개를 담는 목록 형식
import java.util.List;
// import: 겹치지 않는 고유한 번호(UUID)를 다루는 기능
import java.util.UUID;

// import: 가짜 서버가 실제로 받은 요청 한 건의 기록 형식
import com.github.tomakehurst.wiremock.verification.LoggedRequest;
// import: 테스트에 읽기 좋은 이름을 붙이는 안내표
import org.junit.jupiter.api.DisplayName;
// import: 이 메서드가 테스트라는 표시
import org.junit.jupiter.api.Test;
// import: 테스트에 추가 기능(여기서는 로그 가로채기)을 붙이는 안내표
import org.junit.jupiter.api.extension.ExtendWith;

// import: 화면(콘솔)에 찍힌 로그를 담아 두는 그릇
import org.springframework.boot.test.system.CapturedOutput;
// import: 로그를 가로채 저장해 주는 테스트 확장 기능
import org.springframework.boot.test.system.OutputCaptureExtension;

// import(정적 import — 클래스 이름 없이 바로 쓰겠다는 선언): 가짜 서버의 응답을 만드는 기능
import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
// import: GET(조회) 방식 요청 조건
import static com.github.tomakehurst.wiremock.client.WireMock.get;
// import: GET 요청이 왔었는지 찾을 때 쓰는 조건
import static com.github.tomakehurst.wiremock.client.WireMock.getRequestedFor;
// import: 쿼리를 뺀 경로만 같은지 보는 조건
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
// import: assertThat(기대한 값과 실제 값을 비교하는 확인 기능, 다르면 테스트 실패)
import static org.assertj.core.api.Assertions.assertThat;

/**
 * ② X-Request-Id 생성·전파·유지 (FMC 설계서 §2.2 요청 ID, FC-02).
 */
// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 이 클래스의 테스트에서 화면 로그를 가로채 확인할 수 있게 한다
@ExtendWith(OutputCaptureExtension.class)
// 공통 준비 작업대(GatewayTestBase)를 물려받아 가짜 하위 서비스와 요청 도구를 쓰는 테스트 클래스
class RequestIdTests extends GatewayTestBase {

	// 도우미 메서드: 카탈로그 주소로 요청을 보내고 응답에 실린 추적 번호를 돌려준다(incoming이 null이면 번호 없이 보냄)
	private String responseRequestId(String incoming) {
		// 요청을 만드는 중간 단계 객체(spec)를 준비한다
		var spec = client.get().uri("/api/fmc/equipment");
		// 보낼 번호가 주어졌다면
		if (incoming != null) {
			// 요청 헤더에 그 번호를 추가한다
			spec = spec.header(RequestIdWebFilter.HEADER, incoming);
		} // ← 이 if 끝
		// 요청을 실제로 보내고 결과를 받는다
		return spec.exchange()
				// 응답 상태가 200(정상)인지 확인한다
				.expectStatus().isOk()
				// 응답을 글자(String) 형태의 결과 묶음으로 꺼낸다
				.returnResult(String.class)
				// 그 결과에서 응답 헤더들을 가져온다
				.getResponseHeaders()
				// 헤더 중 추적 번호(X-Request-Id) 값을 하나 꺼내 돌려준다
				.getFirst(RequestIdWebFilter.HEADER);
	} // ← 이 메서드 끝

	// 도우미 메서드: 하위 서비스(가짜 카탈로그 서버)가 받은 요청에 실려 있던 추적 번호를 돌려준다
	private String downstreamRequestId() {
		// 가짜 카탈로그 서버가 받은 해당 경로 요청 기록들을 모두 찾아 목록에 담는다
		List<LoggedRequest> requests = FMC.findAll(getRequestedFor(urlPathEqualTo("/api/fmc/equipment")));
		// 받은 요청이 정확히 1건인지 확인한다
		assertThat(requests).hasSize(1);
		// 하위 요청에 헤더가 정확히 하나만 실려야 한다
		// 그 요청의 추적 번호 헤더 값이 딱 1개만 있는지 확인한다
		assertThat(requests.get(0).header(RequestIdWebFilter.HEADER).values()).hasSize(1);
		// 그 추적 번호 값을 돌려준다
		return requests.get(0).getHeader(RequestIdWebFilter.HEADER);
	} // ← 이 메서드 끝

	// 도우미 메서드: 가짜 카탈로그 서버가 상품 목록 요청에 빈 목록([])으로 답하도록 설정한다
	private void stubCatalog() {
		// 이 경로로 GET 요청이 오면
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment"))
				// JSON 형식 헤더와 빈 목록 [] 본문으로 답한다
				.willReturn(aResponse().withHeader("Content-Type", "application/json").withBody("[]")));
	} // ← 이 메서드 끝

	// 어노테이션: 이 메서드가 테스트 하나라는 표시
	@Test
	// 테스트 결과 화면에 보일 이름
	@DisplayName("헤더가 없으면 UUID를 만들어 하위 요청·응답에 같은 값을 싣는다")
	// 번호 없이 요청하면 게이트웨이가 새 번호를 만들어 모든 곳에 같은 값을 싣는지 확인하는 테스트 메서드
	void generatesWhenMissing(CapturedOutput output) {
		// 가짜 카탈로그 서버가 정상 응답하도록 준비한다
		stubCatalog();

		// 추적 번호 없이 요청을 보내고, 응답에 실려 온 번호를 받아 둔다
		String responseId = responseRequestId(null);

		// 응답 번호가 비어 있지 않은지 확인한다
		assertThat(responseId).isNotBlank();
		// 번호를 UUID로 해석했다가 다시 글자로 바꿔도 같으면 올바른 UUID 형식이다
		assertThat(UUID.fromString(responseId).toString()).isEqualTo(responseId); // UUID 형식
		// 하위 서비스가 받은 번호가 응답 번호와 같은지 확인한다
		assertThat(downstreamRequestId()).isEqualTo(responseId);
		// 구조화(JSON) 접근 로그에 같은 requestId 필드
		// 로그에 "requestId":"번호" 모양의 글자가 찍힐 때까지 기다려 확인한다
		awaitOutputContains(output, "\"requestId\":\"" + responseId + "\"");
	} // ← 이 테스트 끝

	// 어노테이션: 테스트 하나라는 표시
	@Test
	// 테스트 결과 화면에 보일 이름
	@DisplayName("들어온 값은 그대로 보존해 하위 요청·응답·로그에 쓴다")
	// 안전한 번호를 보내면 바꾸지 않고 그대로 쓰는지 확인하는 테스트 메서드
	void preservesIncoming(CapturedOutput output) {
		// 가짜 카탈로그 서버가 정상 응답하도록 준비한다
		stubCatalog();
		// 직접 정한 추적 번호를 준비한다
		String incoming = "req-test-0001";

		// 이 번호로 요청했을 때 응답 번호가 똑같은지 확인한다
		assertThat(responseRequestId(incoming)).isEqualTo(incoming);
		// 하위 서비스가 받은 번호도 똑같은지 확인한다
		assertThat(downstreamRequestId()).isEqualTo(incoming);
		// 로그에도 같은 번호가 찍힐 때까지 기다려 확인한다
		awaitOutputContains(output, "\"requestId\":\"" + incoming + "\"");
	} // ← 이 테스트 끝

	// 어노테이션: 테스트 하나라는 표시
	@Test
	// 테스트 결과 화면에 보일 이름
	@DisplayName("하위 서비스가 같은 헤더를 돌려줘도 응답에는 값 하나만 남는다")
	// 하위 서비스가 번호 헤더를 또 붙여 보내도 최종 응답에는 하나만 남는지 확인하는 테스트 메서드
	void singleResponseHeaderEvenIfUpstreamEchoes() {
		// 가짜 카탈로그 서버가 이 경로 요청에 답하도록 등록한다
		FMC.stubFor(get(urlPathEqualTo("/api/fmc/equipment"))
				// 답변: JSON 형식 헤더를 붙이고
				.willReturn(aResponse().withHeader("Content-Type", "application/json")
						// 추적 번호 헤더도 직접 붙이고(번호를 되돌려 보내는 서비스 흉내), 빈 목록 본문으로 답한다
						.withHeader(RequestIdWebFilter.HEADER, "req-echo-1").withBody("[]")));

		// 번호 헤더 값들을 담을 목록: 게이트웨이에 요청을 보내기 시작한다
		List<String> values = client.get().uri("/api/fmc/equipment")
				// 추적 번호를 req-echo-1로 지정해 보낸다
				.header(RequestIdWebFilter.HEADER, "req-echo-1")
				// 요청을 실제로 보낸다
				.exchange()
				// 응답 상태가 200(정상)인지 확인한다
				.expectStatus().isOk()
				// 응답을 글자(String) 형태의 결과 묶음으로 꺼낸다
				.returnResult(String.class)
				// 응답 헤더들을 가져온다
				.getResponseHeaders()
				// 추적 번호 헤더에 실린 값 전부를 목록으로 가져온다
				.get(RequestIdWebFilter.HEADER);

		// 값이 정확히 "req-echo-1" 하나뿐인지 확인한다(중복 없음)
		assertThat(values).containsExactly("req-echo-1");
	} // ← 이 테스트 끝

	// 어노테이션: 테스트 하나라는 표시
	@Test
	// 테스트 결과 화면에 보일 이름
	@DisplayName("안전하지 않은 값(공백·제어문자·128자 초과)은 버리고 새 UUID로 바꾼다")
	// 위험한 번호를 보내면 버리고 새 UUID로 바꾸는지 확인하는 테스트 메서드
	void replacesUnsafeIncoming() {
		// 가짜 카탈로그 서버가 정상 응답하도록 준비한다
		stubCatalog();

		// 공백이 들어간 번호로 요청하고 응답 번호를 받아 둔다
		String responseId = responseRequestId("bad value with spaces");

		// 응답 번호가 보낸 위험한 번호와 달라졌는지 확인한다(버려졌다는 뜻)
		assertThat(responseId).isNotEqualTo("bad value with spaces");
		// 새 번호가 올바른 UUID 형식인지 확인한다
		assertThat(UUID.fromString(responseId).toString()).isEqualTo(responseId);
		// 하위 서비스가 받은 번호도 새 번호와 같은지 확인한다
		assertThat(downstreamRequestId()).isEqualTo(responseId);

		// 가짜 서버의 요청 기록을 비운다(다음 확인에서 1건만 남도록)
		FMC.resetRequests();
		// 129글자짜리 너무 긴 번호를 만든다(허용 한도는 128자)
		String tooLong = "a".repeat(129);
		// 그 번호로 요청하고 응답 번호를 받아 둔다
		String replaced = responseRequestId(tooLong);
		// 응답 번호가 너무 긴 번호와 달라졌는지 확인한다
		assertThat(replaced).isNotEqualTo(tooLong);
		// 하위 서비스가 받은 번호가 새로 바뀐 번호와 같은지 확인한다
		assertThat(downstreamRequestId()).isEqualTo(replaced);
	} // ← 이 테스트 끝

} // ← 클래스 끝
