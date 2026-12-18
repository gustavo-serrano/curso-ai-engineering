FROM python:3.12-slim
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY data ./data
RUN useradd --create-home service && mkdir -p storage reports && chown -R service:service /service
USER service
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8077", "--no-access-log"]
