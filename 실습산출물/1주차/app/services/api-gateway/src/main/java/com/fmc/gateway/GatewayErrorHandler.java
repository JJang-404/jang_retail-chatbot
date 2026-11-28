// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/main/java/com/retail/gateway/GatewayErrorHandler.java 복사 → 패키지 com.fmc.gateway (FMC W1-P4-02)
// ── 이 파일 한눈에 ──
// 게이트웨이 "자신"이 겪은 오류(하위 서비스가 늦음·꺼짐·응답이 깨짐, 없는 주소 등)를
// 화면이 이해할 수 있는 약속된 JSON 모양 {"code", "message", "request_id"} 으로 바꿔 돌려주는 오류 처리기다.
// 예: chat-service 가 제한 시간 안에 답하지 않으면 → HTTP 504 + {"code":"UPSTREAM_TIMEOUT", ...}
// 하위 서비스가 스스로 돌려준 오류 응답(4xx/5xx)은 여기 오지 않고 그대로 전달된다.
// request_id 에는 RequestIdWebFilter 가 붙인 요청 ID가 들어가, 오류를 로그에서 바로 찾을 수 있다.

// package(이 파일이 속한 폴더 이름표): com/fmc/gateway 폴더
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언): "상대 서버에 연결 실패" 오류 종류
import java.net.ConnectException;
// import: "서버 이름(주소)을 찾지 못함" 오류 종류
import java.net.UnknownHostException;
// import: 글자를 바이트로 바꿀 때 쓸 문자 규격(UTF-8 — 한글이 깨지지 않는 표준)
import java.nio.charset.StandardCharsets;
// import: 겹치지 않는 무작위 번호(UUID)를 만드는 기능
import java.util.UUID;
// import: "시간 초과" 오류 종류
import java.util.concurrent.TimeoutException;

// import: 로그(프로그램이 남기는 기록)를 쓰는 도구
import org.slf4j.Logger;
// import: 로그 도구를 만들어 주는 공장
import org.slf4j.LoggerFactory;
// import: MDC(로그 한 줄마다 자동으로 붙는 꼬리표 저장소)
import org.slf4j.MDC;
// import: Mono(나중에 끝나는 작업 하나를 나타내는 상자 — 비동기 처리의 기본 단위)
import reactor.core.publisher.Mono;

// import: 실행 순서를 지정하는 어노테이션
import org.springframework.core.annotation.Order;
// import: DataBuffer(네트워크로 내보낼 바이트 묶음)
import org.springframework.core.io.buffer.DataBuffer;
// import: HTTP 상태 코드 목록(200 OK, 404 NOT_FOUND, 504 GATEWAY_TIMEOUT …)
import org.springframework.http.HttpStatus;
// import: 상태 코드 숫자 하나를 나타내는 형식(목록에 없는 숫자도 담을 수 있음)
import org.springframework.http.HttpStatusCode;
// import: 본문 형식 이름(예: application/json)
import org.springframework.http.MediaType;
// import: "이 클래스를 부품으로 등록하라"는 어노테이션
import org.springframework.stereotype.Component;
// import: "상태 코드가 이미 정해진 오류"(예: 404, 504) 종류
import org.springframework.web.server.ResponseStatusException;
// import: exchange(요청과 응답을 한 쌍으로 묶은 객체 — 한 번의 주고받기)
import org.springframework.web.server.ServerWebExchange;
// import: WebExceptionHandler(오류 처리기의 규격)
import org.springframework.web.server.WebExceptionHandler;

/**
 * 게이트웨이가 직접 만드는 오류를 계약 형식 JSON으로 바꾼다 (FMC 설계서 §2.2 "오류 형식").
 *
 * <p>응답 본문은 chat.yaml·fmc-data.yaml의 {@code Error} 스키마와 같다:
 * {@code {"code": "...", "message": "...", "request_id": "..."}}
 *
 * <table>
 *   <caption>예외 → 상태·코드 매핑</caption>
 *   <tr><th>상황</th><th>예외(대표)</th><th>HTTP</th><th>code</th></tr>
 *   <tr><td>라우트 응답 타임아웃 초과</td><td>ResponseStatusException(504) ← TimeoutException</td><td>504</td><td>UPSTREAM_TIMEOUT</td></tr>
 *   <tr><td>하위 서비스 연결 실패(거부·연결 타임아웃·DNS)</td><td>ConnectException, ConnectTimeoutException, UnknownHostException</td><td>503</td><td>UPSTREAM_UNAVAILABLE</td></tr>
 *   <tr><td>연결 후 하위 응답이 깨짐(조기 종료 등)</td><td>그 밖의 IOException</td><td>502</td><td>UPSTREAM_ERROR</td></tr>
 *   <tr><td>매칭되는 라우트 없음</td><td>ResponseStatusException(404)</td><td>404</td><td>NOT_FOUND</td></tr>
 *   <tr><td>그 밖의 ResponseStatusException</td><td>-</td><td>원래 상태</td><td>상태 이름(예: METHOD_NOT_ALLOWED)</td></tr>
 *   <tr><td>예상 못 한 오류</td><td>-</td><td>500</td><td>INTERNAL</td></tr>
 * </table>
 *
 * <p>하위 서비스가 <b>스스로 돌려준</b> 4xx/5xx 응답은 예외가 아니므로 여기 오지 않고 그대로 중계된다.
 *
 * <p>순서: Spring Boot 기본 처리기({@code DefaultErrorWebExceptionHandler})는 {@code @Order(-1)}이다.
 * WebFlux는 {@code WebExceptionHandler} 빈을 순서대로 적용하므로
 * 이 처리기를 {@code -2}로 두어 먼저 처리한다.
 */
// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 이 클래스를 서버 부품으로 자동 등록한다
@Component
// 실행 순서 -2: Spring Boot 기본 오류 처리기(-1)보다 먼저 실행돼, 기본 모양 대신 우리 약속 모양으로 답한다
@Order(-2)
// 클래스 선언: GatewayErrorHandler 는 오류 처리기 규격(WebExceptionHandler)을 따른다
public class GatewayErrorHandler implements WebExceptionHandler {

	// 이 클래스 전용 로그 기록기
	private static final Logger log = LoggerFactory.getLogger(GatewayErrorHandler.class);

	// @Override: 오류 처리기 규격에 정해진 동작(handle)을 여기서 실제로 구현한다는 표시
	@Override
	// 오류가 날 때마다 불리는 본체. exchange = 이번 요청·응답 한 쌍, ex = 발생한 오류
	public Mono<Void> handle(ServerWebExchange exchange, Throwable ex) {
		// 스트림 중간(이미 헤더를 보낸 뒤) 오류는 본문을 바꿀 수 없다 → 연결을 닫도록 그대로 넘긴다
		// 응답이 이미 나가기 시작했는지(커밋됐는지) 확인한다 — 예: SSE 스트림이 흐르던 중 오류
		if (exchange.getResponse().isCommitted()) {
			// 이미 나간 응답은 고칠 수 없으므로 오류를 그대로 위로 넘긴다(연결이 끊긴다)
			return Mono.error(ex);
		} // ← 이미 나간 응답 처리 끝

		// RequestIdWebFilter 가 요청 보관함에 넣어 둔 요청 ID를 꺼낸다
		String requestId = exchange.getAttribute(RequestIdWebFilter.ATTR);
		// 혹시 요청 ID가 없다면(필터를 거치지 않은 특이한 경우)
		if (requestId == null) {
			// 새 무작위 ID를 만들어 오류 응답이 늘 request_id 를 갖게 한다
			requestId = UUID.randomUUID().toString();
		} // ← 요청 ID 보충 끝
		// 오류 종류를 판별해 HTTP 상태·오류 코드·안내 문구를 정한다(아래 classify 참고)
		GatewayError error = classify(ex);

		// 이 블록 동안만 로그 꼬리표 requestId 를 붙이고, 끝나면 자동으로 떼어낸다
		try (MDC.MDCCloseable ignored = MDC.putCloseable(RequestIdWebFilter.MDC_KEY, requestId)) {
			// 5xx(서버 쪽 문제)이면 → 경고(WARN) 등급으로 원인까지 자세히 남긴다
			if (error.status().is5xxServerError()) {
				// 경고 로그: 상태 숫자, 오류 코드, 요청 경로를 남긴다
				log.warn("gateway error {} {}: {} ({})", error.status().value(), error.code(),
						// 경고 로그 이어서: 요청 경로와 원래 오류 내용
						exchange.getRequest().getPath().value(), ex.toString());
			} // ← 5xx 처리 끝
			// 그 밖(4xx — 요청 쪽 문제, 예: 없는 주소)이면
			else {
				// 정보(INFO) 등급으로 간단히 남긴다
				log.info("gateway error {} {}: {}", error.status().value(), error.code(),
						// 정보 로그 이어서: 요청 경로
						exchange.getRequest().getPath().value());
			} // ← 4xx 처리 끝
		} // ← 꼬리표 블록 끝(requestId 꼬리표 자동 제거)

		// 약속된 JSON 문자열을 만들고 네트워크로 보낼 바이트(UTF-8)로 바꾼다
		byte[] body = toJson(error.code(), error.message(), requestId).getBytes(StandardCharsets.UTF_8);
		// 이번 요청의 응답 객체를 꺼낸다(var = 형식을 자바가 알아서 판단)
		var response = exchange.getResponse();
		// 응답 상태 코드를 설정한다(예: 504)
		response.setStatusCode(error.status());
		// 응답 본문이 JSON 이라고 알린다(Content-Type: application/json)
		response.getHeaders().setContentType(MediaType.APPLICATION_JSON);
		// 본문 길이(바이트 수)를 알린다
		response.getHeaders().setContentLength(body.length);
		// 응답 헤더에도 같은 요청 ID를 넣는다(브라우저 개발자 도구에서 확인 가능)
		response.getHeaders().set(RequestIdWebFilter.HEADER, requestId);
		// 바이트를 네트워크 전송용 묶음으로 감싼다
		DataBuffer buffer = response.bufferFactory().wrap(body);
		// 본문을 써서 응답을 내보낸다
		return response.writeWith(Mono.just(buffer));
	} // ← handle 메서드 끝

