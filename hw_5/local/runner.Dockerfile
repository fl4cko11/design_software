FROM maven:3.9.9-eclipse-temurin-17
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/ansible \
    && /opt/ansible/bin/pip install --no-cache-dir ansible-core==2.19.0
ENV PATH="/opt/ansible/bin:$PATH" \
    MAVEN_OPTS="-Xmx192m -XX:ActiveProcessorCount=1" \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /work/hw_5
CMD ["sleep", "infinity"]
