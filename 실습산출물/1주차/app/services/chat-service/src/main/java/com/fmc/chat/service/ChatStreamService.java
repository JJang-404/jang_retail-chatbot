package com.fmc.chat.service;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClientRequestException;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import com.fmc.chat.config.ChatProperties;
import com.fmc.chat.support.RequestIds;
import com.fmc.chat.web.dto.Dtos.AgentRequest;
import com.fmc.chat.web.dto.Dtos.ChatRequest;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.core.publisher.Sinks;
import reactor.core.scheduler.Schedulers;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/**
 * {@code POST /api/chat/stream} 의 중계 로직 (FMC FC-03, FMC-F006-AC1 이벤트 5종).
 *
 * <p>출처(J-6): 리테일 {@code com.retail.chat.service.ChatStreamService} 복사 후 FMC 로 수정 —
 * 호출 대상 fmc-agent, 문구 옵션 삭제, done.sql 저장, 한 턴 전체 한도(turn-timeout) 추가.
 * done 의 FMC 추가 필드(refusal·sql·clarify.options·simulated)는 손대지 않고 그대로 중계한다.
 *
 * <h2>단계</h2>
 * <ol>
 *   <li><b>턴 시작</b>(boundedElastic): 대화 확인·생성, 이전 이력 20개 조회, 사용자 메시지 마스킹 저장 — {@link ChatStore#startTurn}</li>
 *   <li><b>fmc-agent 호출</b>: {@code POST /v1/agent/stream} + X-Request-Id</li>
 *   <li><b>중계</b>: 받은 이벤트(agent·token·citation·error)를 event 이름·data 문자열 그대로 즉시 내보낸다.
 *       중계하면서 token 의 text 를 이어 붙이고, citation data 를 모으고, 첫 token 시각(TTFT)을 잰다.</li>
 *   <li><b>done</b>: 답변 메시지를 저장(boundedElastic)한 뒤, done data 에 {@code conversation_id}·{@code message_id}만
 *       덧붙여 내보낸다(계약 DoneEvent). 나머지 필드(route·needs_review·refusal·sql·clarify·simulated·latency_ms)는 그대로.</li>
 *   <li><b>종료 조건</b>: done 또는 error 를 내보내면 끝. 이벤트 사이 무응답이 {@code chat.agent.idle-timeout}(60초)을 넘거나
 *       한 턴이 {@code chat.agent.turn-timeout}(170초)을 넘으면 {@code UPSTREAM_TIMEOUT}, 연결 실패·비정상 응답·done 없이 끊기면
 *       {@code UPSTREAM_ERROR} — {@code error} 이벤트({@code type, code, message, request_id})를 보내고 끝.</li>
 *   <li><b>keep-alive</b>: 스트림이 열려 있는 동안 {@code chat.stream.keep-alive}(15초)마다 {@code : keep-alive} 주석 줄.</li>
 *   <li><b>제목 요약</b>: 제목이 없는 대화의 첫 답변 저장 후 {@link TitleService}에 비동기로 맡긴다(실패해도 스트림과 무관).</li>
 *   <li><b>클라이언트 끊김</b>(W1-P3-06 I, W1-P4-E2E F-5): 브라우저가 스트림 중간에 떠나도 상류(fmc-agent)는 done·error·한도까지
 *       계속 읽어 답변을 저장한다 — 대화 이력에 user 만 남고 assistant 가 빠지는 일을 막는다. 상류 구독을 클라이언트 구독과 분리했다
 *       ({@link #detachFromClient}). 오래 붙잡히지 않는 것은 위 한 턴 한도(170초)가 보장한다.</li>
 * </ol>
 *
 * <p>TTFT·total 은 chat-service 가 요청을 받은 시점부터 잰 값으로 저장한다(fmc-agent의 latency_ms 는 done data 에 그대로 남는다).
 */
@Service
public class ChatStreamService {

	private static final Logger log = LoggerFactory.getLogger(ChatStreamService.class);

	public static final String EVENT_AGENT = "agent";
	public static final String EVENT_TOKEN = "token";
	public static final String EVENT_CITATION = "citation";
	public static final String EVENT_DONE = "done";
	public static final String EVENT_ERROR = "error";

	private final ChatStore store;
	private final AgentClient agentClient;
	private final TitleService titleService;
	private final JsonMapper jsonMapper;
	private final Duration idleTimeout;
	private final Duration turnTimeout;
	private final Duration keepAlive;