	/** 예외(와 원인 사슬)를 보고 HTTP 상태·오류 코드·메시지를 정한다. */
	// 오류 분류기: 오류를 보고 (상태, 코드, 문구) 세 가지를 정한다. static = 객체 없이 바로 쓸 수 있는 동작
	static GatewayError classify(Throwable ex) {
		// 1) 상태가 정해진 예외: 게이트웨이의 응답 타임아웃(504), 라우트 없음(404) 등
		// 오류가 "상태 코드가 이미 정해진 오류"이면 rse 라는 이름으로 꺼내 쓴다
		if (ex instanceof ResponseStatusException rse) {
			// 그 오류에 정해진 상태 코드를 꺼낸다
			HttpStatusCode status = rse.getStatusCode();
			// 504(응답 시간 초과)이면
			if (status.value() == 504) {
				// → 504 + UPSTREAM_TIMEOUT
				return new GatewayError(HttpStatus.GATEWAY_TIMEOUT, "UPSTREAM_TIMEOUT",
						// 사용자 안내 문구
						"하위 서비스 응답이 제한 시간을 넘었습니다.");
			} // ← 504 처리 끝
			// 404(맞는 라우트 없음)이면
			if (status.value() == 404) {
				// → 404 + NOT_FOUND + 안내 문구
				return new GatewayError(HttpStatus.NOT_FOUND, "NOT_FOUND", "요청한 경로에 해당하는 라우트가 없습니다.");
			} // ← 404 처리 끝
			// 503(하위 서비스 사용 불가)이면
			if (status.value() == 503) {
				// → 503 + UPSTREAM_UNAVAILABLE
				return new GatewayError(HttpStatus.SERVICE_UNAVAILABLE, "UPSTREAM_UNAVAILABLE",
						// 사용자 안내 문구
						"하위 서비스를 사용할 수 없습니다.");
			} // ← 503 처리 끝
			// 그 밖의 상태 숫자를 표준 이름으로 바꿔 본다(예: 405 → METHOD_NOT_ALLOWED, 모르는 숫자면 null)
			HttpStatus resolved = HttpStatus.resolve(status.value());
			// 오류 코드 = 표준 이름, 이름이 없으면 "HTTP_숫자"
			String code = resolved != null ? resolved.name() : "HTTP_" + status.value();
			// 안내 문구 = 오류에 적힌 이유, 없으면 오류 코드 그대로
			String message = rse.getReason() != null ? rse.getReason() : code;
			// 원래 상태 코드를 유지한 채 돌려준다
			return new GatewayError(status, code, message);
		} // ← "상태가 정해진 오류" 처리 끝

		// 2) 원인 사슬을 따라가며 타임아웃·연결 실패·입출력 오류를 구분한다
		// 오류는 "A 때문에 B, B 때문에 C"처럼 원인이 꼬리를 물고 있다 → 맨 바깥부터 한 겹씩 안쪽 원인으로 내려가며 확인한다
		for (Throwable t = ex; t != null; t = (t.getCause() == t ? null : t.getCause())) {
			// 이번 겹 오류의 종류 이름(전체 이름)을 꺼낸다
			String name = t.getClass().getName();
			// 시간 초과 계열(자바 기본 TimeoutException 또는 Netty 의 읽기 시간 초과)이면
			if (t instanceof TimeoutException || name.equals("io.netty.handler.timeout.ReadTimeoutException")) {
				// → 504 + UPSTREAM_TIMEOUT
				return new GatewayError(HttpStatus.GATEWAY_TIMEOUT, "UPSTREAM_TIMEOUT",
						// 사용자 안내 문구
						"하위 서비스 응답이 제한 시간을 넘었습니다.");
			} // ← 시간 초과 처리 끝
			// io.netty.channel.ConnectTimeoutException은 ConnectException의 하위 클래스다
			// 연결 실패(상대가 거부·연결 2초 초과) 또는 서버 이름을 못 찾음이면
			if (t instanceof ConnectException || t instanceof UnknownHostException) {
				// → 503 + UPSTREAM_UNAVAILABLE
				return new GatewayError(HttpStatus.SERVICE_UNAVAILABLE, "UPSTREAM_UNAVAILABLE",
						// 사용자 안내 문구
						"하위 서비스에 연결할 수 없습니다.");
			} // ← 연결 실패 처리 끝
		} // ← 첫 번째 원인 사슬 검사 끝
		// 위에서 못 정했으면 원인 사슬을 처음부터 다시 훑는다
		for (Throwable t = ex; t != null; t = (t.getCause() == t ? null : t.getCause())) {
			// 입출력 오류(연결은 됐는데 응답이 중간에 끊기는 등)이면
			if (t instanceof java.io.IOException) {
				// → 502 + UPSTREAM_ERROR
				return new GatewayError(HttpStatus.BAD_GATEWAY, "UPSTREAM_ERROR",
						// 사용자 안내 문구
						"하위 서비스 응답을 중계하지 못했습니다.");
			} // ← 입출력 오류 처리 끝
		} // ← 두 번째 원인 사슬 검사 끝
		// 어느 경우에도 해당하지 않으면 → 500 + INTERNAL(게이트웨이 내부 오류)
		return new GatewayError(HttpStatus.INTERNAL_SERVER_ERROR, "INTERNAL", "게이트웨이 내부 오류입니다.");
	} // ← classify 메서드 끝

