package com.fmc.chat;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.FlywayException;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.env.Environment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.postgresql.PostgreSQLContainer;

import com.fmc.chat.domain.Conversation;
import com.fmc.chat.domain.ConversationRepository;
import com.fmc.chat.domain.Message;
import com.fmc.chat.domain.MessageRepository;

/**
 * JPA 엔티티 ↔ Flyway 마이그레이션(V1 = 플랫폼 DDL chat 구간, V2 = executed_sql) 정합성.
 *
 * <p>출처(J-6): 리테일 SchemaValidationTest 복사 후 FMC 로 수정 — V2 반영, 플랫폼 DDL 과의 글자 대조,
 * "플랫폼 V1 이 먼저 적용된 DB" 기준선(baseline) 시험 추가.
 *
 * <p>컨텍스트가 뜬다는 것 자체가 검증이다: Testcontainers postgres:18.7 에 Flyway 가 V1·V2 를 적용한 뒤
 * Hibernate {@code ddl-auto=validate}가 엔티티의 테이블·컬럼·타입을 대조하고, 어긋나면 기동이 실패한다.
 */
class SchemaValidationTest extends IntegrationTestBase {

	/** 서비스 폴더(gradle 테스트 작업 폴더) 기준 플랫폼 DDL 위치. */
	private static final Path PLATFORM_V1 = Path.of("..", "..", "platform", "data", "postgres", "V1__init.sql");
	private static final String CHAT_SECTION = "-- ---------- chat :";

	@Autowired
	Flyway flyway;

	@Autowired
	Environment environment;

	@Autowired
	ConversationRepository conversations;

	@Autowired
	MessageRepository messages;

	@Autowired
	PostgreSQLContainer postgres;

	@Test
	@DisplayName("ddl-auto=validate 로 기동했고, Flyway V1·V2 가 chat 스키마에 적용됐다")
	void flywayAppliedAndHibernateValidated() {
		assertThat(environment.getProperty("spring.jpa.hibernate.ddl-auto")).isEqualTo("validate");
		assertThat(flyway.info().current().getVersion().getVersion()).isEqualTo("2");
		assertThat(jdbc.queryForList("SELECT script FROM chat.flyway_schema_history WHERE success AND version IN ('1','2')"
				+ " ORDER BY installed_rank", String.class))
				.containsExactly("V1__init.sql", "V2__message_executed_sql.sql");
		List<String> tables = jdbc.queryForList("SELECT table_name FROM information_schema.tables "
				+ "WHERE table_schema = 'chat' AND table_name <> 'flyway_schema_history' ORDER BY table_name",
				String.class);
		assertThat(tables).containsExactly("conversation", "feedback", "message");
		assertThat(jdbc.queryForObject("SELECT column_default FROM information_schema.columns "
				+ "WHERE table_schema='chat' AND table_name='conversation' AND column_name='mode'", String.class))
				.contains("operator");
	}

	@Test
	@DisplayName("서비스 V1 의 chat 구간이 플랫폼 DDL(app/platform/data/postgres/V1__init.sql)의 chat 구간과 글자까지 같다")
	void v1MatchesPlatformChatSection() throws IOException {
		assumeTrue(Files.exists(PLATFORM_V1), "플랫폼 DDL 을 찾을 수 없어 건너뜀: " + PLATFORM_V1.toAbsolutePath());
		String platform = Files.readString(PLATFORM_V1);
		String service;
		try (InputStream in = getClass().getResourceAsStream("/db/migration/V1__init.sql")) {
			service = new String(in.readAllBytes(), StandardCharsets.UTF_8);
		}
		assertThat(chatSection(service)).isEqualTo(chatSection(platform));
	}

