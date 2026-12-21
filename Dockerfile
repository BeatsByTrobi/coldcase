FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    # Mounted projects belong to another user. Git needs telling that's fine.
    && git config --system safe.directory '*'
COPY pyproject.toml README.md LICENSE /app/
COPY src /app/src
RUN pip install --no-cache-dir /app && useradd --create-home coldcase \
    && install -d -o coldcase -g coldcase -m 700 /home/coldcase/.coldcase
USER coldcase
EXPOSE 8420
# Plain HTTP inside the container: docker-compose.yml publishes the port to
# this computer only. Put an HTTPS proxy in front before exposing it further.
CMD ["coldcase", "dashboard", "--host", "0.0.0.0", "--allow-http", \
     "--allow-host", "localhost", "--allow-host", "127.0.0.1", "--projects-in", "/projects"]
