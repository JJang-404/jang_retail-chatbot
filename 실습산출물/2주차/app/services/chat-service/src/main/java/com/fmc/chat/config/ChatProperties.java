package com.fmc.chat.config;

import java.time.Duration;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * chat-service 전용 설정({@code chat.*}). 값은 application.yaml 에서 환경 변수로 채운다.
 *
 * <p>출처(J-6): 리테일 {@code com.retail.chat.config.ChatProperties} 복사 후 FMC 로 수정
 * (stream-path·turn-timeout 추가, 호출 대상 agent-orchestrator → fmc-agent).
 *
 * @param agent  fmc-agent 호출 설정
 * @param stream SSE 중계 설정
 * @param title  대화 제목 요약 설정
 */
@ConfigurationProperties(prefix = "chat")
public record ChatProperties(Agent agent, Stream stream, Title title) {

	/**
	 * @param baseUrl        fmc-agent 주소(AGENT_URL)
	 * @param streamPath     스트림 경로(AGENT_STREAM_PATH, 계약 agent.yaml 기본 {@code /v1/agent/stream})
	 * @param idleTimeout    이벤트 사이 무응답 한도. 넘으면 error UPSTREAM_TIMEOUT
	 * @param turnTimeout    한 턴 전체 한도(W1-P3-01 §3.3: fmc-agent 150초 &lt; 170초 &lt; 게이트웨이 180초). 넘으면 error UPSTREAM_TIMEOUT
	 * @param connectTimeout 연결 타임아웃
	 * @param historySize    함께 보낼 최근 이력 개수(agent.yaml HistoryTurn maxItems=20)
	 */
	public record Agent(String baseUrl,
			@DefaultValue("/v1/agent/stream") String streamPath,
			@DefaultValue("60s") Duration idleTimeout,
			@DefaultValue("170s") Duration turnTimeout,
			@DefaultValue("2s") Duration connectTimeout,
			@DefaultValue("20") int historySize) {
	}

	/** @param keepAlive keep-alive 주석 줄 간격(15초) */
	public record Stream(@DefaultValue("15s") Duration keepAlive) {
	}

	/**
	 * @param enabled  제목 요약 사용 여부
	 * @param model    LiteLLM 모델 별칭(chat-small)
	 * @param maxChars 제목 최대 글자 수(20)
	 */
	public record Title(@DefaultValue("true") boolean enabled,
			@DefaultValue("chat-small") String model,
			@DefaultValue("20") int maxChars) {
	}
}
