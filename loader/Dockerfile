# Built from the project root (see docker-compose.yml), so it can copy common/.
FROM python:3.13-slim
WORKDIR /app
COPY loader/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common/ common/
COPY loader/*.py ./
CMD ["python", "main.py"]
