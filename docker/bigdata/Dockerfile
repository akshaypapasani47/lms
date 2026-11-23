
# Java 11 runtime retained as a separate Hadoop-compatible runtime.
FROM eclipse-temurin:11-jre AS hadoop_java11

FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# Java 21 for Spark and Hadoop/YARN.
ENV JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
ENV PATH="${JAVA_HOME}/bin:${PATH}"

# PySpark configuration.
ENV PYSPARK_PYTHON=python3
ENV PYSPARK_DRIVER_PYTHON=python3

# Retain separate Java 11 runtime.
COPY --from=hadoop_java11 /opt/java/openjdk /opt/java11


# Hadoop configuration
ENV HADOOP_HOME=/opt/hadoop
ENV HADOOP_COMMON_HOME=/opt/hadoop
ENV HADOOP_HDFS_HOME=/opt/hadoop
ENV HADOOP_MAPRED_HOME=/opt/hadoop
ENV HADOOP_YARN_HOME=/opt/hadoop
ENV HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop

# Hive configuration
ENV HIVE_HOME=/opt/hive
ENV HIVE_CONF_DIR=/opt/hive/conf

# Spark configuration
ENV SPARK_HOME=/usr/local/lib/python3.12/site-packages/pyspark

# Permanent Big Data command PATH
ENV PATH="/opt/hive/bin:/opt/hadoop/bin:/opt/hadoop/sbin:${SPARK_HOME}/bin:${JAVA_HOME}/bin:${PATH}"


# Permanent MRJob environment.
ENV MRJOB_VENV=/opt/mrjob-venv
ENV MRJOB_PYTHON=/opt/mrjob-venv/bin/python

# Install Java 21 and required utilities.
RUN apt-get update && apt-get install -y --no-install-recommends \
    openjdk-21-jdk-headless \
    ca-certificates \
    curl \
    bash \
    procps \
    tini \
    nano \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Download and verify Apache Hadoop 3.4.3.
RUN curl -fsSL \
    https://downloads.apache.org/hadoop/common/hadoop-3.4.3/hadoop-3.4.3.tar.gz \
    -o /tmp/hadoop.tar.gz \
    && echo "e25be7e57b4d3c5bfe83895844321a21d6cf7331266d524d8983c27cf484e576c3d79b3b60d590f8cddecf16229d0e232de2491b1b61b362ee7d67072c7290e1  /tmp/hadoop.tar.gz" \
    | sha512sum -c - \
    && tar -xzf /tmp/hadoop.tar.gz -C /opt \
    && ln -s /opt/hadoop-3.4.3 /opt/hadoop \
    && rm -f /tmp/hadoop.tar.gz

# =====================================================
# PYTHON BIG DATA LIBRARIES
# =====================================================

# Install PySpark separately.
# PySpark is a large download, so use longer timeouts,
# additional retries and persistent pip download caching.

RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install \
    --timeout 600 \
    --retries 20 \
    pyspark==4.0.1


# Install Python data-science and Big Data libraries.
# Keeping this separate allows Docker to reuse the
# completed PySpark installation if a later step fails.

RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install \
    --timeout 300 \
    --retries 10 \
    "pandas>=2.2,<3.0" \
    "numpy>=1.26,<3.0" \
    "pyarrow>=11.0.0" \
    scikit-learn \
    scipy \
    matplotlib \
    seaborn \
    openpyxl

# Install MRJob permanently.
# Setuptools supplies distutils compatibility for Python 3.12.
RUN python3 -m venv "${MRJOB_VENV}" \
    && "${MRJOB_PYTHON}" -m pip install --no-cache-dir \
        "setuptools==84.2.1" \
        "mrjob==0.7.4" \
    && "${MRJOB_PYTHON}" -c \
        "import mrjob, setuptools; from distutils.spawn import find_executable; print('MRJob', mrjob.__version__, 'setuptools', setuptools.__version__, 'distutils OK')"

# Install Apache Hive 4.2.1.
ENV HIVE_HOME=/opt/hive
ENV HIVE_CONF_DIR=/opt/hive/conf
ENV PATH="${HIVE_HOME}/bin:${PATH}"

# =====================================================
# APACHE HIVE 4.2.1 INSTALLATION
# Resumable download with persistent BuildKit cache
# =====================================================

