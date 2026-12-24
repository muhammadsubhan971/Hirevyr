FROM python:3.12-slim
RUN pip install --no-cache-dir pytest==8.3.4
RUN useradd --uid 1000 --create-home runner
USER runner
WORKDIR /workspace
