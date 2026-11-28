# chat-service 이미지 (FMC W1-P4-02) — 출처(J-6): 리테일 실습산출물/1주차/app/services/chat-service/Dockerfile 복사
# 빌드 컨텍스트 = 이 서비스 폴더:  docker build -t fmc/chat-service:0.1.0 .
# 기준 이미지는 실습산출물/0주차/versions.lock.md 에 고정된 태그(R-1).

# ---- 1단계: 빌드 (JDK) ----
FROM eclipse-temurin:21.0.13_9-jdk-noble AS build
WORKDIR /workspace

# 의존성 캐시 층: 빌드 정의만 먼저 복사해 소스 변경 시 의존성 다운로드를 재사용
COPY gradlew settings.gradle build.gradle ./
COPY gradle ./gradle
RUN chmod +x gradlew && ./gradlew --no-daemon dependencies > /dev/null

COPY src ./src
# 테스트는 Testcontainers(도커)가 필요하므로 이미지 빌드 밖에서 ./gradlew test 로 돌린다.
RUN ./gradlew --no-daemon bootJar -x test \
    && mkdir -p /workspace/app \
    && cp build/libs/chat-service-*.jar /workspace/app/app.jar \
    && cd /workspace/app && java -Djarmode=tools -jar app.jar extract --layers --launcher --destination extracted

# ---- 2단계: 실행 (JRE, 비루트) ----
FROM eclipse-temurin:21.0.13_9-jre-noble
WORKDIR /app

# 고정 UID/GID 10001 비루트 사용자 (K8s securityContext.runAsNonRoot 와 맞춘다)
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

# Spring Boot 레이어 순서대로 복사(자주 바뀌는 application 층이 마지막)
COPY --from=build --chown=app:app /workspace/app/extracted/dependencies/ ./
COPY --from=build --chown=app:app /workspace/app/extracted/spring-boot-loader/ ./
COPY --from=build --chown=app:app /workspace/app/extracted/snapshot-dependencies/ ./
COPY --from=build --chown=app:app /workspace/app/extracted/application/ ./

USER 10001:10001
EXPOSE 8081

# 컨테이너 메모리 비율로 힙 결정. 비밀은 환경 변수(K8s Secret)로만 주입한다(R-3).
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75 -XX:+ExitOnOutOfMemoryError"
ENTRYPOINT ["java", "org.springframework.boot.loader.launch.JarLauncher"]