RUN --mount=type=cache,target=/var/cache/hive-download \
    set -eux; \
    HIVE_URL="https://downloads.apache.org/hive/hive-4.2.1/apache-hive-4.2.1-bin.tar.gz"; \
    HIVE_CHECKSUM_URL="${HIVE_URL}.sha256"; \
    HIVE_ARCHIVE="/var/cache/hive-download/apache-hive-4.2.1-bin.tar.gz"; \
    HIVE_CHECKSUM="/var/cache/hive-download/apache-hive-4.2.1-bin.tar.gz.sha256"; \
    \
    echo "========== DOWNLOADING HIVE CHECKSUM =========="; \
    curl -fSL \
      --retry 10 \
      --retry-all-errors \
      --retry-delay 5 \
      --connect-timeout 60 \
      "$HIVE_CHECKSUM_URL" \
      -o "$HIVE_CHECKSUM"; \
    \
    EXPECTED="$(grep -Eo '[0-9a-fA-F]{64}' "$HIVE_CHECKSUM" | head -n 1)"; \
    test -n "$EXPECTED"; \
    \
    echo "========== DOWNLOADING HIVE 4.2.1 =========="; \
    if [ -f "$HIVE_ARCHIVE" ]; then \
        ACTUAL="$(sha256sum "$HIVE_ARCHIVE" | awk '{print $1}')"; \
        if [ "$ACTUAL" = "$EXPECTED" ]; then \
            echo "Existing Hive archive is complete and verified."; \
        else \
            echo "Resuming incomplete Hive download."; \
            curl -fSL \
              --continue-at - \
              --retry 20 \
              --retry-all-errors \
              --retry-delay 10 \
              --connect-timeout 60 \
              "$HIVE_URL" \
              -o "$HIVE_ARCHIVE"; \
        fi; \
    else \
        curl -fSL \
          --continue-at - \
          --retry 20 \
          --retry-all-errors \
          --retry-delay 10 \
          --connect-timeout 60 \
          "$HIVE_URL" \
          -o "$HIVE_ARCHIVE"; \
    fi; \
    \
    echo "========== VERIFYING HIVE CHECKSUM =========="; \
    ACTUAL="$(sha256sum "$HIVE_ARCHIVE" | awk '{print $1}')"; \
    if [ "$EXPECTED" != "$ACTUAL" ]; then \
        echo "ERROR: Hive checksum verification failed."; \
        rm -f "$HIVE_ARCHIVE"; \
        exit 1; \
    fi; \
    \
    echo "Hive archive checksum verified."; \
    \
    echo "========== EXTRACTING HIVE =========="; \
    tar -xzf "$HIVE_ARCHIVE" -C /opt; \
    ln -s /opt/apache-hive-4.2.1-bin /opt/hive; \
    \
    echo "Hive 4.2.1 installation completed."

# =====================================================
# HIVE / HADOOP MAPREDUCE COMPATIBILITY
# =====================================================

# Hive requires Commons Collections 3.x during
# MapReduce execution. Make it available to YARN tasks
# through Hadoop's common library classpath.

RUN cp /opt/hive/lib/commons-collections-3.2.2.jar \
    /opt/hadoop-3.4.3/share/hadoop/common/lib/

# =====================================================
# HIVE / HADOOP MAPREDUCE COMPATIBILITY
# =====================================================

# Make Hive's Commons Collections 3 dependency
# available to Hadoop MapReduce and YARN workers.

RUN set -eux; \
    test -s /opt/hive/lib/commons-collections-3.2.2.jar; \
    cp /opt/hive/lib/commons-collections-3.2.2.jar \
       /opt/hadoop-3.4.3/share/hadoop/common/lib/; \
    test -s /opt/hadoop-3.4.3/share/hadoop/common/lib/commons-collections-3.2.2.jar; \
    cmp -s \
       /opt/hive/lib/commons-collections-3.2.2.jar \
       /opt/hadoop-3.4.3/share/hadoop/common/lib/commons-collections-3.2.2.jar; \
    echo "Hive Commons Collections dependency installed successfully."


# Create student workspace.
RUN mkdir -p /workspace \
    && chmod 777 /workspace

WORKDIR /workspace

EXPOSE 4040

# Configure HDFS, YARN and Hive.
# Student data remains under the persistent /workspace mount.
RUN <<'SHELL'
set -eu

cat > /opt/hadoop/etc/hadoop/core-site.xml <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>fs.defaultFS</name>
        <value>hdfs://localhost:9000</value>
    </property>
</configuration>
XML

cat > /opt/hadoop/etc/hadoop/hdfs-site.xml <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>dfs.replication</name>
        <value>1</value>
    </property>
    <property>
        <name>dfs.namenode.name.dir</name>
        <value>file:///workspace/.hdfs-data/namenode</value>
    </property>
    <property>
        <name>dfs.datanode.data.dir</name>
        <value>file:///workspace/.hdfs-data/datanode</value>
    </property>
    <property>
        <name>dfs.namenode.rpc-address</name>
        <value>localhost:9000</value>
    </property>
</configuration>
XML

