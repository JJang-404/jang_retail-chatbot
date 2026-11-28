package com.fmc.chat.domain;

import java.time.OffsetDateTime;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;

/**
 * {@code chat.conversation} — V1__init.sql 정본에 맞춘 엔티티(ddl-auto=validate).
 *
 * <pre>
 * conversation_id UUID PK | mode VARCHAR(16) operator(FMC 하나, ADR-202) | title VARCHAR(200)
 * created_at TIMESTAMPTZ  | updated_at TIMESTAMPTZ (목록 '최근 순' 정렬 기준)
 * </pre>
 */
@Entity
@Table(schema = "chat", name = "conversation")
public class Conversation {

	@Id
	@GeneratedValue(strategy = GenerationType.UUID)
	@Column(name = "conversation_id", nullable = false, updatable = false)
	private UUID id;

	@Column(name = "mode", nullable = false, length = 16)
	private String mode;

	@Column(name = "title", length = 200)
	private String title;

	@Column(name = "created_at", nullable = false, updatable = false)
	private OffsetDateTime createdAt;

	@Column(name = "updated_at", nullable = false)
	private OffsetDateTime updatedAt;

	protected Conversation() {
	}

	public Conversation(String mode) {
		this.mode = mode;
	}

	@PrePersist
	void onCreate() {
		OffsetDateTime now = OffsetDateTime.now();
		if (createdAt == null) {
			createdAt = now;
		}
		if (updatedAt == null) {
			updatedAt = now;
		}
	}

	/** 새 메시지가 붙을 때 호출 — 관리 화면 '최근 순' 정렬에 쓰인다. */
	public void touch() {
		this.updatedAt = OffsetDateTime.now();
	}

	public UUID getId() {
		return id;
	}

	public String getMode() {
		return mode;
	}

	public String getTitle() {
		return title;
	}

	public void setTitle(String title) {
		this.title = title;
	}

	public OffsetDateTime getCreatedAt() {
		return createdAt;
	}

	public OffsetDateTime getUpdatedAt() {
		return updatedAt;
	}

	/** 테스트·데이터 보정용: 정렬 시각을 직접 지정한다. */
	public void setUpdatedAt(OffsetDateTime updatedAt) {
		this.updatedAt = updatedAt;
	}
}
