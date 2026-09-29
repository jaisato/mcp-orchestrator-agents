FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system --uid 10001 --no-create-home app
USER app
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8092"]
