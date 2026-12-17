FROM python:3.12-slim
WORKDIR /app
COPY __init__.py engine.py rules.json shop_server.py team.html /app/cloud/store/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8080
CMD ["python", "-m", "cloud.store.shop_server"]
