from pathlib import Path
from datetime import datetime
import re
import sys

ROOT = Path.cwd()
services_path = ROOT / "virtuallab" / "services.py"
dockerfile_path = ROOT / "docker" / "bigdata" / "Dockerfile"

if not services_path.is_file() or not dockerfile_path.is_file():
    print("ERROR: Run this script from the Django project root (the folder containing virtuallab/ and docker/).")
    sys.exit(1)

services = services_path.read_text(encoding="utf-8")
dockerfile = dockerfile_path.read_text(encoding="utf-8")

# Back up both source files before writing anything.
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
services_backup = services_path.with_name(f"services.py.bak_hdfs_{stamp}")
docker_backup = dockerfile_path.with_name(f"Dockerfile.bak_hdfs_{stamp}")

new_docker_block = r'''# Per-student single-node HDFS configuration. The data lives in the mounted /workspace.
RUN cat > /opt/hadoop/etc/hadoop/core-site.xml <<'EOF'
<?xml version="1.0"?>
<configuration>
    <property>
        <name>fs.defaultFS</name>
        <value>hdfs://localhost:9000</value>
    </property>
</configuration>
EOF

RUN cat > /opt/hadoop/etc/hadoop/hdfs-site.xml <<'EOF'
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
EOF

RUN cat > /usr/local/bin/start-bigdata-lab.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

export HADOOP_LOG_DIR=/tmp/hadoop-logs
export HADOOP_PID_DIR=/tmp/hadoop-pids
export HDFS_NAMENODE_USER=root
export HDFS_DATANODE_USER=root

NN_DIR=/workspace/.hdfs-data/namenode
mkdir -p "$NN_DIR" /workspace/.hdfs-data/datanode "$HADOOP_LOG_DIR" "$HADOOP_PID_DIR"

cleanup() {
    hdfs --daemon stop datanode >/dev/null 2>&1 || true
    hdfs --daemon stop namenode >/dev/null 2>&1 || true
}
trap 'cleanup; exit 0' TERM INT

if [ ! -f "$NN_DIR/current/VERSION" ]; then
    if [ -n "$(find "$NN_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
        echo "ERROR: NameNode directory has files but no current/VERSION; refusing to reformat HDFS." >&2
        exit 1
    fi
    echo "Formatting NameNode storage for this student's new workspace."
    hdfs namenode -format -force -nonInteractive
fi

hdfs --daemon start namenode
hdfs --daemon start datanode

READY=0
for _ in $(seq 1 60); do
    if hdfs dfsadmin -report > /tmp/hdfs-startup-report.txt 2>&1 \
        && grep -q "Live datanodes (1)" /tmp/hdfs-startup-report.txt; then
        READY=1
        break
    fi
    sleep 1
done

if [ "$READY" -ne 1 ]; then
    echo "ERROR: HDFS did not become ready within 60 seconds." >&2
    cat /tmp/hdfs-startup-report.txt 2>/dev/null || true
    for log_file in "$HADOOP_LOG_DIR"/*; do
        if [ -f "$log_file" ]; then
            echo "===== $log_file ====="
            tail -n 60 "$log_file" || true
        fi
    done
    exit 1
fi

echo "HDFS is ready. One DataNode is live; student HDFS data is stored under /workspace/.hdfs-data."

while true; do
    sleep 3600 &
    wait $! || true
done
EOF
RUN chmod 0755 /usr/local/bin/start-bigdata-lab.sh
'''

# Patch Dockerfile by inserting configuration before the final sleep CMD.
if "/usr/local/bin/start-bigdata-lab.sh" not in dockerfile:
    cmd_pattern = re.compile(r'(?m)^CMD \["sh", "-c", "while true; do sleep 3600; done"\]\s*$')
    match = cmd_pattern.search(dockerfile)
    if not match:
        print('ERROR: Could not locate the expected final sleep CMD in docker/bigdata/Dockerfile. No files were changed.')
        sys.exit(2)
    dockerfile = dockerfile[:match.start()] + new_docker_block + "\n" + dockerfile[match.start():]

# Patch the container startup branch so only BIG_DATA starts HDFS daemons.
start_search = services.find("# Container command for the selected lab type")
start_marker = '            if lab.lab_type == "AI":'
start = services.find(start_marker, start_search)
end = services.find("            # Create container", start)
if start < 0 or end < 0:
    print('ERROR: Could not locate the known lab startup branch in virtuallab/services.py. No files were changed.')
    sys.exit(3)

new_startup = '''            if lab.lab_type == "AI":
                # Generate a unique token for this student's AI environment.
                jupyter_token = secrets.token_urlsafe(32)

                container_command = [
                    "jupyter",
                    "lab",
                    "--ip=0.0.0.0",
                    "--port=8888",
                    "--no-browser",
                    "--ServerApp.allow_root=True",
                    "--ServerApp.root_dir=/workspace",
                    f"--IdentityProvider.token={jupyter_token}",
                ]
                container_ports = None
            elif lab.lab_type == "BIG_DATA":
                # Start this student's HDFS automatically; HDFS data persists in /workspace.
                container_command = ["/usr/local/bin/start-bigdata-lab.sh"]
                container_ports = None
            else:
                container_command = [
                    "/bin/sh",
                    "-c",
                    "while true; do sleep 3600; done",
                ]
                container_ports = None


            # -------------------------------------------------

'''
services = services[:start] + new_startup + services[end:]