	public ChatStreamService(ChatStore store, AgentClient agentClient, TitleService titleService,
			JsonMapper jsonMapper, ChatProperties props) {
		this.store = store;
		this.agentClient = agentClient;
		this.titleService = titleService;
		this.jsonMapper = jsonMapper;
		this.idleTimeout = props.agent().idleTimeout();
		this.turnTimeout = props.agent().turnTimeout();
		this.keepAlive = props.stream().keepAlive();
	}

	/** 컨트롤러가 그대로 반환하는 SSE 스트림. 턴 시작 단계의 예외(검증·대화 없음)는 스트림 시작 전 오류 응답이 된다. */
	public Flux<ServerSentEvent<String>> stream(ChatRequest request, String requestId) {
		long startedNanos = System.nanoTime();
		Flux<ServerSentEvent<String>> events = Mono
				.fromCallable(() -> store.startTurn(request, requestId))
				.subscribeOn(Schedulers.boundedElastic())
				.flatMapMany(turn -> relay(turn, request, requestId, startedNanos));
		return withKeepAlive(detachFromClient(events, requestId));
	}

	/**
	 * 상류 처리(턴 시작·중계·done 저장)를 클라이언트 구독과 떼어 놓는다. 클라이언트가 구독하는 순간 상류를 따로 구독해
	 * 받은 이벤트를 unicast 싱크로 넘긴다. 클라이언트가 취소하면 싱크만 닫히고(이후 tryEmit 은 FAIL_CANCELLED — 버림)
	 * 상류 구독은 done·error·타임아웃으로 끝날 때까지 계속된다 → done 에서 답변이 저장된다.
	 * 턴 시작 오류(검증·대화 없음)는 예전처럼 첫 신호가 onError 라 스트림 시작 전 오류 응답이 된다.
	 */
	private Flux<ServerSentEvent<String>> detachFromClient(Flux<ServerSentEvent<String>> events, String requestId) {
		return Flux.defer(() -> {
			Sinks.Many<ServerSentEvent<String>> sink = Sinks.many().unicast().onBackpressureBuffer();
			AtomicBoolean clientGone = new AtomicBoolean();
			events.subscribe(sink::tryEmitNext, sink::tryEmitError, () -> {
				sink.tryEmitComplete();
				if (clientGone.get()) {
					RequestIds.info(log, requestId, "클라이언트가 떠난 턴의 상류 처리 끝(답변은 done 에서 저장)");
				}
			});
			return sink.asFlux().doOnCancel(() -> {
				clientGone.set(true);
				RequestIds.info(log, requestId, "클라이언트 연결 끊김 — 상류는 done·한도까지 계속 읽어 답변을 저장");
			});
		});
	}

	/** 본 이벤트 흐름에 keep-alive 주석을 섞는다. 본 흐름이 끝나면 keep-alive 도 멈춘다. */
	private Flux<ServerSentEvent<String>> withKeepAlive(Flux<ServerSentEvent<String>> events) {
		return events.publish(shared -> Flux.merge(shared,
				Flux.interval(keepAlive)
						.map(i -> ServerSentEvent.<String>builder().comment(" keep-alive").build())
						.takeUntilOther(shared.then())));
	}

