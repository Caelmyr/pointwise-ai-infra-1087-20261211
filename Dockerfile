FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
COPY src ./src
EXPOSE 22320
CMD ["python", "-m", "rolltally", "--db", "/app/var/receiving.sqlite", "serve", "--host", "0.0.0.0", "--port", "22320"]