# Add shlex to the module imports.
if not re.search(r'(?m)^import shlex\s*$', services):
    secrets_import = re.search(r'(?m)^import secrets\s*$', services)
    if secrets_import:
        pos = secrets_import.end()
        services = services[:pos] + "\nimport shlex" + services[pos:]
    else:
        # Preserve a future import if one exists; otherwise place it at the file start.
        future_imports = list(re.finditer(r'(?m)^from __future__ import .*$', services))
        if future_imports:
            pos = future_imports[-1].end()
            services = services[:pos] + "\nimport shlex" + services[pos:]
        else:
            services = "import shlex\n" + services

# Add a strict Big Data command validator; commands are executed as argv, never through a shell.
helper_marker = "    @staticmethod\n    def execute_command(\n"
helper_block = '''    @staticmethod
    def _validate_bigdata_command(command):
        """Return a safe argv list for supported Hadoop/HDFS commands, else None."""
        try:
            parts = shlex.split(command, posix=True)
        except ValueError:
            return None

        if not parts:
            return None

        if parts in (
            ["hadoop", "version"],
            ["hdfs", "version"],
            ["hdfs", "dfsadmin", "-report"],
        ):
            return parts

        if len(parts) >= 3 and parts[:2] == ["hdfs", "dfs"]:
            minimum_tokens = {
                "-ls": 3,
                "-mkdir": 4,
                "-put": 5,
                "-copyFromLocal": 5,
                "-get": 5,
                "-copyToLocal": 5,
                "-cat": 4,
                "-head": 4,
                "-tail": 4,
                "-du": 4,
                "-count": 4,
                "-stat": 4,
                "-test": 5,
                "-rm": 4,
                "-rmdir": 4,
                "-cp": 5,
                "-mv": 5,
                "-touchz": 4,
                "-appendToFile": 5,
                "-getmerge": 5,
            }
            operation = parts[2]
            if operation in minimum_tokens and len(parts) >= minimum_tokens[operation]:
                return parts

        examples_jar = (
            "/opt/hadoop/share/hadoop/mapreduce/"
            "hadoop-mapreduce-examples-3.4.3.jar"
        )
        if (
            len(parts) >= 6
            and parts[0:3] == ["hadoop", "jar", examples_jar]
            and parts[3] == "wordcount"
        ):
            return parts

        return None

'''
if "def _validate_bigdata_command(command):" not in services:
    if helper_marker not in services:
        print('ERROR: Could not locate execute_command() to add the Big Data validator. No files were changed.')
        sys.exit(4)
    services = services.replace(helper_marker, helper_block + helper_marker, 1)

# Compute the validated argv only for BIG_DATA environments.
lab_type_marker = '''        lab_type = getattr(
            environment.lab,
            "lab_type",
            "",
        )

        # HPC keeps its existing Linux shell execution.
'''
lab_type_replacement = '''        lab_type = getattr(
            environment.lab,
            "lab_type",
            "",
        )

        bigdata_command = (
            VirtualLabTerminalService._validate_bigdata_command(command)
            if lab_type == "BIG_DATA"
            else None
        )

        # HPC keeps its existing Linux shell execution.
'''
if "bigdata_command = (" not in services:
    if lab_type_marker not in services:
        print('ERROR: Could not locate the lab_type dispatch marker. No files were changed.')
        sys.exit(5)
    services = services.replace(lab_type_marker, lab_type_replacement, 1)

# Add the Big Data Hadoop/HDFS argv dispatch before validated Python execution.
python_comment = "        # Run a validated Python script from /workspace.\n"
bigdata_dispatch = '''        elif lab_type == "BIG_DATA" and bigdata_command:
            exec_command = [
                "/usr/bin/timeout",
                "120s",
                *bigdata_command,
            ]

'''
if 'elif lab_type == "BIG_DATA" and bigdata_command:' not in services:
    if python_comment not in services:
        print('ERROR: Could not locate the Python execution section. No files were changed.')
        sys.exit(6)
    services = services.replace(python_comment, bigdata_dispatch + python_comment, 1)

# Remove the second (duplicate) dispatch block that overwrote BIG_DATA's 120s timeout.
dup_start_marker = '''        if command in (
            VirtualLabTerminalService
            .ALLOWED_SIMPLE_COMMANDS
        ):
'''
execute_start = services.find("    def execute_command(")
dup_start = services.find(dup_start_marker, execute_start)
if dup_start >= 0:
    try_marker = "        try:\n\n            result = container.exec_run("
    dup_end = services.find(try_marker, dup_start)
    if dup_end < 0:
        print('ERROR: Found the duplicate terminal dispatch but could not locate exec_run() after it. No files were changed.')
        sys.exit(7)
    services = services[:dup_start] + services[dup_end:]

# Ensure the final code contains exactly the expected terminal markers.
if 'elif lab_type == "BIG_DATA" and bigdata_command:' not in services:
    print('ERROR: Big Data terminal dispatch validation failed. No files were changed.')
    sys.exit(8)
if "def _validate_bigdata_command(command):" not in services:
    print('ERROR: Big Data validator validation failed. No files were changed.')
    sys.exit(9)

# Write backups then updated files.
services_backup.write_text(services_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
docker_backup.write_text(dockerfile_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
services_path.write_text(services, encoding="utf-8", newline="\n")
dockerfile_path.write_text(dockerfile, encoding="utf-8", newline="\n")

print("Patched Big Data HDFS integration only.")
print(f"Backup: {services_backup}")
print(f"Backup: {docker_backup}")
print("Changed:")
print("  - Big Data Docker image now has persistent HDFS config and startup script.")
print("  - BIG_DATA containers launch HDFS automatically; other lab startup branches are unchanged.")
print("  - Big Data terminal accepts a strict set of HDFS commands and Hadoop's WordCount example.")
print("  - Removed the duplicate terminal dispatch that overwrote the Big Data script timeout.")