	/** 외부 JSON 라이브러리 없이 고정 3필드 객체를 만든다(값은 JSON 문자열 규칙으로 이스케이프). */
	// 세 값을 받아 {"code":"…","message":"…","request_id":"…"} 모양 글자를 만든다
	static String toJson(String code, String message, String requestId) {
		// 앞부분: {"code":"(코드)","message":"(문구) — 각 값은 escape 로 특수문자를 안전하게 바꿔 넣는다
		return "{\"code\":\"" + escape(code) + "\",\"message\":\"" + escape(message)
				// 뒷부분: ","request_id":"(요청 ID)"}
				+ "\",\"request_id\":\"" + escape(requestId) + "\"}";
	} // ← toJson 메서드 끝

	// 이스케이프(특수문자 바꾸기): 따옴표·줄바꿈 같은 글자가 JSON 모양을 깨뜨리지 않게 안전한 표기로 바꾼다
	private static String escape(String s) {
		// 결과 글자를 차곡차곡 붙여 나갈 작업대(원래 길이 + 여유 8칸으로 준비)
		StringBuilder sb = new StringBuilder(s.length() + 8);
		// 입력 글자를 한 글자(c)씩 차례로 본다
		for (char c : s.toCharArray()) {
			// 글자 c 가 무엇인지에 따라 나눠 처리한다
			switch (c) {
				// 큰따옴표(") → \" 로 바꿔 붙인다
				case '"' -> sb.append("\\\"");
				// 역슬래시(\) → \\ 로 바꿔 붙인다
				case '\\' -> sb.append("\\\\");
				// 줄바꿈 → \n 두 글자로 바꿔 붙인다
				case '\n' -> sb.append("\\n");
				// 커서 맨앞 이동(캐리지 리턴) → \r
				case '\r' -> sb.append("\\r");
				// 탭 → \t
				case '\t' -> sb.append("\\t");
				// 그 밖의 글자는
				default -> {
					// 눈에 안 보이는 제어 문자(코드 값 0x20 미만)이면
					if (c < 0x20) {
						// \u0001 같은 16진수 표기로 바꿔 붙인다
						sb.append(String.format("\\u%04x", (int) c));
					} // ← 제어 문자 처리 끝
					// 보통 글자(한글 포함)이면
					else {
						// 그대로 붙인다
						sb.append(c);
					} // ← 보통 글자 처리 끝
				} // ← 그 밖의 글자 처리 끝
			} // ← 글자 종류별 처리(switch) 끝
		} // ← 한 글자씩 보기 끝
		// 완성된 안전한 글자를 돌려준다
		return sb.toString();
	} // ← escape 메서드 끝

	/** 분류 결과. */
	// record(값 몇 개를 묶어 담는 간단한 상자): 상태 코드·오류 코드·안내 문구 세 칸짜리 분류 결과
	record GatewayError(HttpStatusCode status, String code, String message) {
	} // ← 분류 결과 상자 끝

} // ← 클래스 끝
