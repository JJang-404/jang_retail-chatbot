package com.fmc.chat;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * 통합 테스트용 PostgreSQL — 운영과 같은 고정 이미지 {@code postgres:18.7}(versions.lock.md).
 * {@code @ServiceConnection}이 spring.datasource.* 를 컨테이너 주소로 바꾼다. Flyway 가 V1 을 적용하고
 * Hibernate 가 {@code ddl-auto=validate}로 엔티티와 대조한다.
 */
@TestConfiguration(proxyBeanMethods = false)
public class TestcontainersConfiguration {

	public static final String POSTGRES_IMAGE = "postgres:18.7";

	@Bean
	@ServiceConnection
	PostgreSQLContainer postgresContainer() {
		return new PostgreSQLContainer(DockerImageName.parse(POSTGRES_IMAGE)).withDatabaseName("fmc");
	}

}
