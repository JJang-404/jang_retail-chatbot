package com.fmc.chat.service;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.fmc.chat.domain.Conversation;
import com.fmc.chat.domain.ConversationRepository;
import com.fmc.chat.domain.Feedback;
import com.fmc.chat.domain.FeedbackRepository;
import com.fmc.chat.domain.Message;
import com.fmc.chat.domain.MessageRepository;
import com.fmc.chat.support.ApiException;
import com.fmc.chat.web.dto.Dtos.ConversationDto;
import com.fmc.chat.web.dto.Dtos.FeedbackDto;
import com.fmc.chat.web.dto.Dtos.MessageDto;
import com.fmc.chat.web.dto.Dtos.PageDto;

import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.json.JsonMapper;

/**
 * 대화·메시지·피드백 REST 의 업무 로직(블로킹 JPA). 컨트롤러가 boundedElastic 에서 부른다.
 */
@Service
public class ConversationService {

	/** 페이지 크기 상한(리테일 AC-FR17-1·2, 계약 Size maximum=50). */
	public static final int MAX_PAGE_SIZE = 50;

	private static final TypeReference<List<Map<String, Object>>> CITATION_LIST = new TypeReference<>() {
	};

	private final ConversationRepository conversations;
	private final MessageRepository messages;
	private final FeedbackRepository feedbacks;
	private final JsonMapper jsonMapper;

	public ConversationService(ConversationRepository conversations, MessageRepository messages,
			FeedbackRepository feedbacks, JsonMapper jsonMapper) {
		this.conversations = conversations;
		this.messages = messages;
		this.feedbacks = feedbacks;
		this.jsonMapper = jsonMapper;
	}

	@Transactional
	public ConversationDto create(String mode) {
		return toDto(conversations.save(new Conversation(mode)));
	}

	/** 대화 목록 — 최근 순(updated_at DESC), rating=up|down|none 필터(리테일 AC-FR17-2). */
	@Transactional(readOnly = true)
	public PageDto<ConversationDto> list(String rating, int page, int size) {
		PageRequest pageable = pageRequest(page, size, "updatedAt");
		Page<Conversation> result;
		if (rating == null || rating.isBlank()) {
			result = conversations.findAll(pageable);
		}
		else {
			result = switch (rating) {
				case "up", "down" -> conversations.findByFeedbackRating(rating, pageable);
				case "none" -> conversations.findWithoutFeedback(pageable);
				default -> throw ApiException.badRequest("BAD_REQUEST", "rating 은 up|down|none 중 하나여야 합니다");
			};
		}
		return new PageDto<>(result.getContent().stream().map(ConversationService::toDto).toList(), page, size,
				result.getTotalElements());
	}

	/** 대화의 메시지 — 작성 시각 순(리테일 AC-FR15-2). 대화가 없으면 404. */
	@Transactional(readOnly = true)
	public List<MessageDto> messages(UUID conversationId) {
		if (!conversations.existsById(conversationId)) {
			throw ApiException.notFound("NOT_FOUND", "대화를 찾을 수 없습니다: " + conversationId);
		}
		return messages.findByConversationIdOrderByCreatedAtAscIdAsc(conversationId).stream().map(this::toDto)
				.toList();
	}

	/** 답변 피드백 저장 — 같은 메시지 재평가는 덮어쓰기(리테일 AC-FR16-1). 답변(assistant)에만 달 수 있다. */
	@Transactional
	public FeedbackDto putFeedback(UUID messageId, String rating, String reason) {
		Message message = messages.findById(messageId)
				.orElseThrow(() -> ApiException.notFound("NOT_FOUND", "메시지를 찾을 수 없습니다: " + messageId));
		if (!Message.ROLE_ASSISTANT.equals(message.getRole())) {
			throw ApiException.badRequest("BAD_REQUEST", "피드백은 답변(assistant) 메시지에만 남길 수 있습니다");
		}
		Feedback feedback = feedbacks.findById(messageId).orElseGet(() -> new Feedback(messageId));
		feedback.overwrite(rating, reason);
		return toDto(feedbacks.save(feedback));
	}

	/** 피드백 목록 — 최근 순, rating=up|down 필터. */
	@Transactional(readOnly = true)
	public PageDto<FeedbackDto> listFeedback(String rating, int page, int size) {
		PageRequest pageable = pageRequest(page, size, "updatedAt");
		Page<Feedback> result;
		if (rating == null || rating.isBlank()) {
			result = feedbacks.findAll(pageable);
		}
		else if ("up".equals(rating) || "down".equals(rating)) {
			result = feedbacks.findByRating(rating, pageable);
		}
		else {
			throw ApiException.badRequest("BAD_REQUEST", "rating 은 up|down 중 하나여야 합니다");
		}
		return new PageDto<>(result.getContent().stream().map(ConversationService::toDto).toList(), page, size,
				result.getTotalElements());
	}

	/** page ≥ 0, 1 ≤ size ≤ 50 을 벗어나면 400(계약 Page·Size). */
	static PageRequest pageRequest(int page, int size, String sortProperty) {
		if (page < 0) {
			throw ApiException.badRequest("BAD_REQUEST", "page 는 0 이상이어야 합니다");
		}
		if (size < 1 || size > MAX_PAGE_SIZE) {
			throw ApiException.badRequest("BAD_REQUEST", "size 는 1~" + MAX_PAGE_SIZE + " 이어야 합니다");
		}
		return PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, sortProperty));
	}

	static ConversationDto toDto(Conversation c) {
		return new ConversationDto(c.getId(), c.getMode(), c.getTitle(), c.getCreatedAt());
	}

	static FeedbackDto toDto(Feedback f) {
		return new FeedbackDto(f.getMessageId(), f.getRating(), f.getReason(), f.getUpdatedAt());
	}

	MessageDto toDto(Message m) {
		List<Map<String, Object>> citations = jsonMapper.readValue(m.getCitations(), CITATION_LIST);
		return new MessageDto(m.getId(), m.getConversationId(), m.getRole(), m.getContent(), citations, m.getRoute(),
				m.getExecutedSql(), m.getRequestId(), m.getTtftMs(), m.getCreatedAt());
	}
}
