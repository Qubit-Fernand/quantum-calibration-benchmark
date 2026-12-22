FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254
RUN pip install --no-cache-dir numpy==2.4.6 scipy==1.17.1
RUN useradd --create-home agent && useradd --system --user-group qcal \
    && install -d -o agent -g agent /app \
    && install -d -m 0700 -o qcal -g qcal /private \
    && install -d -m 0750 -g qcal /opt/qcal \
    && test -x /usr/bin/setpriv
COPY simulator/ /opt/qcal/
RUN chown -R root:qcal /opt/qcal && chmod -R u=rwX,g=rX,o= /opt/qcal
COPY client/measurement.py /app/
WORKDIR /app
HEALTHCHECK --interval=3s --timeout=3s --retries=20 CMD ["python", "-I", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
ENTRYPOINT ["/usr/bin/setpriv", "--reuid=qcal", "--regid=qcal", "--init-groups", "--no-new-privs", "python", "-I", "-u", "/opt/qcal/server.py"]
