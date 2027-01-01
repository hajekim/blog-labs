FROM python:3.12.8-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    fastapi==0.168.4 \
    pydantic==2.14.4 \
    httpx==0.29.0 \
    pyyaml==6.0.5 \
    numpy==2.5.5 \
    pytest==9.2.0 \
    langchain==1.7.1 \
    langgraph==1.3.6 \
    langgraph-checkpoint==4.4.2 \
    langchain-google-genai==4.6.1

COPY shop_core /app/shop_core
COPY shop_api /app/shop_api
COPY shop_agent /app/shop_agent
COPY shop_data /app/shop_data
COPY okf_customer_bundle /app/okf_customer_bundle
COPY checks /app/checks
