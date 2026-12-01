# Built from the project root (see docker-compose.yml), so it can copy common/.
FROM python:3.13-slim
WORKDIR /app
COPY mcp/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common/ common/
COPY mcp/*.py ./
EXPOSE 8000
CMD ["python", "recipe_server.py"]
