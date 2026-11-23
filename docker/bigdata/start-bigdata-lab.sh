
#!/usr/bin/env bash
set -Eeuo pipefail

export JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
export HADOOP_HOME=/opt/hadoop
export HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop
export HIVE_HOME=/opt/hive
export HIVE_CONF_DIR=/opt/hive/conf

export MRJOB_VENV=/opt/mrjob-venv
export MRJOB_PYTHON=/opt/mrjob-venv/bin/python

export PATH="$HIVE_HOME/bin:$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$JAVA_HOME/bin:$PATH"

export HADOOP_LOG_DIR=/tmp/hadoop-logs
export HADOOP_PID_DIR=/tmp/hadoop-pids
export YARN_LOG_DIR=/tmp/yarn-logs
export YARN_PID_DIR="$HADOOP_PID_DIR"

export HDFS_NAMENODE_USER=root
export HDFS_DATANODE_USER=root
export YARN_RESOURCEMANAGER_USER=root
export YARN_NODEMANAGER_USER=root

NN_DIR=/workspace/.hdfs-data/namenode
DN_DIR=/workspace/.hdfs-data/datanode
HIVE_DATA_DIR=/workspace/.hive-data

HIVESERVER2_PID=""

mkdir -p \
    "$NN_DIR" "$DN_DIR" \
    "$HADOOP_LOG_DIR" "$HADOOP_PID_DIR" "$YARN_LOG_DIR" \
    /tmp/yarn-container-logs \
    "$HIVE_DATA_DIR/local" "$HIVE_DATA_DIR/querylog"

# Stop services gracefully when Docker stops this container.
cleanup() {
    echo "Stopping Big Data Lab services..."

    if [[ -n "$HIVESERVER2_PID" ]] && kill -0 "$HIVESERVER2_PID" 2>/dev/null; then
        kill -TERM "$HIVESERVER2_PID" 2>/dev/null || true
        wait "$HIVESERVER2_PID" 2>/dev/null || true
    fi

    yarn --daemon stop nodemanager >/dev/null 2>&1 || true
    yarn --daemon stop resourcemanager >/dev/null 2>&1 || true

    hdfs --daemon stop datanode >/dev/null 2>&1 || true
    hdfs --daemon stop namenode >/dev/null 2>&1 || true
}

trap cleanup EXIT
trap 'exit 0' TERM INT

# Initialize HDFS only for a new student workspace.
# Never reformat existing NameNode data.
if [[ ! -f "$NN_DIR/current/VERSION" ]]; then

    if [[ -n "$(find "$NN_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
        echo "ERROR: NameNode data exists but is not initialized. Refusing to reformat." >&2
        exit 1
    fi

    echo "Initializing HDFS for this student's workspace."

    hdfs namenode -format -force -nonInteractive
fi

# Start HDFS.
hdfs --daemon start namenode
hdfs --daemon start datanode

HDFS_READY=0

for attempt in $(seq 1 60); do

    if hdfs dfsadmin -report > /tmp/hdfs-report.txt 2>&1 \
        && grep -q "Live datanodes (1)" /tmp/hdfs-report.txt; then

        HDFS_READY=1
        break
    fi

    sleep 1
done

if [[ "$HDFS_READY" -ne 1 ]]; then

    echo "ERROR: HDFS did not become ready." >&2

    cat /tmp/hdfs-report.txt 2>/dev/null || true

    for log_file in "$HADOOP_LOG_DIR"/*; do
        if [[ -f "$log_file" ]]; then
            echo "===== $log_file ====="
            tail -n 60 "$log_file" || true
        fi
    done

    exit 1
fi

echo "HDFS is ready. Student data is stored under /workspace/.hdfs-data."

# Wait for HDFS safe mode to finish.
SAFE_READY=0

for attempt in $(seq 1 60); do

    if hdfs dfsadmin -safemode get 2>/dev/null | grep -q "Safe mode is OFF"; then
        SAFE_READY=1
        break
    fi

    sleep 1
done

if [[ "$SAFE_READY" -ne 1 ]]; then
    echo "ERROR: HDFS is still in safe mode; startup stopped." >&2
    exit 1
fi

# Prepare HDFS directories required by Hive and YARN log aggregation.
hdfs dfs -mkdir -p /tmp /user/hive/warehouse /tmp/hive /tmp/logs

hdfs dfs -chmod 1777 /tmp /tmp/logs

hdfs dfs -chmod g+w /user/hive/warehouse /tmp/hive

# Start YARN after HDFS is ready.
yarn --daemon start resourcemanager
yarn --daemon start nodemanager

YARN_READY=0

for attempt in $(seq 1 60); do

    if yarn node -list 2>/dev/null | grep -q "RUNNING"; then
        YARN_READY=1
        break
    fi

    sleep 2
done

if [[ "$YARN_READY" -ne 1 ]]; then

    echo "ERROR: YARN ResourceManager/NodeManager did not become ready." >&2

    yarn node -list -all 2>&1 || true

    for log_file in "$HADOOP_LOG_DIR"/* "$YARN_LOG_DIR"/*; do
        if [[ -f "$log_file" ]]; then
            echo "===== $log_file ====="
            tail -n 80 "$log_file" || true
        fi
    done

    exit 1
fi

echo "YARN is ready. One NodeManager is registered."

# Initialize Hive Derby metastore only on first startup.
if [[ ! -f "$HIVE_DATA_DIR/metastore_db/service.properties" ]]; then

    echo "Initializing Hive metastore schema..."

    "$HIVE_HOME/bin/schematool" -dbType derby -initSchema
fi

echo "Hive metastore initialized."

# Start HiveServer2.
nohup "$HIVE_HOME/bin/hiveserver2" \
    > "$HIVE_DATA_DIR/hiveserver2.log" 2>&1 </dev/null &

HIVESERVER2_PID=$!

HIVESERVER2_READY=0

# Wait up to 120 seconds for HiveServer2.
for attempt in $(seq 1 60); do

    if python3 -c "import socket; s=socket.create_connection(('127.0.0.1', 10000), timeout=1); s.close()" >/dev/null 2>&1; then
        HIVESERVER2_READY=1
        break
    fi

    if ! kill -0 "$HIVESERVER2_PID" 2>/dev/null; then
        echo "ERROR: HiveServer2 failed to start." >&2
        tail -n 100 "$HIVE_DATA_DIR/hiveserver2.log" >&2 || true
        exit 1
    fi

    sleep 2
done

if [[ "$HIVESERVER2_READY" -ne 1 ]]; then
    echo "ERROR: HiveServer2 did not become ready within 120 seconds." >&2
    tail -n 100 "$HIVE_DATA_DIR/hiveserver2.log" >&2 || true
    exit 1
fi

echo "HiveServer2 is ready on port 10000."
echo "MRJob is available at: $MRJOB_PYTHON"

# Keep the container alive.
# Docker stop triggers the cleanup trap.
while true; do
    sleep 3600 &
    wait "$!" || true
done
