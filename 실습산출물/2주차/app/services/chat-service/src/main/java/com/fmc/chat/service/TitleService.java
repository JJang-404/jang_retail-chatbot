package com.fmc.chat.service;

import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import com.fmc.chat.config.ChatProperties;
import com.fmc.chat.support.RequestIds;

import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

/**
 * 첫 답변 완료 후 대화 제목을 비동기로 만든다.
 *
 * <p>채팅 흐름과 분리: 별도 구독(fire-and-forget)으로 boundedElastic 에서 실행하고, 모든 예외는 삼키고
 * WARN 로그만 남긴다. 그래서 LiteLLM 이 꺼져 있어도 스트림·저장은 영향이 없다.
 */
@Service
public class TitleService {

	private static final Logger log = LoggerFactory.getLogger(TitleService.class);

	private final TitleSummarizer summarizer;
	private final ChatStore store;
	private final ChatProperties.Title props;

	public TitleService(TitleSummarizer summarizer, ChatStore store, ChatProperties props) {
		this.summarizer = summarizer;
		this.store = store;
		this.props = props.title();
	}

	/** 요약을 시작만 하고 바로 돌아온다. */
	public void summarizeAsync(UUID conversationId, String question, String answer, String requestId) {
		if (!props.enabled()) {
			return;
		}
		Mono.fromCallable(() -> summarizer.summarize(question, answer))
				.subscribeOn(Schedulers.boundedElastic())
				.map(raw -> clean(raw, props.maxChars()))
				.filter(title -> !title.isBlank())
				.flatMap(title -> Mono.fromCallable(() -> store.saveTitleIfAbsent(conversationId, title))
						.map(saved -> saved ? title : ""))
				.subscribe(
						title -> RequestIds.info(log, requestId, "대화 제목 저장 conversation={} title={}", conversationId,
								title),
						error -> RequestIds.warn(log, requestId, "대화 제목 요약 실패(무시) conversation={}: {}",
								conversationId, error.toString()));
	}

	/** 첫 줄만, 앞뒤 따옴표·마침표 제거, 최대 글자 수(코드 포인트 기준)로 자른다. */
	static String clean(String raw, int maxChars) {
		if (raw == null) {
			return "";
		}
		String line = raw.strip().lines().findFirst().orElse("").strip();
		line = line.replaceAll("^(제목\\s*[:：]\\s*)", "");
		line = line.replaceAll("^[\"'“”‘’「」『』\\s]+|[\"'“”‘’「」『』.。\\s]+$", "");
		int count = line.codePointCount(0, line.length());
		if (count > maxChars) {
			line = line.substring(0, line.offsetByCodePoints(0, maxChars)).strip();
		}
		return line;
	}
}
