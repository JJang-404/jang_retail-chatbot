package com.fmc.chat.service;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

import com.fmc.chat.config.ChatProperties;
import com.fmc.chat.support.RequestIds;
import com.fmc.chat.web.dto.Dtos.AgentRequest;

import io.netty.channel.ChannelOption;
import reactor.core.publisher.Flux;
import reactor.netty.http.client.HttpClient;

/**
 * fmc-agent 호출 클라이언트 — {@code POST {AGENT_URL}{AGENT_STREAM_PATH}} (계약 agent.yaml {@code /v1/agent/stream}).
 *
 * <p>출처(J-6): 리테일 {@code com.retail.chat.service.AgentClient} 복사 후 경로를 설정값으로 바꿈.
 *
 * <p>응답은 {@code text/event-stream}. 각 이벤트를 {@code ServerSentEvent<String>}으로 받아 data 문자열을
 * 손대지 않고 넘긴다(내용 변경 없는 중계). X-Request-Id 를 헤더로 전파한다(FMC 요청 추적).
 * 응답 타임아웃은 여기서 걸지 않고 {@link ChatStreamService}가 '이벤트 사이 무응답'·'한 턴 전체' 두 한도로 건다.
 */
@Component
public class AgentClient {

	private static final ParameterizedTypeReference<ServerSentEvent<String>> SSE_STRING =
			new ParameterizedTypeReference<>() {
			};

	private final WebClient webClient;
	private final String streamPath;

	public AgentClient(ObjectProvider<WebClient.Builder> builderProvider, ChatProperties props) {
		HttpClient httpClient = HttpClient.create()
				.option(ChannelOption.CONNECT_TIMEOUT_MILLIS, (int) props.agent().connectTimeout().toMillis());
		// Boot 가 만든 WebClient.Builder(코덱 설정 공유)가 있으면 쓰고, 없으면 기본 빌더.
		WebClient.Builder builder = builderProvider.getIfAvailable(WebClient::builder);
		this.streamPath = props.agent().streamPath();
		this.webClient = builder.clone()
				.baseUrl(props.agent().baseUrl())
				.clientConnector(new ReactorClientHttpConnector(httpClient))
				.build();
	}

	/** fmc-agent SSE 스트림. 2xx 가 아니면 {@code WebClientResponseException}으로 끝난다. */
	public Flux<ServerSentEvent<String>> stream(AgentRequest request, String requestId) {
		return webClient.post()
				.uri(streamPath)
				.header(RequestIds.HEADER, requestId)
				.contentType(MediaType.APPLICATION_JSON)
				.accept(MediaType.TEXT_EVENT_STREAM)
				.bodyValue(request)
				.retrieve()
				.bodyToFlux(SSE_STRING);
	}
}