	@Test
	@DisplayName("플랫폼 V1 이 먼저 적용된 DB(이력 테이블 없음)에서도 기준선 0 → V1(무변경)·V2 가 적용된다")
	void baselineOverPlatformDdl() throws IOException {
		assumeTrue(Files.exists(PLATFORM_V1), "플랫폼 DDL 을 찾을 수 없어 건너뜀: " + PLATFORM_V1.toAbsolutePath());
		String platformDdl = Files.readString(PLATFORM_V1);

		DriverManagerDataSource withBaseline = freshDatabase("pre_applied_ok");
		new JdbcTemplate(withBaseline).execute(platformDdl);
		// application.yaml 과 같은 설정(baseline-on-migrate=true, baseline-version=0)
		Flyway.configure().dataSource(withBaseline).schemas("chat").defaultSchema("chat")
				.locations("classpath:db/migration").baselineOnMigrate(true).baselineVersion("0")
				.load().migrate();
		JdbcTemplate t = new JdbcTemplate(withBaseline);
		assertThat(t.queryForList("SELECT version FROM chat.flyway_schema_history WHERE success ORDER BY installed_rank",
				String.class)).containsExactly("0", "1", "2");
		assertThat(t.queryForObject("SELECT count(*) FROM information_schema.columns WHERE table_schema='chat' "
				+ "AND table_name='message' AND column_name='executed_sql'", Integer.class)).isEqualTo(1);

		// 대조: 기준선 설정이 없으면 Flyway 는 비어 있지 않은 스키마에서 멈춘다(그래서 설정이 필요하다)
		DriverManagerDataSource noBaseline = freshDatabase("pre_applied_fail");
		new JdbcTemplate(noBaseline).execute(platformDdl);
		assertThatThrownBy(() -> Flyway.configure().dataSource(noBaseline).schemas("chat").defaultSchema("chat")
				.locations("classpath:db/migration").load().migrate())
				.isInstanceOf(FlywayException.class);
	}

	@Test
	@DisplayName("JSONB(citations)·TEXT[](route)·executed_sql 매핑이 왕복된다")
	void jsonbArrayAndSqlRoundTrip() {
		Conversation c = conversations.save(new Conversation("operator"));
		String citations = "[{\"type\":\"citation\",\"id\":\"query#1\",\"source_type\":\"query\",\"title\":\"SQL 결과\"}]";
		Message saved = messages.save(Message.assistant(c.getId(), "답", citations,
				List.of("router", "nl2sql_agent", "critic", "responder"), true,
				"SELECT equipment_id FROM ops.alert LIMIT 10", "r".repeat(80), 5, 9));

		Map<String, Object> row = jdbc.queryForMap("SELECT jsonb_typeof(citations) AS t, citations->0->>'id' AS cid,"
				+ " cardinality(route) AS n, route[2] AS second, needs_review, length(request_id) AS rlen, executed_sql"
				+ " FROM chat.message WHERE message_id = ?", saved.getId());
		assertThat(row.get("t")).isEqualTo("array");
		assertThat(row.get("cid")).isEqualTo("query#1");
		assertThat(row.get("n")).isEqualTo(4);
		assertThat(row.get("second")).isEqualTo("nl2sql_agent");
		assertThat(row.get("needs_review")).isEqualTo(true);
		assertThat(row.get("rlen")).isEqualTo(64); // VARCHAR(64)에 맞게 잘림
		assertThat(row.get("executed_sql")).isEqualTo("SELECT equipment_id FROM ops.alert LIMIT 10");

		Message reloaded = messages.findById(saved.getId()).orElseThrow();
		assertThat(reloaded.getRoute()).containsExactly("router", "nl2sql_agent", "critic", "responder");
		assertThat(reloaded.getCitations()).contains("query#1");
		assertThat(reloaded.getExecutedSql()).startsWith("SELECT");
	}

	private static String chatSection(String sql) {
		int at = sql.indexOf(CHAT_SECTION);
		assertThat(at).as("chat 구간 표시줄").isNotNegative();
		return sql.substring(at).strip();
	}

	/** 같은 컨테이너 안에 빈 DB 를 새로 만들어 돌려준다(테스트 DB 와 분리). */
	private DriverManagerDataSource freshDatabase(String name) {
		jdbc.execute("DROP DATABASE IF EXISTS " + name);
		jdbc.execute("CREATE DATABASE " + name);
		String url = "jdbc:postgresql://" + postgres.getHost() + ":" + postgres.getMappedPort(5432) + "/" + name;
		return new DriverManagerDataSource(url, postgres.getUsername(), postgres.getPassword());
	}
}
