package com.fmc.chat.service;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.fmc.chat.config.ChatProperties;
import com.fmc.chat.domain.Conversation;
import com.fmc.chat.domain.ConversationRepository;
import com.fmc.chat.domain.Message;
import com.fmc.chat.domain.MessageRepository;
import com.fmc.chat.support.ApiException;
import com.fmc.chat.support.PiiMasker;
import com.fmc.chat.web.dto.Dtos.ChatRequest;
import com.fmc.chat.web.dto.Dtos.HistoryTurn;

/**
 * 스트림 한 번(턴)에 필요한 DB 작업. 모두 블로킹 JPA 라서 {@link ChatStreamService}가
 * {@code Schedulers.boundedElastic()} 위에서 부른다(이벤트 루프를 막지 않기 위해).
 */
@Service
public class ChatStore {

	private final ConversationRepository conversations;
	private final MessageRepository messages;
	private final int historySize;

	public ChatStore(ConversationRepository conversations, MessageRepository messages, ChatProperties props) {
		this.conversations = conversations;
		this.messages = messages;
		this.historySize = props.agent().historySize();
	}

	/**
	 * 턴 시작: ① 대화 확인·생성 → ② 이전 이력 최근 N개 조회 → ③ 사용자 메시지를 마스킹해 저장.
	 *
	 * @return 오케스트레이터 호출에 필요한 값
	 */
	@Transactional
	public Turn startTurn(ChatRequest request, String requestId) {
		// ① conversation_id 가 없으면 새 대화, 있으면 존재 확인(없으면 400 — 계약에 404 가 없어 형식 오류로 본다)
		Conversation conversation;
		if (request.conversationId() == null) {
			conversation = conversations.save(new Conversation(request.mode()));
		}
		else {
			conversation = conversations.findById(request.conversationId())
					.orElseThrow(() -> ApiException.badRequest("CONVERSATION_NOT_FOUND",
							"대화를 찾을 수 없습니다: " + request.conversationId()));
		}
		UUID conversationId = conversation.getId();

		// ② 이번 질문 이전의 최근 이력(오래된 것부터, 최대 historySize개)
		List<Message> recent = new ArrayList<>(messages.findByConversationIdOrderByCreatedAtDesc(conversationId,
				PageRequest.of(0, historySize)));
		Collections.reverse(recent);
		List<HistoryTurn> history = recent.stream().map(m -> new HistoryTurn(m.getRole(), m.getContent())).toList();

		// ③ 사용자 메시지 저장 — 개인정보 패턴 마스킹(PiiMasker, FC-03)
		String masked = PiiMasker.mask(request.message());
		messages.save(Message.user(conversationId, masked, requestId));
		conversation.touch();

		return new Turn(conversationId, request.mode(), masked, history, conversation.getTitle() == null);
	}

	/** done 수신 시 답변 저장(리테일 AC-FR15-1). 저장된 message_id 를 돌려준다. */
	@Transactional
	public UUID saveAnswer(UUID conversationId, String content, String citationsJson, List<String> route,
			boolean needsReview, String executedSql, String requestId, Integer ttftMs, Integer totalMs) {
		Message saved = messages.save(Message.assistant(conversationId, content, citationsJson, route, needsReview,
				executedSql, requestId, ttftMs, totalMs));
		conversations.findById(conversationId).ifPresent(Conversation::touch);
		return saved.getId();
	}

	/** 제목이 아직 없을 때만 저장한다(요약이 늦게 와도 사용자가 정한 제목을 덮지 않게). */
	@Transactional
	public boolean saveTitleIfAbsent(UUID conversationId, String title) {
		return conversations.findById(conversationId).filter(c -> c.getTitle() == null).map(c -> {
			c.setTitle(title);
			return true;
		}).orElse(false);
	}

	/**
	 * @param conversationId 대화 ID(새로 만들었으면 새 값)
	 * @param mode           operator(FMC 하나)
	 * @param maskedMessage  마스킹한 질문(fmc-agent 에도 마스킹본을 보낸다)
	 * @param history        이전 이력(오래된 것부터)
	 * @param needsTitle     제목이 없어 첫 답변 후 요약이 필요한지
	 */
	public record Turn(UUID conversationId, String mode, String maskedMessage, List<HistoryTurn> history,
			boolean needsTitle) {
	}
}
