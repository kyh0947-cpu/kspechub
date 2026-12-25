# K-SpecHub MVP v0.1 — 컨테이너 이미지 (FastAPI + Uvicorn)
# 빌드:   docker build -t kspechub .
# 실행:   docker run -p 8000:8000 kspechub          (PORT 를 바꾸려면 -e PORT=10000)
# 확인:   curl -s http://127.0.0.1:8000/health
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# 의존성 먼저 설치(레이어 캐시)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 앱 본체 · 템플릿 · 실측 데이터(data/) 포함 (.dockerignore 로 .venv/__pycache__/logs 제외)
COPY . .
RUN mkdir -p logs && useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'), timeout=3)" || exit 1

# 로컬·클라우드 어디서나 1커맨드 기동 — PORT 환경변수를 따르고 0.0.0.0 에 바인딩
# (python3 -m uvicorn 은 PATH 에 uvicorn 실행 파일이 없어도 동작)
CMD ["sh", "-c", "python3 -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}"]
