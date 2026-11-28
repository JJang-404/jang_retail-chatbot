package com.fmc.chat.domain;

import java.util.List;
import java.util.UUID;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

/** 메시지 조회: 대화별 시간순(리테일 AC-FR15-2), 최근 이력(오케스트레이터 history). */
public interface MessageRepository extends JpaRepository<Message, UUID> {

	/** 작성 시각 순(같은 시각이면 ID 순)으로 모두. */
	List<Message> findByConversationIdOrderByCreatedAtAscIdAsc(UUID conversationId);

	/** 최신 순으로 limit 개 — 호출 측에서 뒤집어 오래된 것부터 보낸다. */
	List<Message> findByConversationIdOrderByCreatedAtDesc(UUID conversationId, Pageable pageable);

	long countByConversationIdAndRole(UUID conversationId, String role);
}
