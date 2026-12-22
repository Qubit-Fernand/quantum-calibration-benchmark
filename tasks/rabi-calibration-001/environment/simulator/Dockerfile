FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254
WORKDIR /srv
RUN pip install --no-cache-dir numpy==2.4.6 scipy==1.17.1
COPY benchmarks/ benchmarks/
COPY rabi/ rabi/
COPY server.py .
CMD ["python", "-u", "server.py"]
