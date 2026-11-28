// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/test/java/com/retail/gateway/SseStreamingTests.java 복사 → FMC로 고침 (W1-P4-02)
// ── 이 파일 한눈에 ──
// 이 파일은 "채팅 답변이 글자 덩어리(이벤트) 단위로 끊김 없이 실시간 전달되는가"를 확인하는 테스트입니다.
// 하위 서비스(chat-service) 대역이 이벤트 3개를 약 0.6초 간격으로 천천히 보내면, 게이트웨이가 모았다 한꺼번에 주지 않고
// 도착하는 즉시 사용자 쪽으로 넘기는지(버퍼링 없음) 도착 시각 차이로 확인합니다.
// 또한 응답 형식(text/event-stream), 압축 없음, 요청 ID(X-Request-Id) 유지도 함께 확인합니다.
// 사용자가 챗봇 답을 타자 치듯 보게 되는 핵심 기능(FR-13)이 게이트웨이 때문에 깨지지 않게 막는 안전장치입니다.
// 패키지 선언: 이 파일이 속한 폴더(묶음) 이름을 알려 줍니다.
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언) — 시간 길이(예: 20초)를 표현하는 도구
import java.time.Duration;
// import: 여러 값을 순서대로 담는 목록 도구
import java.util.List;
// import: 다른 작업 흐름(스레드)에서 바뀐 값을 안전하게 담아 두는 상자 도구
import java.util.concurrent.atomic.AtomicReference;

// import: 테스트에 사람이 읽기 쉬운 이름을 붙이는 표시(@DisplayName)
import org.junit.jupiter.api.DisplayName;
// import: 메서드가 테스트임을 알리는 표시(@Test)
import org.junit.jupiter.api.Test;

// import: 제네릭(<>로 담길 종류를 지정하는 문법) 타입을 런타임에도 알려 주는 도구
import org.springframework.core.ParameterizedTypeReference;
// import: HTTP 머리말(헤더) 묶음을 다루는 도구
import org.springframework.http.HttpHeaders;
// import: 응답 종류(JSON, 이벤트 스트림 등)를 나타내는 도구
import org.springframework.http.MediaType;
// import: SSE(서버가 실시간으로 조각 소식을 계속 보내 주는 방식) 이벤트 한 건을 표현하는 도구
import org.springframework.http.codec.ServerSentEvent;
// import: 서버로 요청을 보내는 웹 클라이언트(브라우저 역할을 하는 도구)
import org.springframework.web.reactive.function.client.WebClient;

// import static(클래스 이름을 생략하고 기능 이름만으로 쓰겠다는 선언) — 가짜 서버가 돌려줄 응답을 만드는 도구
import static com.github.tomakehurst.wiremock.client.WireMock.aResponse;
// import static: "값이 같음" 조건을 만드는 도구
import static com.github.tomakehurst.wiremock.client.WireMock.equalTo;
// import static: POST 요청에 대한 가짜 응답 규칙을 만드는 도구
import static com.github.tomakehurst.wiremock.client.WireMock.post;
// import static: "POST 요청이 이렇게 왔었는지" 확인 조건을 만드는 도구
import static com.github.tomakehurst.wiremock.client.WireMock.postRequestedFor;
// import static: 주소가 정확히 일치하는지 보는 조건 도구
import static com.github.tomakehurst.wiremock.client.WireMock.urlEqualTo;
// import static: assertThat(기대한 값과 실제 값이 같은지 확인, 다르면 테스트 실패) 도구
import static org.assertj.core.api.Assertions.assertThat;

/**
 * ③ SSE가 이벤트 단위로 흘러가는지(버퍼링 없음) — FMC 설계서 §2.2 SSE, FMC-F006-AC1.
 *
 * <p>스텁(chat-service 대역)이 같은 길이의 이벤트 3개를 WireMock "chunked dribble"로 시간차를 두고 보낸다
 * (본문을 3조각으로 나눠 약 600 ms 간격으로 흘림). 이벤트 길이를 맞췄으므로 조각 하나 = 이벤트 하나다.
 * 게이트웨이가 응답을 모았다가 한 번에 보내면 세 이벤트의 도착 시각이 거의 같아지고,
 * 이벤트 단위로 즉시 flush하면 도착 시각이 스텁의 송신 간격만큼 벌어진다.
 */
// 클래스 선언: 이 테스트 묶음의 이름. 공통 준비물(가짜 하위 서비스, 게이트웨이 기동)을 GatewayTestBase에서 물려받는다(extends = 상속).
class SseStreamingTests extends GatewayTestBase {

