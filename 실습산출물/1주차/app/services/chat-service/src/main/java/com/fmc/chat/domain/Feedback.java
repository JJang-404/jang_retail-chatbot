package com.fmc.chat.domain;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * {@code chat.feedback} — 메시지당 1건, message_id 가 기본키라 재평가는 덮어쓰기(리테일 AC-FR16-1).
 */
@Entity
@Table(schema = "chat", name = "feedback")
public class Feedback {

	@Id
	@Column(name = "message_id", nullable = false, updatable = false)
	private UUID messageId;

	@Column(name = "rating", nullable = false, length = 8)
	private String rating;

	@Column(name = "reason", length = 500)
	private String reason;

	@Column(name = "updated_at", nullable = false)
	private OffsetDateTime updatedAt;

	protected Feedback() {
	}

	public Feedback(UUID messageId) {
		this.messageId = messageId;
	}

	/** 평가값·사유를 마지막 값으로 덮어쓴다. */
	public void overwrite(String rating, String reason) {
		this.rating = rating;
		this.reason = reason;
		this.updatedAt = OffsetDateTime.now();
	}

	public UUID getMessageId() {
		return messageId;
	}

	public String getRating() {
		return rating;
	}

	public String getReason() {
		return reason;
	}

	public OffsetDateTime getUpdatedAt() {
		return updatedAt;
	}
}
