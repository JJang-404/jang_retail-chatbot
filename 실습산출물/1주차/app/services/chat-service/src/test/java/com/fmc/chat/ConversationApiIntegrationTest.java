package com.fmc.chat;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;

import com.fmc.chat.domain.Conversation;
import com.fmc.chat.domain.ConversationRepository;
import com.fmc.chat.domain.Message;
import com.fmc.chat.domain.MessageRepository;

/**
 * 대화·메시지·피드백 REST 통합 테스트 — 요청 5-③(피드백 덮어쓰기)·5-④(rating 필터·size 상한).
 */
class ConversationApiIntegrationTest extends IntegrationTestBase {

	@Autowired
	ConversationRepository conversations;

	@Autowired
	MessageRepository messages;

	/** 대화 하나 + 질문·답변 메시지를 만들고 답변 message_id 를 돌려준다. updatedAt 으로 정렬 순서를 정한다. */
	private UUID seedConversation(String mode, OffsetDateTime updatedAt) {
		Conversation c = new Conversation(mode);
		c.setUpdatedAt(updatedAt);
		c = conversations.save(c);
		messages.save(Message.user(c.getId(), "질문", "seed"));
		return messages.save(Message.assistant(c.getId(), "답변", "[]", List.of("router", "responder"), false, null, "seed",
				10, 20)).getId();
	}

	private UUID conversationOf(UUID messageId) {
		return messages.findById(messageId).orElseThrow().getConversationId();
	}

	private void putFeedback(UUID messageId, String json, int expectedStatus) {
		webTestClient.put().uri("/api/chat/messages/{id}/feedback", messageId)
				.contentType(MediaType.APPLICATION_JSON).bodyValue(json)
				.exchange().expectStatus().isEqualTo(expectedStatus);
	}

	@Test
	@DisplayName("POST /api/chat/conversations → 201, snake_case 응답")
	void createConversation() {
		webTestClient.post().uri("/api/chat/conversations").contentType(MediaType.APPLICATION_JSON)
				.bodyValue("{\"mode\":\"operator\"}")
				.exchange()
				.expectStatus().isCreated()
				.expectBody()
				.jsonPath("$.conversation_id").exists()
				.jsonPath("$.mode").isEqualTo("operator")
				.jsonPath("$.created_at").exists();

		webTestClient.post().uri("/api/chat/conversations").contentType(MediaType.APPLICATION_JSON)
				.bodyValue("{\"mode\":\"admin\"}")
				.exchange()
				.expectStatus().isBadRequest()
				.expectBody().jsonPath("$.code").isEqualTo("BAD_REQUEST").jsonPath("$.request_id").exists();

		// FMC: 리테일 모드(customer·marketer)는 받지 않는다(mode=operator 하나, ADR-202)
		for (String retailMode : List.of("customer", "marketer")) {
			webTestClient.post().uri("/api/chat/conversations").contentType(MediaType.APPLICATION_JSON)
					.bodyValue("{\"mode\":\"" + retailMode + "\"}")
					.exchange()
					.expectStatus().isBadRequest()
					.expectBody().jsonPath("$.code").isEqualTo("BAD_REQUEST");
		}
		// DB 에도 operator 외 값은 CHECK 제약으로 막힌다
		org.assertj.core.api.Assertions.assertThatThrownBy(() -> jdbc.update(
				"INSERT INTO chat.conversation (mode) VALUES ('customer')"))
				.isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
	}

	@Test
	@DisplayName("GET /healthz → 200 {status: ok} (readiness 와 같은 판정), /actuator/health/readiness → 200")
	void healthz() {
		webTestClient.get().uri("/healthz").exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.status").isEqualTo("ok");
		webTestClient.get().uri("/actuator/health/readiness").exchange()
				.expectStatus().isOk()
				.expectBody().jsonPath("$.status").isEqualTo("UP");
	}

	@Test
	@DisplayName("③ 피드백: 같은 메시지 재평가는 마지막 값으로 덮어쓰기(행 1개 유지)")
	void feedbackIsOverwritten() {
		UUID answerId = seedConversation("operator", OffsetDateTime.now());

		putFeedback(answerId, "{\"rating\":\"up\"}", 200);
		webTestClient.put().uri("/api/chat/messages/{id}/feedback", answerId)
				.contentType(MediaType.APPLICATION_JSON).bodyValue("{\"rating\":\"down\",\"reason\":\"근거가 부족해요\"}")
				.exchange()
				.expectStatus().isOk()
				.expectBody()
				.jsonPath("$.message_id").isEqualTo(answerId.toString())
				.jsonPath("$.rating").isEqualTo("down")
				.jsonPath("$.reason").isEqualTo("근거가 부족해요")
				.jsonPath("$.updated_at").exists();

		assertThat(jdbc.queryForObject("SELECT count(*) FROM chat.feedback WHERE message_id = ?", Integer.class,
				answerId)).isEqualTo(1);
		assertThat(jdbc.queryForObject("SELECT rating FROM chat.feedback WHERE message_id = ?", String.class,
				answerId)).isEqualTo("down");

		webTestClient.get().uri("/api/chat/feedback").exchange()
				.expectStatus().isOk()
				.expectBody()
				.jsonPath("$.total").isEqualTo(1)
				.jsonPath("$.items[0].rating").isEqualTo("down")
				.jsonPath("$.page").isEqualTo(0)
				.jsonPath("$.size").isEqualTo(20);
		webTestClient.get().uri("/api/chat/feedback?rating=up").exchange()
				.expectStatus().isOk().expectBody().jsonPath("$.total").isEqualTo(0);
	}

