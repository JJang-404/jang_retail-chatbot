-- =====================================================================
-- FMC grant_ro.sql  (W1-P3-02 · FC-12 · ADR-204 쓰기 차단의 DB 층)
-- NL2SQL 전용 읽기 전용 역할 fmc_ro.
--   허용: bronze · silver · gold · ops 의 SELECT 만 (FMC-F004-AC2 허용 스키마 4개)
--   금지: chat(대화 기록), public, 모든 쓰기·DDL·시퀀스 사용
--   보조 안전장치(코드 검사기를 대신하지 않음): 기본 읽기 전용 트랜잭션, 문장 제한 5초(FMC-F004-AC3)
--
-- 실행 순서: V1__init.sql 다음, 스키마 소유자(관리 계정)로 실행.
--   psql -v ON_ERROR_STOP=1 -f grant_ro.sql
-- 비밀번호(R-3): 이 파일·명령줄 인자에 쓰지 않는다. 환경변수 FMC_RO_PASSWORD 가 있으면 psql \getenv 로 읽어 설정하고,
--   없으면 비밀번호 없이(로그인 불가 상태로) 둔다. K8s 에서는 Secret → 환경변수로 넣는다.
--   \getenv 는 psql 15 이상(공식 문서 app-psql "\getenv psql_var env_var") — postgres:18.7 이미지의 psql 18 에서 실행 확인(W1-P3-02_검증.md).
-- 다시 실행해도 된다(멱등).
-- =====================================================================

-- 1) 역할: 로그인만, 상속·생성 권한 없음
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fmc_ro') THEN
        CREATE ROLE fmc_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

-- 2) 비밀번호: 환경변수에서만
\getenv fmc_ro_password FMC_RO_PASSWORD
SELECT :{?fmc_ro_password} AS fmc_ro_has_password \gset
\if :fmc_ro_has_password
    ALTER ROLE fmc_ro PASSWORD :'fmc_ro_password';
    \echo 'fmc_ro: 비밀번호를 환경변수에서 설정함(값은 출력하지 않음)'
\else
    \echo 'fmc_ro: FMC_RO_PASSWORD 없음 — 비밀번호 없이 둠(비밀번호 인증으로는 접속 불가)'
\endif
\unset fmc_ro_password

-- 3) 보조 안전장치(역할 기본값)
ALTER ROLE fmc_ro SET default_transaction_read_only = on;
ALTER ROLE fmc_ro SET statement_timeout = '5s';
ALTER ROLE fmc_ro SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE fmc_ro CONNECTION LIMIT 10;

-- 4) DB 접속: 현재 DB 에만
DO $$
BEGIN
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO fmc_ro', current_database());
END
$$;

-- 5) 허용 스키마 4개: USAGE + 테이블 SELECT (이미 있는 것 + 앞으로 이 실행 계정이 만들 것)
GRANT USAGE ON SCHEMA bronze, silver, gold, ops TO fmc_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA bronze, silver, gold, ops TO fmc_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA bronze, silver, gold, ops GRANT SELECT ON TABLES TO fmc_ro;

-- 6) 명시적으로 막는 것(대부분 기본값이 이미 '없음' — 의도를 남기고, 실수로 준 권한을 거둔다)
REVOKE ALL ON SCHEMA chat FROM fmc_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA chat FROM fmc_ro;
REVOKE CREATE ON SCHEMA bronze, silver, gold, ops FROM fmc_ro;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
    ON ALL TABLES IN SCHEMA bronze, silver, gold, ops FROM fmc_ro;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA bronze, silver, gold, ops FROM fmc_ro;
REVOKE CREATE ON SCHEMA public FROM fmc_ro;