	private Flux<ServerSentEvent<String>> relay(ChatStore.Turn turn, ChatRequest request, String requestId,
			long startedNanos) {
		TurnState state = new TurnState(jsonMapper.createArrayNode());
		RequestIds.info(log, requestId, "fmc-agent 호출 conversation={} history={}", turn.conversationId(),
				turn.history().size());

		AgentRequest agentRequest = new AgentRequest(turn.conversationId(), turn.maskedMessage(), turn.mode(),
				turn.history());

		return agentClient.stream(agentRequest, requestId)
				// 이벤트 사이 무응답 한도(첫 이벤트 포함). 상류 주석 줄도 활동으로 센다.
				.timeout(idleTimeout)
				// 한 턴 전체 한도(W1-P3-01 §3.3). 넘으면 상류 구독을 끊고 아래 concatWith 에서 UPSTREAM_TIMEOUT 을 보낸다.
				.takeUntilOther(Mono.delay(turnTimeout).doOnNext(t -> state.turnTimedOut = true))
				// 상류의 주석 전용 이벤트는 버린다(keep-alive 는 우리가 따로 보낸다).
				.filter(e -> e.data() != null)
				// done 또는 error 를 받으면 상류 구독을 끝낸다.
				.takeUntil(e -> isTerminal(eventName(e)))
				// 순서 보장: done 저장이 끝난 뒤에 done 을 내보낸다.
				.concatMap(e -> handle(e, turn, request, requestId, startedNanos, state))
				// 상류가 done/error 없이 정상 종료(연결 끊김) → error 이벤트
				.concatWith(Mono.defer(() -> {
					if (state.terminated) {
						return Mono.empty();
					}
					if (state.turnTimedOut) {
						RequestIds.warn(log, requestId, "한 턴 한도 {}초 초과로 종료", turnTimeout.toSeconds());
						return Mono.just(errorEvent("UPSTREAM_TIMEOUT",
								"fmc-agent 응답이 " + turnTimeout.toSeconds() + "초 안에 끝나지 않았습니다", requestId));
					}
					return Mono.just(errorEvent("UPSTREAM_ERROR", "fmc-agent 스트림이 done 없이 끝났습니다", requestId));
				}))
				// 상류 오류·타임아웃·저장 실패 → error 이벤트 하나로 바꾸고 끝
				.onErrorResume(ex -> {
					ServerSentEvent<String> error = toErrorEvent(ex, requestId);
					if (error.data() != null && error.data().contains("\"INTERNAL\"")) {
						// 원인을 알 수 없는 내부 오류만 스택까지 남긴다
						RequestIds.log(requestId, () -> log.error("스트림 내부 오류로 종료: {}", error.data(), ex));
					}
					else {
						RequestIds.warn(log, requestId, "스트림 오류로 종료: {} ({})", error.data(), ex.toString());
					}
					return Mono.just(error);
				});
	}

	/** 이벤트 하나 처리: 상태 누적 후 그대로(또는 done 은 보강해서) 내보낸다. */
	private Mono<ServerSentEvent<String>> handle(ServerSentEvent<String> event, ChatStore.Turn turn,
			ChatRequest request, String requestId, long startedNanos, TurnState state) {
		String name = eventName(event);
		String data = event.data();
		switch (name) {
			case EVENT_TOKEN -> {
				if (state.ttftMs == null) {
					state.ttftMs = elapsedMs(startedNanos);
				}
				JsonNode node = readQuietly(data);
				if (node != null && node.hasNonNull("text")) {
					state.answer.append(node.get("text").asString());
				}
				return Mono.just(passThrough(event, name));
			}
			case EVENT_CITATION -> {
				JsonNode node = readQuietly(data);
				if (node != null) {
					state.citations.add(node);
				}
				return Mono.just(passThrough(event, name));
			}
			case EVENT_ERROR -> {
				state.terminated = true;
				RequestIds.warn(log, requestId, "fmc-agent error 이벤트 중계: {}", data);
				return Mono.just(passThrough(event, name));
			}
			case EVENT_DONE -> {
				return completeTurn(event, turn, request, requestId, startedNanos, state);
			}
			default -> {
				// agent 및 알 수 없는 이벤트: 그대로 중계
				return Mono.just(passThrough(event, name));
			}
		}
	}

	/** done: 답변 저장 → done data 에 conversation_id·message_id 추가 → 제목 요약 비동기 시작. */
	private Mono<ServerSentEvent<String>> completeTurn(ServerSentEvent<String> event, ChatStore.Turn turn,
			ChatRequest request, String requestId, long startedNanos, TurnState state) {
		ObjectNode done = readQuietly(event.data()) instanceof ObjectNode o ? o : jsonMapper.createObjectNode();
		List<String> route = new ArrayList<>();
		JsonNode routeNode = done.get("route");
		if (routeNode != null && routeNode.isArray()) {
			routeNode.forEach(n -> route.add(n.asString()));
		}
		boolean needsReview = done.path("needs_review").asBoolean(false);
		// F2 에서 실행한 SQL 1개(FMC-F004-AC1). 거절·F1·F3 은 null
		JsonNode sqlNode = done.get("sql");
		String executedSql = sqlNode != null && sqlNode.isString() ? sqlNode.asString() : null;
		JsonNode refusal = done.get("refusal");
		String refusalKind = refusal != null && refusal.isObject() ? refusal.path("kind").asString(null) : null;
		boolean simulated = done.path("simulated").asBoolean(false);
		int totalMs = elapsedMs(startedNanos);
		String answer = state.answer.toString();
		String citationsJson = jsonMapper.writeValueAsString(state.citations);

		return Mono.fromCallable(() -> store.saveAnswer(turn.conversationId(), answer, citationsJson, route,
				needsReview, executedSql, requestId, state.ttftMs, totalMs))
				.subscribeOn(Schedulers.boundedElastic())
				.map(messageId -> {
					state.terminated = true;
					done.put("conversation_id", turn.conversationId().toString());
					done.put("message_id", messageId.toString());
					RequestIds.info(log, requestId,
							"답변 저장 message={} route={} refusal={} simulated={} sql={} ttft={}ms total={}ms", messageId,
							route, refusalKind, simulated, executedSql != null, state.ttftMs, totalMs);
					if (turn.needsTitle()) {
						titleService.summarizeAsync(turn.conversationId(), turn.maskedMessage(), answer, requestId);
					}
					return build(jsonMapper.writeValueAsString(done), EVENT_DONE, event.id());
				});
	}