	/** 같은 바이트 길이의 SSE 이벤트(seq만 다름). 형식은 chat.yaml StreamEvent: event: 이름 / data: JSON 한 줄 / 빈 줄. */
	// 메서드 선언: 번호(seq)를 받아 이벤트 글자 한 덩어리를 만들어 돌려주는 도우미(private = 이 클래스 안에서만 사용, static = 객체 없이 호출 가능)
	private static String event(int seq) {
		// 이벤트 이름 줄, 데이터(JSON) 줄, 끝을 알리는 빈 줄을 이어 붙여 돌려준다(seq 숫자만 달라지고 길이는 같다)
		return "event: token\ndata: {\"seq\":" + seq + ",\"text\":\"t" + seq + "\"}\n\n";
	} // ← 이 메서드 끝

	// record(값을 담아 두기만 하는 간단한 자료 틀) 선언: 이벤트 한 건과 그것이 도착한 시각(시작 후 몇 밀리초)을 한 쌍으로 묶는다
	record Arrival(ServerSentEvent<String> event, long atMillis) {
	} // ← record 끝

	// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 아래 메서드가 실행할 테스트임을 알린다
	@Test
	// 어노테이션: 테스트 결과 화면에 보여 줄 한글 설명 이름
	@DisplayName("시간차를 둔 SSE 이벤트 3개가 순서대로, 각각 따로 도착한다")
	// 테스트 메서드 선언: 이벤트가 하나씩 따로 흘러오는지 확인하는 시나리오
	void streamsEventsOneByOne() {
		// 이벤트 1, 2, 3을 이어 붙여 가짜 하위 서비스가 보낼 전체 본문을 만든다
		String body = event(1) + event(2) + event(3);
		// 가짜 chat-service에 규칙을 등록한다: 아래 조건의 요청이 오면 아래 응답을 준다
		CHAT.stubFor(post(urlEqualTo("/api/chat/stream"))
				// 조건: POST 방식으로 /api/chat/stream 주소가 오면 → 이렇게 응답한다
				.willReturn(aResponse()
						// 응답 종류를 SSE(text/event-stream)로 지정
						.withHeader("Content-Type", "text/event-stream")
						// 중간 저장(캐시) 하지 말라는 머리말
						.withHeader("Cache-Control", "no-cache")
						// 응답 본문으로 위에서 만든 이벤트 3개를 사용
						.withBody(body)
						// 본문을 3조각으로 나눠 총 1800 ms에 걸쳐 천천히 흘려 보낸다(조각 사이 약 600 ms)
						.withChunkedDribbleDelay(3, 1800)));

		// 응답 머리말을 나중에 꺼내 볼 수 있게 담아 둘 빈 상자를 만든다
		AtomicReference<HttpHeaders> headers = new AtomicReference<>();
		// 요청을 보내기 직전의 시각을 기록한다(도착 시각 계산의 기준점)
		long start = System.nanoTime();

		// 게이트웨이에 실제 요청을 보내 받은 이벤트를 도착 시각과 함께 모은 목록을 만든다
		List<Arrival> arrivals = WebClient.create(baseUrl())
				// POST 방식 요청을 만든다
				.post().uri("/api/chat/stream")
				// 보내는 내용이 JSON이라고 알린다
				.contentType(MediaType.APPLICATION_JSON)
				// 받고 싶은 응답 형식이 이벤트 스트림이라고 알린다
				.accept(MediaType.TEXT_EVENT_STREAM)
				// 요청 ID 머리말(X-Request-Id)에 "req-sse-1"을 실어 보낸다(끝까지 유지되는지 보려는 표식)
				.header(RequestIdWebFilter.HEADER, "req-sse-1")
				// 요청 본문: 사용자가 보내는 채팅 메시지(JSON)
				.bodyValue("{\"message\":\"EQP-03 데이터가 안 들어와요\",\"mode\":\"operator\"}")
				// 요청을 보내고, 응답이 오면 머리말을 저장한 뒤 본문을 이벤트 흐름으로 읽는다
				.exchangeToFlux(response -> {
					// 응답 머리말을 위에서 만든 상자에 저장한다
					headers.set(response.headers().asHttpHeaders());
					// 본문을 SSE 이벤트가 하나씩 흘러나오는 흐름으로 바꿔 돌려준다
					return response.bodyToFlux(new ParameterizedTypeReference<ServerSentEvent<String>>() {
						// 빈 중괄호: 담길 종류(ServerSentEvent<String>)를 알려 주기 위한 형식적 구문이라 내용이 없다
					}); // ← 빈 틀 닫기 + bodyToFlux 호출 끝
				}) // ← 응답 처리 함수 끝
				// 이벤트가 하나 올 때마다 "그 이벤트 + 시작 후 경과 밀리초" 한 쌍으로 바꾼다
				.map(e -> new Arrival(e, (System.nanoTime() - start) / 1_000_000))
				// 흐름이 끝날 때까지 모두 모아 목록으로 만든다
				.collectList()
				// 결과가 완성될 때까지 최대 20초 기다린다
				.block(Duration.ofSeconds(20));

		// 순서·내용: 이벤트 3개가 seq 1→2→3 순서로, 내용 변경 없이
		// 받은 이벤트가 정확히 3개인지 확인한다
		assertThat(arrivals).hasSize(3);
		// 0, 1, 2번째 이벤트를 차례로 검사하는 반복문
		for (int i = 0; i < 3; i++) {
			// 이벤트 이름이 "token"인지 확인한다
			assertThat(arrivals.get(i).event().event()).isEqualTo("token");
			// 데이터 내용이 보낸 그대로(번호 i+1, 글자 t(i+1))인지 확인한다 — 게이트웨이가 내용을 바꾸지 않았다는 뜻
			assertThat(arrivals.get(i).event().data()).isEqualTo("{\"seq\":" + (i + 1) + ",\"text\":\"t" + (i + 1) + "\"}");
		} // ← 반복문 끝

		// 이벤트 단위 전달: 도착 간격이 스텁 송신 간격(약 600 ms)만큼 벌어져야 한다.
		// 한 번에 모아 보냈다면 간격이 수 ms 수준이다. 여유를 두고 200 ms 이상, 처음~끝 800 ms 이상으로 본다.
		// 첫 번째와 두 번째 이벤트 사이의 시간 간격(ms)을 계산한다
		long gap12 = arrivals.get(1).atMillis() - arrivals.get(0).atMillis();
		// 두 번째와 세 번째 이벤트 사이의 시간 간격(ms)을 계산한다
		long gap23 = arrivals.get(2).atMillis() - arrivals.get(1).atMillis();
		// 실제 도착 시각과 간격을 화면에 찍어 둔다(나중에 결과를 눈으로 확인하기 위한 기록)
		System.out.printf("SSE arrivals(ms): %d, %d, %d (gaps %d, %d)%n",
				// 위 출력의 앞 세 자리에 들어갈 값: 세 이벤트의 도착 시각
				arrivals.get(0).atMillis(), arrivals.get(1).atMillis(), arrivals.get(2).atMillis(), gap12, gap23);
		// 1→2 간격이 200 ms 이상인지 확인(한꺼번에 도착했다면 실패)
		assertThat(gap12).isGreaterThanOrEqualTo(200);
		// 2→3 간격이 200 ms 이상인지 확인
		assertThat(gap23).isGreaterThanOrEqualTo(200);
		// 첫 이벤트부터 마지막 이벤트까지 전체 간격이 800 ms 이상인지 확인
		assertThat(arrivals.get(2).atMillis() - arrivals.get(0).atMillis()).isGreaterThanOrEqualTo(800);

		// 헤더: SSE 형식 유지, 압축 없음, 요청 ID 유지
		// 응답 종류가 여전히 이벤트 스트림인지 확인한다(true여야 통과)
		assertThat(headers.get().getContentType().isCompatibleWith(MediaType.TEXT_EVENT_STREAM)).isTrue();
		// 응답이 압축되지 않았는지(Content-Encoding 머리말이 없는지) 확인한다 — 압축하면 이벤트가 모였다 늦게 나간다
		assertThat(headers.get().getFirst(HttpHeaders.CONTENT_ENCODING)).isNull();
		// 응답의 요청 ID가 보낸 값(req-sse-1) 그대로인지 확인한다
		assertThat(headers.get().getFirst(RequestIdWebFilter.HEADER)).isEqualTo("req-sse-1");
		// 가짜 chat-service가 해당 POST 요청을 정확히 1번 받았는지 확인한다
		CHAT.verify(1, postRequestedFor(urlEqualTo("/api/chat/stream"))
				// 그 요청에 X-Request-Id가 "req-sse-1" 그대로 실려 왔는지(하위 서비스까지 ID 전달)도 조건에 넣는다
				.withHeader(RequestIdWebFilter.HEADER, equalTo("req-sse-1")));
	} // ← 이 테스트 끝

} // ← 클래스 끝
