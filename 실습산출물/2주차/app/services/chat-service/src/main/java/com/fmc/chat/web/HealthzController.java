package com.fmc.chat.web;

import java.util.Map;

import org.springframework.boot.availability.ApplicationAvailability;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import io.swagger.v3.oas.annotations.Hidden;

/**
 * {@code GET /healthz} — FMC 서비스 공통 프로브 경로(W1-P4-02 요청 4, 아키텍처설계서 §5 #10).
 *
 * <p>판정은 Spring Boot 가용성 상태의 readiness 와 같다({@code /actuator/health/readiness}와 같은 근거).
 * 준비됨이면 200 {@code {"status":"ok"}}, 트래픽 거부 상태면 503 {@code {"status":"down"}}.
 * DB 연결까지 보는 상세 판정은 actuator 쪽을 쓴다. 계약 chat.yaml 밖의 운영 경로라 OpenAPI 문서에서는 숨긴다.
 *
 * <p>API 확인(R-4): {@code ApplicationAvailability#getReadinessState()}·{@code ReadinessState.ACCEPTING_TRAFFIC} —
 * Spring Boot 레퍼런스 "Application Availability" 절(리테일과 같은 Boot 4.1.2, spring-boot jar 의
 * {@code org.springframework.boot.availability} 패키지로 컴파일 확인).
 */
@RestController
@Hidden
public class HealthzController {

	private final ApplicationAvailability availability;

	public HealthzController(ApplicationAvailability availability) {
		this.availability = availability;
	}

	@GetMapping(path = "/healthz", produces = "application/json")
	public ResponseEntity<Map<String, String>> healthz() {
		boolean ready = availability.getReadinessState() == ReadinessState.ACCEPTING_TRAFFIC;
		return ResponseEntity.status(ready ? HttpStatus.OK : HttpStatus.SERVICE_UNAVAILABLE)
				.body(Map.of("status", ready ? "ok" : "down"));
	}
}