	/** event 이름·id·data 를 그대로 옮긴 새 이벤트(이름이 비어 있었으면 data 의 type 으로 채운다). */
	private static ServerSentEvent<String> passThrough(ServerSentEvent<String> event, String name) {
		return build(event.data(), name, event.id());
	}

	/** Spring 7 의 {@code Builder.id(null)}은 NPE 를 내므로 id 는 있을 때만 옮긴다. */
	private static ServerSentEvent<String> build(String data, String name, String id) {
		ServerSentEvent.Builder<String> builder = ServerSentEvent.builder(data).event(name);
		if (id != null) {
			builder.id(id);
		}
		return builder.build();
	}

	/** SSE event 이름. 없으면 data JSON 의 type 값(agent.yaml: event 이름 = type). */
	private String eventName(ServerSentEvent<String> event) {
		if (event.event() != null && !event.event().isBlank()) {
			return event.event();
		}
		JsonNode node = readQuietly(event.data());
		return node != null && node.hasNonNull("type") ? node.get("type").asString() : "message";
	}

	private static boolean isTerminal(String name) {
		return EVENT_DONE.equals(name) || EVENT_ERROR.equals(name);
	}

	private ServerSentEvent<String> toErrorEvent(Throwable ex, String requestId) {
		if (ex instanceof TimeoutException) {
			return errorEvent("UPSTREAM_TIMEOUT",
					"fmc-agent 가 " + idleTimeout.toSeconds() + "초 동안 응답하지 않았습니다", requestId);
		}
		if (ex instanceof WebClientResponseException wcre) {
			return errorEvent("UPSTREAM_ERROR", "fmc-agent 응답 오류 HTTP " + wcre.getStatusCode().value(), requestId);
		}
		if (ex instanceof WebClientRequestException) {
			return errorEvent("UPSTREAM_ERROR", "fmc-agent에 연결할 수 없습니다", requestId);
		}
		if (ex.getClass().getName().startsWith("reactor.netty") || ex instanceof java.io.IOException) {
			return errorEvent("UPSTREAM_ERROR", "fmc-agent 연결이 끊겼습니다", requestId);
		}
		return errorEvent("INTERNAL", "채팅 처리 중 내부 오류", requestId);
	}

	/** ErrorEvent: {@code {"type":"error","code":..,"message":..,"request_id":..}} */
	private ServerSentEvent<String> errorEvent(String code, String message, String requestId) {
		ObjectNode node = jsonMapper.createObjectNode();
		node.put("type", EVENT_ERROR);
		node.put("code", code);
		node.put("message", message);
		node.put("request_id", requestId);
		return build(jsonMapper.writeValueAsString(node), EVENT_ERROR, null);
	}

	private JsonNode readQuietly(String data) {
		if (data == null || data.isBlank()) {
			return null;
		}
		try {
			return jsonMapper.readTree(data);
		}
		catch (JacksonException ex) {
			return null; // JSON 이 아니어도 중계는 계속한다
		}
	}

	private static int elapsedMs(long startedNanos) {
		return (int) Math.min(Integer.MAX_VALUE, (System.nanoTime() - startedNanos) / 1_000_000);
	}

	/** 턴 하나의 누적 상태. concatMap 이 순차 처리하므로 별도 동기화가 필요 없다. */
	private static final class TurnState {

		final StringBuilder answer = new StringBuilder();
		final ArrayNode citations;
		volatile Integer ttftMs;
		volatile boolean terminated;
		volatile boolean turnTimedOut;

		TurnState(ArrayNode citations) {
			this.citations = citations;
		}
	}
}
