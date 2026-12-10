FROM debian:bookworm-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-server \
    && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_*_key*
COPY local/start-target.sh /usr/local/bin/start-target
ENTRYPOINT ["/bin/sh", "/usr/local/bin/start-target"]
