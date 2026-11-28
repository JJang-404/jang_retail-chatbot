// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/main/java/com/retail/gateway/RequestIdWebFilter.java 복사 → 패키지 com.fmc.gateway (FMC W1-P4-02)
// ── 이 파일 한눈에 ──
// 게이트웨이에 들어오는 "모든" 요청에 추적용 번호(요청 ID, 헤더 이름 X-Request-Id)를 붙이는 필터다.
// 택배 송장번호처럼, 같은 번호가 브라우저 → 게이트웨이 → chat-service/fmc-data 로그에 모두 찍혀
// 문제가 생겼을 때 한 요청이 어디를 거쳤는지 번호 하나로 따라갈 수 있다.
// 필터(filter) = 요청이 목적지에 가기 전·후에 반드시 지나가는 검문소 같은 코드.
// 요청이 끝나면 "어떤 요청이 몇 ms 걸려 어떤 결과로 끝났는지" 접근 로그 한 줄도 남긴다.

// package(이 파일이 속한 폴더 이름표): com/fmc/gateway 폴더
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언): 겹치지 않는 무작위 번호(UUID)를 만드는 기능
import java.util.UUID;
// import: 문자열이 정해진 형식에 맞는지 검사하는 기능(정규식 — 글자 규칙을 적는 표기법)
import java.util.regex.Pattern;

// import: 로그(프로그램이 남기는 기록)를 쓰는 도구
import org.slf4j.Logger;
// import: 로그 도구를 만들어 주는 공장
import org.slf4j.LoggerFactory;
// import: MDC(로그 한 줄마다 자동으로 붙는 꼬리표 저장소) — 여기서는 requestId 꼬리표
import org.slf4j.MDC;
// import: Mono(나중에 끝나는 작업 하나를 나타내는 상자 — 비동기 처리의 기본 단위)
import reactor.core.publisher.Mono;

// import: Route(라우트 — application.yml 에 적은 길 안내 규칙 하나)
import org.springframework.cloud.gateway.route.Route;
// import: 게이트웨이가 요청에 붙여 두는 정보(예: 어느 라우트가 선택됐는지)를 꺼낼 때 쓰는 이름표 모음
import org.springframework.cloud.gateway.support.ServerWebExchangeUtils;
// import: 실행 순서 상수(가장 먼저/가장 나중)
import org.springframework.core.Ordered;
// import: 실행 순서를 지정하는 어노테이션
import org.springframework.core.annotation.Order;
// import: 서버가 받은 HTTP 요청(주소·헤더·본문)을 나타내는 객체
import org.springframework.http.server.reactive.ServerHttpRequest;
// import: "이 클래스를 부품으로 등록하라"는 어노테이션
import org.springframework.stereotype.Component;
// import: exchange(요청과 응답을 한 쌍으로 묶은 객체 — 한 번의 주고받기)
import org.springframework.web.server.ServerWebExchange;
// import: WebFilter(모든 요청이 지나가는 필터의 규격)
import org.springframework.web.server.WebFilter;
// import: 필터 사슬 — 내 다음 차례의 필터(또는 최종 목적지)로 요청을 넘기는 통로
import org.springframework.web.server.WebFilterChain;

/**
 * 전역 요청 ID 필터 (FMC 아키텍처 설계서 §2.2 "요청 ID", FC-02).
 *
 * <p>동작 순서
 * <ol>
 *   <li>들어온 요청에 {@code X-Request-Id}가 있고 형식이 안전하면 그 값을 그대로 쓴다(보존).
 *       없거나 비었거나 형식이 맞지 않으면 UUID를 새로 만든다.</li>
 *   <li>하위 서비스로 가는 요청 헤더를 그 값 하나로 덮어쓴다 → chat-service·fmc-data가 같은 ID를 받는다.</li>
 *   <li>응답 헤더에도 같은 값을 넣는다. 하위 서비스가 같은 헤더를 돌려줘도 커밋 직전에 한 값으로 맞춘다.</li>
 *   <li>값을 exchange 속성({@link #ATTR})·Reactor Context·MDC 키 {@code requestId}에 둔다.
 *       오류 처리기({@link GatewayErrorHandler})와 구조화 로그가 이 값을 읽는다.</li>
 *   <li>요청이 끝나면 접근 로그 한 줄(방법·경로·상태·지연·라우트 ID)을 남긴다.</li>
 * </ol>
 *
 * <p>왜 GlobalFilter가 아니라 WebFilter인가: Spring Cloud Gateway의 {@code GlobalFilter}는
 * <b>라우트가 매칭된 요청에만</b> 실행된다. 라우트가 없는 404, CORS 거부, actuator 요청에도
 * 같은 요청 ID를 붙이려면 WebFlux 최상단 {@code WebFilter}(가장 높은 우선순위)가 맞다.
 * WebFilter가 바꾼 요청 헤더는 게이트웨이의 NettyRoutingFilter가 그대로 하위 요청에 싣는다.
 */
// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 이 클래스를 서버 부품으로 자동 등록한다
@Component
// 여러 필터 중 이 필터를 "가장 먼저" 실행하라 — 그래야 이후 모든 처리·로그에 요청 ID가 이미 붙어 있다
@Order(Ordered.HIGHEST_PRECEDENCE)
// 클래스 선언: RequestIdWebFilter 는 WebFilter 규격을 따른다(implements = 그 규격대로 만든다는 약속)
public class RequestIdWebFilter implements WebFilter {

	/** 요청 ID 헤더 이름. */
	// 상수(바뀌지 않는 값) — 헤더(요청·응답에 붙는 이름:값 메모) 이름 "X-Request-Id"
	public static final String HEADER = "X-Request-Id";

	/** MDC·Reactor Context 키. 구조화 로그(ECS JSON)에 {@code "requestId"} 필드로 찍힌다. */
	// 상수: 로그에 찍힐 꼬리표 이름 "requestId"
	public static final String MDC_KEY = "requestId";

	/** exchange 속성 키. 오류 처리기가 응답 본문 {@code request_id}를 채울 때 읽는다. */
	// 상수: 요청 객체 안 보관함에 요청 ID를 넣어 둘 때 쓰는 이름(다른 코드와 겹치지 않게 클래스 이름을 앞에 붙임)
	public static final String ATTR = RequestIdWebFilter.class.getName() + ".requestId";

	/**
	 * 들어온 값을 보존할지 판단하는 형식. 로그 주입(줄바꿈 등)과 과도한 길이를 막기 위해
	 * 영문·숫자·{@code . _ : -} 만, 최대 128자를 허용한다. UUID·ULID·W3C trace id 모두 통과한다.
	 */
	// 안전한 요청 ID 규칙: 영문·숫자·점·밑줄·콜론·하이픈만, 1~128자 — 이상한 값이 로그를 오염시키지 못하게 막는다
	private static final Pattern SAFE_ID = Pattern.compile("[A-Za-z0-9._:-]{1,128}");

	// 접근 로그 전용 기록기 — 이름 "com.fmc.gateway.access" 로 기록해 다른 로그와 구분한다
	private static final Logger accessLog = LoggerFactory.getLogger("com.fmc.gateway.access");

	// @Override: WebFilter 규격에 정해진 동작(filter)을 여기서 실제로 구현한다는 표시
	@Override
	// 요청마다 한 번 실행되는 본체. exchange = 이번 요청·응답 한 쌍, chain = 다음 단계로 넘기는 통로
	public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
		// 처리 시간을 재기 위해 시작 시각을 기록한다(나노초 = 10억분의 1초 단위)
		long startNanos = System.nanoTime();

		// 1) 들어온 값 보존 또는 새로 생성
		// 들어온 요청 헤더에서 X-Request-Id 값을 꺼낸다(없으면 null = "값 없음")
		String incoming = exchange.getRequest().getHeaders().getFirst(HEADER);
		// 값이 있고 안전 규칙에 맞으면 → 그 값을 그대로 쓴다
		String requestId = (incoming != null && SAFE_ID.matcher(incoming).matches())
				// (조건이 참일 때) 들어온 값을 그대로 사용
				? incoming
				// (조건이 거짓일 때) 무작위 UUID(예: 3f2a…)를 새로 만들어 사용
				: UUID.randomUUID().toString();

		// 2) 하위 요청 헤더: 같은 값 하나로 덮어쓴다(여러 값·잘못된 값 제거)
		// 원래 요청을 복사해 고칠 준비를 한다(mutate = 수정본 만들기)
		ServerHttpRequest request = exchange.getRequest().mutate()
				// 수정본의 X-Request-Id 헤더를 확정된 요청 ID 하나로 덮어쓴다 → 하위 서비스가 이 값을 받는다
				.headers(h -> h.set(HEADER, requestId))
				// 수정본 완성
				.build();
		// 고친 요청을 끼운 새 exchange(요청·응답 한 쌍)를 만든다 — 이후 단계는 모두 이것을 쓴다
		ServerWebExchange mutated = exchange.mutate().request(request).build();

		// 4) 속성: mutate()된 exchange도 같은 속성 맵을 공유하므로 오류 처리기에서도 보인다
		// 요청 보관함에 요청 ID를 넣어 둔다 → 오류가 나면 GatewayErrorHandler 가 꺼내서 오류 JSON에 쓴다
		mutated.getAttributes().put(ATTR, requestId);

