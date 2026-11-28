package com.fmc.chat;

import org.springframework.boot.SpringApplication;

/** 로컬 개발용: Testcontainers PostgreSQL 을 붙여 앱을 띄운다({@code ./gradlew bootTestRun}). */
public class TestChatServiceApplication {

	public static void main(String[] args) {
		SpringApplication.from(ChatServiceApplication::main).with(TestcontainersConfiguration.class).run(args);
	}

}