	@Test
	@DisplayName("③ 피드백 오류: 없는 메시지 404, 잘못된 rating·사유 500자 초과 400")
	void feedbackErrors() {
		UUID answerId = seedConversation("operator", OffsetDateTime.now());
		webTestClient.put().uri("/api/chat/messages/{id}/feedback", UUID.randomUUID())
				.contentType(MediaType.APPLICATION_JSON).bodyValue("{\"rating\":\"up\"}")
				.exchange()
				.expectStatus().isNotFound()
				.expectBody().jsonPath("$.code").isEqualTo("NOT_FOUND").jsonPath("$.request_id").exists();
		putFeedback(answerId, "{\"rating\":\"meh\"}", 400);
		putFeedback(answerId, "{\"rating\":\"up\",\"reason\":\"" + "가".repeat(501) + "\"}", 400);
	}

	@Test
	@DisplayName("④ 대화 목록: 최근 순, rating=up|down|none 필터")
	void listConversationsWithRatingFilter() {
		OffsetDateTime now = OffsetDateTime.now();
		UUID upAnswer = seedConversation("operator", now.minusMinutes(3));
		UUID downAnswer = seedConversation("operator", now.minusMinutes(2));
		UUID noneAnswer = seedConversation("operator", now.minusMinutes(1));
		// 피드백 저장 전 updatedAt 을 고정했으므로 순서: none(최신) → down → up
		putFeedback(upAnswer, "{\"rating\":\"up\"}", 200);
		putFeedback(downAnswer, "{\"rating\":\"down\"}", 200);

		webTestClient.get().uri("/api/chat/conversations").exchange()
				.expectStatus().isOk()
				.expectBody()
				.jsonPath("$.total").isEqualTo(3)
				.jsonPath("$.items[0].conversation_id").isEqualTo(conversationOf(noneAnswer).toString())
				.jsonPath("$.items[1].conversation_id").isEqualTo(conversationOf(downAnswer).toString())
				.jsonPath("$.items[2].conversation_id").isEqualTo(conversationOf(upAnswer).toString());

		webTestClient.get().uri("/api/chat/conversations?rating=up").exchange()
				.expectStatus().isOk().expectBody()
				.jsonPath("$.total").isEqualTo(1)
				.jsonPath("$.items[0].conversation_id").isEqualTo(conversationOf(upAnswer).toString());
		webTestClient.get().uri("/api/chat/conversations?rating=down").exchange()
				.expectStatus().isOk().expectBody()
				.jsonPath("$.total").isEqualTo(1)
				.jsonPath("$.items[0].conversation_id").isEqualTo(conversationOf(downAnswer).toString());
		webTestClient.get().uri("/api/chat/conversations?rating=none").exchange()
				.expectStatus().isOk().expectBody()
				.jsonPath("$.total").isEqualTo(1)
				.jsonPath("$.items[0].conversation_id").isEqualTo(conversationOf(noneAnswer).toString());
		webTestClient.get().uri("/api/chat/conversations?rating=bad").exchange()
				.expectStatus().isBadRequest();
	}

	@Test
	@DisplayName("④ 페이지 크기: size ≤ 50 허용, 51 은 400, page<0·size<1 도 400")
	void pageSizeUpperBound() {
		OffsetDateTime now = OffsetDateTime.now();
		for (int i = 0; i < 55; i++) {
			conversations.save(withUpdatedAt(new Conversation("operator"), now.minusSeconds(i)));
		}
		webTestClient.get().uri("/api/chat/conversations?size=50").exchange()
				.expectStatus().isOk().expectBody()
				.jsonPath("$.items.length()").isEqualTo(50)
				.jsonPath("$.size").isEqualTo(50)
				.jsonPath("$.total").isEqualTo(55);
		webTestClient.get().uri("/api/chat/conversations?size=50&page=1").exchange()
				.expectStatus().isOk().expectBody().jsonPath("$.items.length()").isEqualTo(5);
		webTestClient.get().uri("/api/chat/conversations?size=51").exchange()
				.expectStatus().isBadRequest()
				.expectBody().jsonPath("$.code").isEqualTo("BAD_REQUEST").jsonPath("$.request_id").exists();
		webTestClient.get().uri("/api/chat/conversations?size=0").exchange().expectStatus().isBadRequest();
		webTestClient.get().uri("/api/chat/conversations?page=-1").exchange().expectStatus().isBadRequest();
		webTestClient.get().uri("/api/chat/feedback?size=51").exchange().expectStatus().isBadRequest();
	}

	@Test
	@DisplayName("메시지 조회: 없는 대화는 404")
	void messagesOfUnknownConversation() {
		webTestClient.get().uri("/api/chat/conversations/{id}/messages", UUID.randomUUID()).exchange()
				.expectStatus().isNotFound()
				.expectBody().jsonPath("$.code").isEqualTo("NOT_FOUND");
	}

	@Test
	@DisplayName("actuator: /actuator/health, liveness, readiness 가 UP")
	void healthProbes() {
		for (String path : List.of("/actuator/health", "/actuator/health/liveness", "/actuator/health/readiness")) {
			webTestClient.get().uri(path).exchange().expectStatus().isOk()
					.expectBody().jsonPath("$.status").isEqualTo("UP");
		}
	}

	private static Conversation withUpdatedAt(Conversation c, OffsetDateTime t) {
		c.setUpdatedAt(t);
		return c;
	}
}
