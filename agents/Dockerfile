FROM python:3.11-slim
WORKDIR /agents
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system --uid 10001 --no-create-home app
USER app
CMD ["python", "support_agent.py", "Qué es MCP"]
