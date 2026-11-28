package com.fmc.chat.service;

/**
 * 대화 제목 요약기. 운영 구현은 {@link SpringAiTitleSummarizer}(LiteLLM {@code chat-small}),
 * 테스트에서는 모킹한다.
 */
public interface TitleSummarizer {

	/**
	 * @param question 첫 질문(마스킹본)
	 * @param answer   첫 답변
	 * @return 모델이 만든 제목 원문(정리 전). 실패하면 예외
	 */
	String summarize(String question, String answer);
}
