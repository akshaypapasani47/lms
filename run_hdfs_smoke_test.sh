#!/usr/bin/env bash
set -euo pipefail

export HADOOP_HOME=/opt/hadoop
export HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop
export HADOOP_LOG_DIR=/tmp/hadoop-hdfs-logs
export HADOOP_PID_DIR=/tmp/hadoop-hdfs-pids
export HDFS_NAMENODE_USER=root
export HDFS_DATANODE_USER=root

mkdir -p "$HADOOP_LOG_DIR" "$HADOOP_PID_DIR"
mkdir -p /tmp/hdfs-smoke/namenode /tmp/hdfs-smoke/datanode

cat > "$HADOOP_CONF_DIR/core-site.xml" <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>fs.defaultFS</name>
        <value>hdfs://localhost:9000</value>
    </property>
</configuration>
XML

cat > "$HADOOP_CONF_DIR/hdfs-site.xml" <<'XML'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>dfs.replication</name>
        <value>1</value>
    </property>
    <property>
        <name>dfs.namenode.name.dir</name>
        <value>file:///tmp/hdfs-smoke/namenode</value>
    </property>
    <property>
        <name>dfs.datanode.data.dir</name>
        <value>file:///tmp/hdfs-smoke/datanode</value>
    </property>
</configuration>
XML

cleanup() {
    hdfs --daemon stop datanode >/dev/null 2>&1 || true
    hdfs --daemon stop namenode >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "===== Formatting temporary HDFS ====="
hdfs namenode -format -force -nonInteractive

echo "===== Starting NameNode ====="
hdfs --daemon start namenode

echo "===== Starting DataNode ====="
hdfs --daemon start datanode

echo "===== Waiting for DataNode ====="
READY=0

for i in $(seq 1 30); do
    hdfs dfsadmin -report > /tmp/hdfs-report.txt 2>&1 || true

    if grep -q "Live datanodes (1)" /tmp/hdfs-report.txt; then
        READY=1
        break
    fi

    sleep 1
done

cat /tmp/hdfs-report.txt

if [ "$READY" -ne 1 ]; then
    echo "HDFS did not become ready. Checking daemon logs..."
    for f in "$HADOOP_LOG_DIR"/*; do
        if [ -f "$f" ]; then
            echo "===== $f ====="
            tail -n 40 "$f"
        fi
    done
    exit 1
fi

echo "===== Writing a file to HDFS ====="
printf '%s\n' 'HDFS is working' 'Big Data Lab test successful' \
    > /tmp/hdfs-input.txt

hdfs dfs -mkdir -p /user/test
hdfs dfs -put /tmp/hdfs-input.txt /user/test/input.txt

echo "===== Listing HDFS files ====="
hdfs dfs -ls /user/test

echo "===== Reading file from HDFS ====="
hdfs dfs -cat /user/test/input.txt

echo "===== HDFS TEST PASSED ====="