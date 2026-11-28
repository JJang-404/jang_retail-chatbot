package com.fmc.chat;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

/**
 * chat-service 진입점 (FMC W1-P4-02, 구성요소 FC-03).
 *
 * <p>출처(J-6): 리테일 실습산출물/1주차/app/services/chat-service 를 복사해 FMC 로 수정(패키지 com.retail.chat → com.fmc.chat).
 *
 * <p>역할: 채팅 스트림 중계(fmc-agent SSE → 브라우저), 대화·메시지·피드백 저장·조회, PII 마스킹, {@code mode=operator},
 * 대화 제목 요약(Spring AI → LiteLLM {@code chat-small}). 소유 데이터는 PostgreSQL {@code chat} 스키마뿐이다.
 *
 * <p>실행: {@code ./gradlew bootRun} (DB_URL·DB_USER·POSTGRES_PASSWORD·AGENT_URL·AI_GATEWAY_URL·LITELLM_MASTER_KEY 등 환경 변수 — README 표).
 */
@SpringBootApplication
@ConfigurationPropertiesScan
public class ChatServiceApplication {

	public static void main(String[] args) {
		SpringApplication.run(ChatServiceApplication.class, args);
	}

}
