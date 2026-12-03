# Built from the project root (see docker-compose.yml), so it can copy common/ later.
FROM python:3.13-slim
WORKDIR /app
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api/*.py ./
EXPOSE 8000
CMD ["uvicorn", "chat_api:create_app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
