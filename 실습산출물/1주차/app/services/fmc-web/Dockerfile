# fmc-web(Vue3) 운영 이미지 — FMC W1-P4-05. 빌드 컨텍스트 = 이 폴더(app/services/fmc-web).
# 출처: 실습산출물/1주차/app/services/web/Dockerfile (리테일, J-6 복사 — 이미지 이름·빌드 인자만 바꿈)
#   docker build -t fmc/fmc-web:0.1.0 .
#   docker run --rm -p 8088:8080 fmc/fmc-web:0.1.0   → http://localhost:8088 , /healthz
# 이미지 버전은 0주차 versions.lock.md 기준선(node:22.23.5-alpine3.24, nginx:1.31.8-alpine).

# ── 1단계: 빌드(vue-tsc 타입 검사 + vite build) ─────────────────────────
FROM node:22.23.5-alpine3.24 AS build
WORKDIR /app
# 의존성 층을 먼저 만들어 소스만 바뀌면 npm ci 를 다시 하지 않게 한다
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# 운영 빌드는 실제 API(VITE_MOCK=false)가 기본. 목업 이미지가 필요하면 --build-arg VITE_MOCK=true
ARG VITE_MOCK=false
ARG VITE_POLL_MS=10000
ENV VITE_MOCK=${VITE_MOCK} VITE_POLL_MS=${VITE_POLL_MS}
RUN npm run build

# ── 2단계: 정적 서빙(nginx, 비루트) ──────────────────────────────────────
FROM nginx:1.31.8-alpine
# 기본 설정을 비루트용 설정(8080 listen, pid·임시 경로 /tmp)으로 교체하고 기본 서버 블록 제거
COPY nginx.conf /etc/nginx/nginx.conf
RUN rm -f /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
# 이미지에 이미 있는 nginx 사용자(UID/GID 101). K8s runAsNonRoot 가 확인할 수 있게 숫자로 지정
USER 101:101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
CMD ["nginx", "-g", "daemon off;"]
