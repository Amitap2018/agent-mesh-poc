# agent-mesh runner image (public base images). For air-gapped estates use Dockerfile.golden-base.
FROM eclipse-temurin:21-jdk AS jdk

FROM python:3.13-slim-bookworm
ARG MAVEN_VERSION=3.9.9
COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:/opt/maven/bin:$PATH PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends git util-linux ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL https://archive.apache.org/dist/maven/maven-3/${MAVEN_VERSION}/binaries/apache-maven-${MAVEN_VERSION}-bin.tar.gz \
    | tar xz -C /opt && mv /opt/apache-maven-${MAVEN_VERSION} /opt/maven
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
# the org-owned scanner the analysis step runs ($(SONAR_SCANNER)); outside any repo, never from a repo's venv
RUN pip install --no-cache-dir --target /opt/agent-tools/lib "pysonar==1.10.*"
COPY deploy/docker/pysonar-wrapper.sh /opt/agent-tools/pysonar
RUN chmod 755 /opt/agent-tools/pysonar
COPY mesh /app/mesh
RUN useradd --uid 10001 --create-home mesh
USER 10001
WORKDIR /data
ENTRYPOINT ["python", "-m", "mesh"]
CMD ["run", "--config", "/config/mesh.yaml", "--base-dir", "/data"]
