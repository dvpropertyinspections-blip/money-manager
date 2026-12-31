# Money manager: Python and nothing else
FROM python:3.13-slim
WORKDIR /srv
COPY server/ server/
COPY app/ app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -c "import ast;ast.parse(open('server/server.py').read())" && chmod -R a+rX /srv
USER 1000:1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s CMD ["python", "server/server.py", "health"]
ENTRYPOINT ["python", "server/server.py"]
