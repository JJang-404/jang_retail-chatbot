package com.fmc.chat.domain;

import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * 대화 조회. 관리 화면(리테일 SCR-04)의 피드백 필터(리테일 AC-FR17-2)는 대화 안 메시지에 달린 feedback 의 존재 여부로 판단한다.
 * <ul>
 *   <li>rating=up|down: 해당 평가가 하나라도 달린 대화</li>
 *   <li>rating=none: 피드백이 하나도 없는 대화</li>
 * </ul>
 * 정렬은 호출 측 Pageable(updated_at DESC)로 준다.
 */
public interface ConversationRepository extends JpaRepository<Conversation, UUID> {

	@Query("""
			select c from Conversation c
			where exists (
			  select 1 from Message m, Feedback f
			  where f.messageId = m.id and m.conversationId = c.id and f.rating = :rating)
			""")
	Page<Conversation> findByFeedbackRating(@Param("rating") String rating, Pageable pageable);

	@Query("""
			select c from Conversation c
			where not exists (
			  select 1 from Message m, Feedback f
			  where f.messageId = m.id and m.conversationId = c.id)
			""")
	Page<Conversation> findWithoutFeedback(Pageable pageable);
}