cat > /opt/hadoop/etc/hadoop/mapred-site.xml <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>mapreduce.framework.name</name>
        <value>yarn</value>
    </property>
    <property>
        <name>mapreduce.application.classpath</name>
        <value>/opt/hadoop/share/hadoop/mapreduce/*:/opt/hadoop/share/hadoop/mapreduce/lib/*</value>
    </property>
    <property>
        <name>mapreduce.map.resource.memory-mb</name>
        <value>1024</value>
    </property>
    <property>
        <name>mapreduce.reduce.resource.memory-mb</name>
        <value>1024</value>
    </property>
    <property>
        <name>mapreduce.map.java.opts</name>
        <value>-Xmx768m</value>
    </property>
    <property>
        <name>mapreduce.reduce.java.opts</name>
        <value>-Xmx768m</value>
    </property>
    <property>
        <name>yarn.app.mapreduce.am.resource.mb</name>
        <value>512</value>
    </property>
    <property>
        <name>yarn.app.mapreduce.am.command-opts</name>
        <value>-Xmx384m</value>
    </property>
</configuration>
XML

cat > /opt/hadoop/etc/hadoop/yarn-site.xml <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>yarn.resourcemanager.hostname</name>
        <value>localhost</value>
    </property>
    <property>
        <name>yarn.nodemanager.log-dirs</name>
        <value>/tmp/yarn-container-logs</value>
    </property>
    <property>
        <name>yarn.nodemanager.aux-services</name>
        <value>mapreduce_shuffle</value>
    </property>
    <property>
        <name>yarn.nodemanager.env-whitelist</name>
        <value>JAVA_HOME,HADOOP_COMMON_HOME,HADOOP_HDFS_HOME,HADOOP_CONF_DIR,CLASSPATH_PREPEND_DISTCACHE,HADOOP_YARN_HOME,HADOOP_HOME,PATH,LANG,TZ,HADOOP_MAPRED_HOME</value>
    </property>
    <property>
        <name>yarn.nodemanager.resource.memory-mb</name>
        <value>2048</value>
    </property>
    <property>
        <name>yarn.nodemanager.resource.cpu-vcores</name>
        <value>2</value>
    </property>
    <property>
        <name>yarn.scheduler.minimum-allocation-mb</name>
        <value>256</value>
    </property>
    <property>
        <name>yarn.scheduler.maximum-allocation-mb</name>
        <value>2048</value>
    </property>
    <property>
        <name>yarn.scheduler.maximum-allocation-vcores</name>
        <value>2</value>
    </property>
    <property>
        <name>yarn.nodemanager.vmem-check-enabled</name>
        <value>false</value>
    </property>
    <property>
        <name>yarn.log-aggregation-enable</name>
        <value>true</value>
    </property>
    <property>
        <name>yarn.nodemanager.remote-app-log-dir</name>
        <value>/tmp/logs</value>
    </property>
    <property>
        <name>yarn.nodemanager.remote-app-log-dir-suffix</name>
        <value>logs</value>
    </property>
    <property>
        <name>yarn.log-aggregation.retain-seconds</name>
        <value>86400</value>
    </property>
</configuration>
XML

cat > /opt/hive/conf/hive-site.xml <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>javax.jdo.option.ConnectionURL</name>
        <value>jdbc:derby:/workspace/.hive-data/metastore_db;create=true</value>
    </property>
    <property>
        <name>hive.metastore.warehouse.dir</name>
        <value>hdfs://localhost:9000/user/hive/warehouse</value>
    </property>
    <property>
        <name>hive.execution.engine</name>
        <value>mr</value>
    </property>
    <property>
        <name>hive.exec.scratchdir</name>
        <value>hdfs://localhost:9000/tmp/hive</value>
    </property>
    <property>
        <name>hive.exec.local.scratchdir</name>
        <value>/workspace/.hive-data/local</value>
    </property>
    <property>
        <name>hive.querylog.location</name>
        <value>/workspace/.hive-data/querylog</value>
    </property>
    <property>
        <name>hive.server2.enable.doAs</name>
        <value>false</value>
    </property>
</configuration>
XML
SHELL

# Copy Big Data startup script
COPY docker/bigdata/start-bigdata-lab.sh /usr/local/bin/start-bigdata-lab.sh

# Normalize Windows line endings, remove UTF-8 BOM,
# ensure Linux-compatible Bash shebang and executable permission.
RUN python3 -c 'from pathlib import Path; p=Path("/usr/local/bin/start-bigdata-lab.sh"); b=p.read_bytes(); b=b.removeprefix(bytes.fromhex("efbbbf")).replace(bytes.fromhex("0d0a"), bytes([10])).replace(bytes([13]), bytes([10])); p.write_bytes(b if b.startswith(b"#!") else b"#!/usr/bin/env bash\n"+b)' \
    && chmod 0755 /usr/local/bin/start-bigdata-lab.sh

# Keep the default container alive.
# Django must explicitly launch start-bigdata-lab.sh for BIG_DATA labs.
CMD ["sh", "-c", "while true; do sleep 3600; done"]
