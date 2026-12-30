FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src BASSOON_DB=/data/bassoon.sqlite
WORKDIR /app
COPY src/ /app/src/
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('BASSOON_PORT','8080')+'/healthz',timeout=3).read()"
ENTRYPOINT ["python", "-m", "bassoon"]
CMD ["serve"]

