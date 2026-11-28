package com.fmc.chat.domain;

import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;

/**
 * {@code chat.message} — 질문(user)과 답변(assistant)을 한 테이블에 시간순으로 둔다(리테일 AC-FR15-2).
 *
 * <ul>
 *   <li>{@code citations JSONB}: citation 이벤트 data JSON 을 배열로 그대로 저장. 엔티티에서는 JSON 문자열로 다룬다.</li>
 *   <li>{@code route TEXT[]}: 지나간 노드 목록.</li>
 *   <li>{@code request_id VARCHAR(64)}: X-Request-Id. 64자를 넘으면 잘라 저장한다.</li>
 *   <li>{@code executed_sql TEXT}(V2): done.sql — F2 에서 실행한 SQL 1개(FMC-F004-AC1). 없으면 NULL.</li>
 * </ul>
 * 출처(J-6): 리테일 {@code com.retail.chat.domain.Message} 복사 후 executed_sql 추가.
 */
@Entity
@Table(schema = "chat", name = "message")
public class Message {

	public static final String ROLE_USER = "user";
	public static final String ROLE_ASSISTANT = "assistant";

	@Id
	@GeneratedValue(strategy = GenerationType.UUID)
	@Column(name = "message_id", nullable = false, updatable = false)
	private UUID id;

	// 연관 매핑 대신 FK 값만 둔다: 메시지 조회가 대화 단위라 지연 로딩이 필요 없다.
	@Column(name = "conversation_id", nullable = false, updatable = false)
	private UUID conversationId;

	@Column(name = "role", nullable = false, length = 16)
	private String role;

	@Column(name = "content", nullable = false, columnDefinition = "text")
	private String content;

	@JdbcTypeCode(SqlTypes.JSON)
	@Column(name = "citations", nullable = false, columnDefinition = "jsonb")
	private String citations = "[]";

	@JdbcTypeCode(SqlTypes.ARRAY)
	@Column(name = "route", nullable = false, columnDefinition = "text[]")
	private List<String> route = new ArrayList<>();

	@Column(name = "needs_review", nullable = false)
	private boolean needsReview;

	@Column(name = "request_id", length = 64)
	private String requestId;

	@Column(name = "executed_sql", columnDefinition = "text")
	private String executedSql;

	@Column(name = "ttft_ms")
	private Integer ttftMs;

	@Column(name = "total_ms")
	private Integer totalMs;

	@Column(name = "created_at", nullable = false, updatable = false)
	private OffsetDateTime createdAt;

	protected Message() {
	}

	private Message(UUID conversationId, String role, String content, String requestId) {
		this.conversationId = conversationId;
		this.role = role;
		this.content = content;
		this.requestId = truncate(requestId, 64);
	}

	/** 사용자 질문. content 는 호출 측에서 이미 마스킹한 값이어야 한다(리테일 NFR-05). */
	public static Message user(UUID conversationId, String maskedContent, String requestId) {
		return new Message(conversationId, ROLE_USER, maskedContent, requestId);
	}

	/** 답변(done 수신 시 저장, 리테일 AC-FR15-1). */
	public static Message assistant(UUID conversationId, String content, String citationsJson, List<String> route,
			boolean needsReview, String executedSql, String requestId, Integer ttftMs, Integer totalMs) {
		Message m = new Message(conversationId, ROLE_ASSISTANT, content, requestId);
		m.citations = citationsJson == null ? "[]" : citationsJson;
		m.route = route == null ? new ArrayList<>() : new ArrayList<>(route);
		m.needsReview = needsReview;
		m.executedSql = executedSql;
		m.ttftMs = ttftMs;
		m.totalMs = totalMs;
		return m;
	}

	@PrePersist
	void onCreate() {
		if (createdAt == null) {
			createdAt = OffsetDateTime.now();
		}
	}

	private static String truncate(String s, int max) {
		return s == null || s.length() <= max ? s : s.substring(0, max);
	}

	public UUID getId() {
		return id;
	}

	public UUID getConversationId() {
		return conversationId;
	}

	public String getRole() {
		return role;
	}

	public String getContent() {
		return content;
	}

	public String getCitations() {
		return citations;
	}

	public List<String> getRoute() {
		return route;
	}

	public boolean isNeedsReview() {
		return needsReview;
	}

	public String getExecutedSql() {
		return executedSql;
	}

	public String getRequestId() {
		return requestId;
	}

	public Integer getTtftMs() {
		return ttftMs;
	}

	public Integer getTotalMs() {
		return totalMs;
	}

	public OffsetDateTime getCreatedAt() {
		return createdAt;
	}
}
