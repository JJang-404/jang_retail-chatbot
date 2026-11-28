// 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/src/main/java/com/retail/gateway/ApiGatewayApplication.java 복사 → 패키지 com.fmc.gateway (FMC W1-P4-02)
// ── 이 파일 한눈에 ──
// api-gateway 프로그램을 켜는 "시작 버튼" 파일이다.
// 서버를 실행하면 가장 먼저 이 파일의 main 이 불리고, Spring Boot(자바 서버를 쉽게 만드는 프레임워크)가
// 나머지 부품(RequestIdWebFilter·GatewayErrorHandler)과 설정 파일(application.yml)을 찾아 조립한다.
// 실제 길 안내(라우팅) 규칙은 코드가 아니라 application.yml 에 적혀 있다.

// package(이 파일이 속한 폴더 이름표): com/fmc/gateway 폴더에 있다는 뜻
package com.fmc.gateway;

// import(다른 곳에 만들어 둔 기능을 가져다 쓰겠다는 선언): 서버를 실제로 기동하는 기능
import org.springframework.boot.SpringApplication;
// import: "이 클래스가 Spring Boot 앱의 출발점"이라고 표시하는 어노테이션을 가져온다
import org.springframework.boot.autoconfigure.SpringBootApplication;

/**
 * api-gateway 진입점.
 *
 * <p>브라우저(web) → 백엔드 사용자 트래픽의 단일 관문이다(ADR-001). 라우팅 규칙은
 * {@code application.yml}의 {@code spring.cloud.gateway.server.webflux.routes}에,
 * 요청 ID·오류 JSON은 {@link RequestIdWebFilter}·{@link GatewayErrorHandler}에 있다.
 */
// 어노테이션(@로 시작하는 표시 — 프레임워크에 주는 안내표): 여기서부터 같은 폴더의 부품을 자동으로 찾아 조립하라는 뜻
@SpringBootApplication
// class(코드 묶음 단위) 선언: 이름은 ApiGatewayApplication, public 은 "다른 곳에서도 쓸 수 있음"
public class ApiGatewayApplication {

	// main 메서드(메서드 = 이름 붙은 동작 묶음): 프로그램을 실행하면 자바가 가장 먼저 부르는 곳. args 는 실행할 때 넘긴 옵션
	public static void main(String[] args) {
		// Spring Boot 에게 이 클래스를 기준으로 서버를 켜 달라고 요청한다(포트 8080에서 요청을 받기 시작)
		SpringApplication.run(ApiGatewayApplication.class, args);
	} // ← main 메서드 끝

} // ← 클래스 끝