		// 3) 응답 헤더: 지금 넣고, 커밋 직전에 한 번 더 한 값으로 맞춘다
		// 브라우저로 돌아갈 응답 헤더에도 같은 요청 ID를 넣는다
		mutated.getResponse().getHeaders().set(HEADER, requestId);
		// 응답을 실제로 내보내기(커밋) 직전에 실행할 작업을 예약한다
		mutated.getResponse().beforeCommit(() -> {
			// 하위 서비스가 다른 값을 넣었더라도 마지막에 우리 요청 ID 하나로 다시 맞춘다
			mutated.getResponse().getHeaders().set(HEADER, requestId);
			// 예약 작업은 할 일이 끝났다는 뜻으로 "빈 결과"를 돌려준다
			return Mono.empty();
		}); // ← 커밋 직전 예약 작업 끝

		// 다음 단계(다른 필터 → 라우팅 → 하위 서비스 호출)로 수정된 요청을 넘기고, 그 결과를 돌려준다
		return chain.filter(mutated)
				// 5) 접근 로그 — MDC를 명시적으로 넣고 지워 스레드가 바뀌어도 requestId가 확실히 찍히게 한다
				// doFinally: 요청이 성공·실패·취소 어떻게 끝나든 마지막에 접근 로그를 한 줄 남긴다
				.doFinally(signal -> logAccess(mutated, requestId, startNanos))
				// 4) Reactor Context: context-propagation(spring.reactor.context-propagation=auto)이
				//    이 값을 각 연산자 실행 스레드의 MDC로 복원한다 → 게이트웨이 내부 로그에도 requestId
				// 비동기 처리 흐름 전체에 requestId 꼬리표를 실어 보낸다(어느 작업자가 처리해도 로그에 찍히게)
				.contextWrite(ctx -> ctx.put(MDC_KEY, requestId));
	} // ← filter 메서드 끝

	// 접근 로그 한 줄을 남기는 보조 동작(private = 이 클래스 안에서만 사용)
	private void logAccess(ServerWebExchange exchange, String requestId, long startNanos) {
		// 접근 로그 기록이 꺼져 있으면(로그 레벨 설정) 아무것도 하지 않는다
		if (!accessLog.isInfoEnabled()) {
			// 여기서 바로 끝낸다
			return;
		} // ← 꺼져 있을 때의 처리 끝
		// 이 요청에 어느 라우트(chat·fmc 등)가 선택됐는지 꺼낸다(라우트가 없던 요청이면 null)
		Route route = exchange.getAttribute(ServerWebExchangeUtils.GATEWAY_ROUTE_ATTR);
		// 응답 상태 코드(200, 404, 504 …)를 꺼낸다
		var status = exchange.getResponse().getStatusCode();
		// 걸린 시간 = (지금 - 시작) 나노초를 밀리초(1/1000초)로 바꾼 값
		long elapsedMs = (System.nanoTime() - startNanos) / 1_000_000;
		// 이 블록 동안만 로그 꼬리표 requestId 를 붙이고, 블록이 끝나면 자동으로 떼어낸다
		try (MDC.MDCCloseable ignored = MDC.putCloseable(MDC_KEY, requestId)) {
			// INFO(일반 정보) 등급으로 로그를 쓰기 시작한다
			accessLog.atInfo()
					// 로그 필드: HTTP 방식(GET·POST 등)
					.addKeyValue("http_method", exchange.getRequest().getMethod().name())
					// 로그 필드: 요청 경로(예: /api/chat/stream)
					.addKeyValue("url_path", exchange.getRequest().getPath().value())
					// 로그 필드: 응답 상태 코드(없으면 0)
					.addKeyValue("http_status", status != null ? status.value() : 0)
					// 로그 필드: 걸린 시간(ms)
					.addKeyValue("duration_ms", elapsedMs)
					// 로그 필드: 선택된 라우트 ID(없으면 "-")
					.addKeyValue("route_id", route != null ? route.getId() : "-")
					// 사람이 읽는 문장 형식: "방식 경로 -> 상태 (시간 ms, route=라우트)" — {} 자리에 아래 값이 차례로 들어간다
					.log("{} {} -> {} ({} ms, route={})",
							// 첫 번째 {}: HTTP 방식
							exchange.getRequest().getMethod().name(),
							// 두 번째 {}: 요청 경로
							exchange.getRequest().getPath().value(),
							// 세 번째 {}: 상태 코드
							status != null ? status.value() : 0,
							// 네 번째 {}: 걸린 시간
							elapsedMs,
							// 다섯 번째 {}: 라우트 ID
							route != null ? route.getId() : "-");
		} // ← 꼬리표 블록 끝(requestId 꼬리표 자동 제거)
	} // ← logAccess 메서드 끝

} // ← 클래스 끝
