
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --system worker && \
    useradd --system --gid worker worker

COPY workloads/worker.py /app/worker.py

USER worker

ENTRYPOINT ["python", "/app/worker.py"]

CMD ["--type", "inference"]
