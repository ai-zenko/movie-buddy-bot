# TMDB connector for Claude (remote MCP server), e.g. on Google Cloud Run.
FROM python:3.12-slim
WORKDIR /app
COPY requirements-connector.txt .
RUN pip install --no-cache-dir -r requirements-connector.txt
COPY bot/__init__.py bot/tmdb.py bot/
COPY connector/ connector/
ENV PORT=8080
CMD exec uvicorn --factory connector.server:create_app --host 0.0.0.0 --port ${PORT} --no-access-log
