FROM python:3.11-slim
WORKDIR /agents
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "support_agent.py", "Qué es MCP"]
