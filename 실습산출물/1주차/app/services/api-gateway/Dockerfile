# api-gateway 컨테이너 이미지 (FMC W1-P4-02, 이미지 빌드·적재는 W1-P6)
# 출처(J-6): 리테일 실습산출물/1주차/app/services/api-gateway/Dockerfile 복사(이미지 이름만 바꿈)
# 빌드 컨텍스트 = 이 서비스 폴더:  docker build -t fmc/api-gateway:0.1.0 .
# 베이스 이미지 태그는 0주차 versions.lock.md 고정값(R-1). latest 금지.

# ── 1단계: 빌드 (JDK) ────────────────────────────────────────────────
FROM eclipse-temurin:21.0.13_9-jdk-noble AS build
WORKDIR /workspace

# Gradle wrapper·빌드 스크립트를 먼저 복사해 의존성 다운로드 레이어를 캐시한다
COPY gradlew settings.gradle build.gradle ./
COPY gradle ./gradle
RUN chmod +x gradlew && ./gradlew --no-daemon dependencies > /dev/null

# 소스 복사 후 실행 jar만 만든다(테스트는 CI·로컬 ./gradlew test에서 수행)
COPY src ./src
RUN ./gradlew --no-daemon bootJar -x test \
 && cp build/libs/api-gateway-*.jar /workspace/app.jar

# ── 2단계: 실행 (JRE, 비루트) ─────────────────────────────────────────
FROM eclipse-temurin:21.0.13_9-jre-noble
WORKDIR /app

# 고정 UID/GID의 비루트 사용자(K8s securityContext runAsNonRoot·runAsUser: 10001 과 맞춘다)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=build --chown=app:app /workspace/app.jar /app/app.jar

USER 10001:10001

ENV SERVER_PORT=8080 \
    JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75.0 -XX:+ExitOnOutOfMemoryError"
EXPOSE 8080

# 헬스 확인은 K8s 프로브(/actuator/health/liveness, /readiness)가 맡는다(JRE 이미지에 curl 의존 안 함)
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
