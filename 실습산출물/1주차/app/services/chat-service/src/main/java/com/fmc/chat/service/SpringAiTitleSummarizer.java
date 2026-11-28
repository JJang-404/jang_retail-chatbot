package com.fmc.chat.service;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.prompt.ChatOptions;
import org.springframework.stereotype.Component;

import com.fmc.chat.config.ChatProperties;

/**
 * Spring AI {@link ChatClient}로 LiteLLM(ai-gateway) 모델 별칭 {@code chat-small}에 제목을 요청한다(리테일 FR-15 보조).
 *
 * <p>연결 설정(application.yaml):
 * <ul>
 *   <li>{@code spring.ai.openai.base-url = ${AI_GATEWAY_URL}} — LiteLLM 은 OpenAI 호환 {@code /v1/chat/completions} 제공</li>
 *   <li>{@code spring.ai.openai.api-key = ${LITELLM_MASTER_KEY}} — 키 값은 코드·로그에 남기지 않는다(R-3)</li>
 *   <li>모델은 호출마다 {@link ChatOptions#builder()}로 {@code chat.title.model}(chat-small)을 지정</li>
 * </ul>
 * 공식 문서: https://docs.spring.io/spring-ai/reference/api/chat/openai-chat.html ,
 * https://docs.spring.io/spring-ai/reference/api/chatclient.html
 */
@Component
public class SpringAiTitleSummarizer implements TitleSummarizer {

	private static final String SYSTEM = """
			너는 설비 데이터 수집 점검(FMC) 대화의 제목을 붙이는 도우미다.
			사용자의 첫 질문과 답변을 보고 대화 주제를 한국어 20자 이내 명사구 하나로 써라.
			따옴표·마침표·이모지·설명 없이 제목만 출력한다.""";

	private final ChatClient chatClient;
	private final ChatProperties.Title props;

	public SpringAiTitleSummarizer(ChatClient.Builder builder, ChatProperties props) {
		this.chatClient = builder.build();
		this.props = props.title();
	}

	// 확인 필요: 설계 §4.2 는 LiteLLM 호출에도 X-Request-Id 를 실으라고 한다. 고정 헤더는
	// spring.ai.openai.chat.custom-headers(2.0.1 메타데이터에 있음)로 줄 수 있지만, 요청마다 다른 값을 넣는 방법은
	// Spring AI 2.0 openai-chat 문서에서 확인하지 못해 이번에는 로그(requestId MDC)로만 추적한다.
	@Override
	public String summarize(String question, String answer) {
		String user = "질문: " + question + "\n답변: " + abbreviate(answer, 400);
		return chatClient.prompt()
				.system(SYSTEM)
				.user(user)
				// Spring AI 2.0: ChatClient 요청 단위 options 는 ChatOptions.Builder 를 받는다(chatclient.html "override at runtime")
				.options(ChatOptions.builder().model(props.model()).temperature(0.2).maxTokens(40))
				.call()
				.content();
	}

	private static String abbreviate(String s, int max) {
		return s == null || s.length() <= max ? s : s.substring(0, max) + "…";
	}
}
