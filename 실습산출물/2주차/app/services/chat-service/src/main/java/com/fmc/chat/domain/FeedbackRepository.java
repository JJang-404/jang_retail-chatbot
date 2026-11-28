package com.fmc.chat.domain;

import java.util.UUID;

import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

/** 피드백 목록(최근 순, rating 필터). */
public interface FeedbackRepository extends JpaRepository<Feedback, UUID> {

	Page<Feedback> findByRating(String rating, Pageable pageable);
}
