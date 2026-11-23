import json
import threading
import time
import shlex
import uuid
from pathlib import Path
import re
import docker
from docker.errors import DockerException, NotFound

from channels.generic.websocket import WebsocketConsumer

from .models import VirtualLab, LabSession
from .services import (
    VirtualLabEnvironmentService,
    VirtualLabSessionService,
)


class VirtualLabTerminalConsumer(WebsocketConsumer):
    """Persistent interactive Docker terminal for a Virtual Lab session."""

    def connect(self):
        self.client = None
        self.container = None
        self.docker_socket = None
        self.exec_id = None
        self.reader_thread = None
        self.running = False
        self.last_activity = time.time()

        self.user = self.scope.get("user")
        self.lab_id = self.scope["url_route"]["kwargs"]["lab_id"]

        if not self.user or not self.user.is_authenticated:
            self.close(code=4001)
            return

        try:
            self.lab = VirtualLab.objects.get(
                id=self.lab_id,
                status="ACTIVE",
            )

            self.session = (
                LabSession.objects
                .select_related("lab", "environment")
                .filter(
                    student=self.user,
                    lab=self.lab,
                    status="ACTIVE",
                )
                .first()
            )

            if not self.session:
                self.close(code=4003)
                return

            self.environment = self.session.environment

            if not self.environment:
                self.close(code=4004)
                return

                        # Recover the environment before opening the terminal.
            try:
                self.environment = (
                    VirtualLabEnvironmentService
                    .provision_environment(self.environment)
                )
            except Exception as exc:
                print(
                    "VIRTUAL LAB TERMINAL RECOVERY ERROR:",
                    exc,
                )
                self.close(code=4009)
                return

            self.client = docker.from_env()
            self.client.ping()

            self.container = self.client.containers.get(
                self.environment.container_id
            )
            self.container.reload()

            if self.container.status != "running":
                self.close(code=4007)
                return

            self.accept()
            self.create_shell()
            self.running = True
            self.touch_session()

            self.send(
                text_data=json.dumps(
                    {
                        "type": "connected",
                        "lab": self.lab.name,
                        "container": self.container.name,
                        "workspace": "/workspace",
                    }
                )
            )

            self.reader_thread = threading.Thread(
                target=self.read_output,
                daemon=True,
            )
            self.reader_thread.start()

        except VirtualLab.DoesNotExist:
            self.close(code=4004)

        except NotFound:
            self.close(code=4008)

        except DockerException as exc:
            print("VIRTUAL LAB DOCKER ERROR:", exc)
            self.close(code=4009)

        except Exception as exc:
            print("VIRTUAL LAB TERMINAL ERROR:", exc)
            try:
                self.send(
                    text_data=json.dumps(
                        {
                            "type": "error",
                            "message": str(exc),
                        }
                    )
                )
            except Exception:
                pass
            self.close(code=4010)

    def create_shell(self):
        """Create a real interactive bash process with a PTY."""
        username = self.scope["user"].get_username()

        # Keep the username safe for terminal prompt display
        username = re.sub(r"[^a-zA-Z0-9_.-]", "_", username)
        self.exec_id = self.client.api.exec_create(
            self.container.id,
            cmd=[
                "/bin/bash",
                "--noprofile",
                "--norc",
                "-c",
                'cd /workspace && '
                'printf \'PS1="%s"\\n\' "$LMS_PROMPT" '
                '> "/tmp/lms-terminal-{username}.bashrc" && '
                'exec /bin/bash --noprofile '
                '--rcfile "/tmp/lms-terminal-{username}.bashrc" -i',
            ],
            stdin=True,
            tty=True,
            environment={
                "LMS_PROMPT": f"{username}@bigdata-lab:\\w$ ",
                "TERM": "xterm-256color",
                "COLORTERM": "truecolor",
                "PATH": "/opt/hive/bin:/opt/hadoop/bin:/opt/hadoop/sbin:/usr/lib/jvm/java-21-openjdk-amd64/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin",
                "JAVA_HOME": "/usr/lib/jvm/java-21-openjdk-amd64",
                "HADOOP_HOME": "/opt/hadoop",
                "HADOOP_COMMON_HOME": "/opt/hadoop",
                "HADOOP_HDFS_HOME": "/opt/hadoop",
                "HADOOP_MAPRED_HOME": "/opt/hadoop",
                "HADOOP_YARN_HOME": "/opt/hadoop",
                "HADOOP_CONF_DIR": "/opt/hadoop/etc/hadoop",
                "HIVE_HOME": "/opt/hive",
                "HIVE_CONF_DIR": "/opt/hive/conf",
                "MRJOB_VENV": "/opt/mrjob-venv",
                "MRJOB_PYTHON": "/opt/mrjob-venv/bin/python",
                "PYSPARK_PYTHON": "python3",
                "PYSPARK_DRIVER_PYTHON": "python3",
            },
        )["Id"]

        self.docker_socket = self.client.api.exec_start(
            self.exec_id,
            tty=True,
            socket=True,
            detach=False,
        )

    def receive(self, text_data):
        self.last_activity = time.time()

        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            self.send_to_shell(text_data)
            return

        if data.get("type") == "input":
            terminal_input = data.get("data", "")
            if terminal_input:
                self.send_to_shell(terminal_input)
                self.touch_session()
            return

        if data.get("type") == "resize":
            try:
                cols = max(20, int(data.get("cols", 120)))
                rows = max(5, int(data.get("rows", 30)))
                self.resize_terminal(cols, rows)
            except (TypeError, ValueError):
                pass
            return

        if data.get("type") == "heartbeat":
            self.touch_session()

    def send_to_shell(self, data):
        if not self.docker_socket:
            return

        try:
            self.docker_socket.send(
                data.encode("utf-8", errors="ignore")
            )
        except Exception as exc:
            print("TERMINAL INPUT ERROR:", exc)
            self.close()

    def resize_terminal(self, cols, rows):
        if not self.exec_id or not self.client:
            return

        try:
            self.client.api.exec_resize(
                self.exec_id,
                height=rows,
                width=cols,
            )
        except Exception as exc:
            print("TERMINAL RESIZE ERROR:", exc)

    def read_output(self):
        while self.running:
            try:
                output = self.docker_socket.recv(8192)

                if not output:
                    break

                if isinstance(output, bytes):
                    output = output.decode(
                        "utf-8",
                        errors="replace",
                    )

                self.send(
                    text_data=json.dumps(
                        {
                            "type": "output",
                            "data": output,
                        }
                    )
                )

            except Exception as exc:
                print("TERMINAL OUTPUT ERROR:", exc)
                break

        self.running = False

    def touch_session(self):
        try:
            if self.session:
                self.session = VirtualLabSessionService.touch_session(
                    self.session
                )
        except Exception as exc:
            print("SESSION TOUCH ERROR:", exc)

    def disconnect(self, close_code):
        self.running = False

        print(
            "VIRTUAL LAB TERMINAL DISCONNECTED:",
            close_code,
        )

        try:
            if self.docker_socket:
                self.docker_socket.close()
        except Exception:
            pass

        try:
            if self.client:
                self.client.close()
        except Exception:
            pass



class VirtualLabCodeRunnerConsumer(WebsocketConsumer):
    """
    Interactive code execution WebSocket.

    The browser sends:
        - program path
        - current editor content
        - keyboard input

    Docker sends:
        - live stdout/stderr
        - process completion
    """

    SUPPORTED_EXTENSIONS = {
        ".py",
        ".java",
        ".c",
        ".cpp",
        ".cc",
        ".cxx",
        ".sh",
    }

    def connect(self):
        self.client = None
        self.container = None
        self.docker_socket = None
        self.exec_id = None
        self.reader_thread = None
        self.running = False
        self.session = None
        self.environment = None
        self.last_activity = time.time()

        self.user = self.scope.get("user")
        self.lab_id = self.scope["url_route"]["kwargs"]["lab_id"]

        if not self.user or not self.user.is_authenticated:
            self.close(code=4001)
            return

        try:
            self.lab = VirtualLab.objects.get(
                id=self.lab_id,
                status="ACTIVE",
            )

            self.session = (
                LabSession.objects
                .select_related("lab", "environment")
                .filter(
                    student=self.user,
                    lab=self.lab,
                    status="ACTIVE",
                )
                .first()
            )

            if not self.session:
                self.close(code=4003)
                return

            self.environment = self.session.environment

            if not self.environment:
                self.close(code=4004)
                return

                        # Recover the environment before opening the code runner.
            try:
                self.environment = (
                    VirtualLabEnvironmentService
                    .provision_environment(self.environment)
                )
            except Exception as exc:
                print(
                    "VIRTUAL LAB CODE RUNNER RECOVERY ERROR:",
                    exc,
                )
                self.close(code=4009)
                return

            self.client = docker.from_env()
            self.client.ping()

            self.container = self.client.containers.get(
                self.environment.container_id
            )

            self.container.reload()

            if self.container.status != "running":
                self.close(code=4007)
                return

            self.accept()

            self.send(
                text_data=json.dumps({
                    "type": "connected",
                    "lab": self.lab.name,
                })
            )

        except VirtualLab.DoesNotExist:
            self.close(code=4004)

        except NotFound:
            self.close(code=4008)

        except DockerException as exc:
            print(
                "VIRTUAL LAB CODE RUNNER DOCKER ERROR:",
                exc,
            )
            self.close(code=4009)

        except Exception as exc:
            print(
                "VIRTUAL LAB CODE RUNNER ERROR:",
                exc,
            )

            try:
                self.send(
                    text_data=json.dumps({
                        "type": "error",
                        "message": str(exc),
                    })
                )
            except Exception:
                pass

            self.close(code=4010)

    # =========================================================
    # RECEIVE MESSAGES FROM BROWSER
    # =========================================================

    def receive(self, text_data):
        self.last_activity = time.time()

        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        message_type = data.get("type")

        # -----------------------------------------------------
        # START PROGRAM
        # -----------------------------------------------------

        if message_type == "start":
            if self.running:
                self.send_error(
                    "A program is already running."
                )
                return

            path = str(
                data.get("path", "")
            ).strip()

            content = data.get(
                "content",
                "",
            )

            if not isinstance(content, str):
                self.send_error(
                    "Invalid program content."
                )
                return
 
            try:
                execution_mode = data.get("execution_mode", "normal")
                mpi_processes = data.get("mpi_processes", 4)
                openmp_threads = data.get("openmp_threads", 4)

                hdfs_input_path = data.get("hdfs_input_path", "")
                hdfs_output_path = data.get("hdfs_output_path", "")
                streaming_mapper_path = data.get("streaming_mapper_path", "")
                streaming_reducer_path = data.get("streaming_reducer_path", "")
                streaming_combiner_path = data.get("streaming_combiner_path", "")
                mapreduce_reducers = data.get("mapreduce_reducers", 1)

                self.start_program(
                    path,
                    content,
                    mpi_processes=mpi_processes,
                    execution_mode=execution_mode,
                    openmp_threads=openmp_threads,
                    hdfs_input_path=hdfs_input_path,
                    hdfs_output_path=hdfs_output_path,
                    streaming_mapper_path=streaming_mapper_path,
                    streaming_reducer_path=streaming_reducer_path,
                    streaming_combiner_path=streaming_combiner_path,
                    mapreduce_reducers=mapreduce_reducers,
                )

            except Exception as exc:
                self.send_error(str(exc))


            return

        # -----------------------------------------------------
        # PROGRAM INPUT
        # -----------------------------------------------------

        if message_type == "input":
            program_input = data.get(
                "data",
                "",
            )

            if program_input:
                self.send_to_process(
                    program_input
                )

            return

        # -----------------------------------------------------
        # STOP PROGRAM
        # -----------------------------------------------------

        if message_type == "stop":
            self.stop_program()
            return

        # -----------------------------------------------------
        # HEARTBEAT
        # -----------------------------------------------------

        if message_type == "heartbeat":
            self.touch_session()

    # =========================================================
    # START PROGRAM
    # =========================================================

    def start_program(
        self,
        relative_path,
        content,
        mpi_processes=4,
        execution_mode="normal",
        openmp_threads=4,
        hdfs_input_path="",
        hdfs_output_path="",
        streaming_mapper_path="",
        streaming_reducer_path="",
        streaming_combiner_path="",
        mapreduce_reducers=1,
    ):

        lab_type = getattr(self.lab, "lab_type", "")

        is_hpc_lab = lab_type == "HPC"
        is_big_data_lab = lab_type == "BIG_DATA"

        allowed_modes = {
            "normal",
            "mpi",
            "openmp",
            "mapreduce",   # Native Hadoop Java MapReduce API
            "streaming",   # Hadoop Streaming: Python or shell mapper/reducer
            "mrjob",       # Python MRJob framework, including multi-step jobs
        }

        if not isinstance(execution_mode, str):
            raise ValueError("Invalid execution mode.")

        execution_mode = execution_mode.lower().strip()

        if execution_mode not in allowed_modes:
            raise ValueError("Unsupported execution mode.")

        if is_hpc_lab:
            if execution_mode in {"mapreduce", "streaming", "mrjob"}:
                raise ValueError(
                    "Hadoop MapReduce, Streaming and MRJob are available only in Big Data Lab."
                )

        elif is_big_data_lab:
            if execution_mode in {"mpi", "openmp"}:
                raise ValueError(
                    "MPI and OpenMP modes are available only in HPC Lab."
                )

        else:
            execution_mode = "normal"

        try:
            mpi_processes = int(mpi_processes)
            openmp_threads = int(openmp_threads)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Process and thread counts must be integers."
            ) from exc

        if mpi_processes not in {1, 2, 4, 8}:
            raise ValueError("Choose 1, 2, 4, or 8 MPI processes.")

        if openmp_threads not in {1, 2, 4, 8}:
            raise ValueError("Choose 1, 2, 4, or 8 OpenMP threads.")
        # Validate MPI process count received from the browser.
        allowed_mpi_processes = {1, 2, 4, 8}

        if (
            isinstance(mpi_processes, bool)
            or not isinstance(mpi_processes, int)
            or mpi_processes not in allowed_mpi_processes
        ):
            raise ValueError(
                "MPI process count must be 1, 2, 4, or 8."
            )

        relative_path = relative_path.replace(
            "\\",
            "/",
        ).strip()

        if not relative_path:
            raise ValueError(
                "No program file was selected."
            )

        extension = (
            Path(relative_path)
            .suffix
            .lower()
        )

        
        if extension not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(
                "This file type cannot be executed."
            )

        # Resolve the student workspace once. All submitted program paths
        # must remain inside this workspace before they are used by Docker.
        workspace = Path(
            self.environment.workspace_path
        ).resolve()

        hadoop_modes = {"mapreduce", "streaming", "mrjob"}

        def validate_hdfs_path(value, field_name):
            if not isinstance(value, str):
                raise ValueError(f"{field_name} must be a valid HDFS path.")

            value = value.strip()

            if (
                len(value) > 512
                or not value.startswith("/user/")
                or value.endswith("/")
            ):
                raise ValueError(
                    f"{field_name} must be an absolute path under /user/."
                )

            components = value.split("/")[2:]
            allowed_characters = (
                "abcdefghijklmnopqrstuvwxyz"
                "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                "0123456789_.-"
            )

            if not components or any(
                not component
                or component in {".", ".."}
                or any(character not in allowed_characters for character in component)
                for component in components
            ):
                raise ValueError(
                    f"{field_name} contains invalid HDFS path characters."
                )

            return value

        def resolve_streaming_script(value, field_name, required=True):
            if not isinstance(value, str):
                raise ValueError(f"{field_name} must be a workspace-relative file path.")

            value = value.strip().replace("\\", "/")
            if not value and not required:
                return None
            if not value or value.startswith("/"):
                raise ValueError(f"{field_name} must be a workspace-relative file path.")

            candidate = (workspace / value).resolve()
            try:
                candidate.relative_to(workspace)
            except ValueError as exc:
                raise ValueError(f"{field_name} must stay inside /workspace.") from exc

            if not candidate.is_file():
                raise ValueError(f"{field_name} was not found: {value}")

            if candidate.suffix.lower() not in {".py", ".sh"}:
                raise ValueError(f"{field_name} must be a .py or .sh file.")

            # Hadoop Streaming uses commas and # to parse -files aliases.
            if any(ch in value for ch in [",", "#", "\n", "\r"]):
                raise ValueError(f"{field_name} contains an unsupported character.")

            return value

        if execution_mode in hadoop_modes:
            if not is_big_data_lab:
                raise ValueError(
                    "Hadoop execution modes are available only in Big Data Lab."
                )

            hdfs_input_path = validate_hdfs_path(
                hdfs_input_path, "HDFS input path"
            )
            hdfs_output_path = validate_hdfs_path(
                hdfs_output_path, "HDFS output path"
            )

            if (
                hdfs_input_path == hdfs_output_path
                or hdfs_output_path.startswith(hdfs_input_path + "/")
                or hdfs_input_path.startswith(hdfs_output_path + "/")
            ):
                raise ValueError(
                    "HDFS input and output paths must be separate."
                )

        if execution_mode == "mapreduce" and extension != ".java":
            raise ValueError(
                "Native Hadoop MapReduce mode requires a Java source file."
            )

        if execution_mode == "mrjob" and extension != ".py":
            raise ValueError("MRJob mode requires a Python .py file.")

        streaming_mapper_relative = None
        streaming_reducer_relative = None
        streaming_combiner_relative = None

        if execution_mode == "streaming":
            if extension not in {".py", ".sh"}:
                raise ValueError(
                    "Hadoop Streaming mode requires a .py or .sh editor file."
                )

            streaming_mapper_relative = resolve_streaming_script(
                streaming_mapper_path, "Mapper script"
            )
            streaming_reducer_relative = resolve_streaming_script(
                streaming_reducer_path, "Reducer script"
            )
            streaming_combiner_relative = resolve_streaming_script(
                streaming_combiner_path, "Combiner script", required=False
            )

            if isinstance(mapreduce_reducers, bool):
                raise ValueError("Reducer count must be 1, 2, or 4.")
            try:
                mapreduce_reducers = int(mapreduce_reducers)
            except (TypeError, ValueError) as exc:
                raise ValueError("Reducer count must be 1, 2, or 4.") from exc
            if mapreduce_reducers not in {1, 2, 4}:
                raise ValueError("Reducer count must be 1, 2, or 4.")

        # Hadoop scripts are executed in a single-node YARN environment.
        # The same command prefix is used in each Hadoop execution branch.
        hadoop_environment = (
            "export HADOOP_HOME=/opt/hadoop-3.4.3; "
            'export HADOOP_CONF_DIR="$HADOOP_HOME/etc/hadoop"; '
            'export PATH="$HADOOP_HOME/bin:$HADOOP_HOME/sbin:$PATH"; '
            "unset HADOOP_PREFIX; "
        )

        if (
            is_hpc_lab
            and execution_mode != "normal"
            and extension != ".c"
        ):
            raise ValueError(
                "MPI and OpenMP modes require a C source file."
            )

        

        requested_file = (
            workspace / relative_path
        ).resolve()

        try:
            requested_file.relative_to(
                workspace
            )
        except ValueError as exc:
            raise ValueError(
                "Invalid file path."
            ) from exc

        if not requested_file.parent.exists():
            raise ValueError(
                "Program directory does not exist."
            )

        # -----------------------------------------------------
        # SAVE CURRENT EDITOR CONTENT
        # -----------------------------------------------------

        # Normalize Windows / Mac line endings
        # so Linux programs receive standard Unix LF endings.
        normalized_content = (
            content
            .replace("\r\n", "\n")
            .replace("\r", "\n")
        )

        requested_file.write_text(
            normalized_content,
            encoding="utf-8",
            newline="\n",
        )

        container_file = (
            "/workspace/"
            + relative_path
        )

        quoted_file = shlex.quote(
            container_file
        )

        # -----------------------------------------------------
        # BUILD EXECUTION COMMAND
        # -----------------------------------------------------

        def build_streaming_command():
            stage_dir = "/tmp/vlab_streaming_" + uuid.uuid4().hex
            mapper_source = "/workspace/" + streaming_mapper_relative
            reducer_source = "/workspace/" + streaming_reducer_relative
            mapper_ext = Path(streaming_mapper_relative).suffix.lower()
            reducer_ext = Path(streaming_reducer_relative).suffix.lower()
            mapper_alias = "mapper" + mapper_ext
            reducer_alias = "reducer" + reducer_ext

            copy_commands = [
                f"mkdir -p {shlex.quote(stage_dir)}",
                f"cp {shlex.quote(mapper_source)} {shlex.quote(stage_dir + '/' + mapper_alias)}",
                f"cp {shlex.quote(reducer_source)} {shlex.quote(stage_dir + '/' + reducer_alias)}",
            ]
            distributed_files = [mapper_alias, reducer_alias]

            mapper_executable = "python3" if mapper_ext == ".py" else "bash"
            reducer_executable = "python3" if reducer_ext == ".py" else "bash"
            mapper_command = f"{mapper_executable} {mapper_alias} mapper"
            reducer_command = f"{reducer_executable} {reducer_alias} reducer"

            streaming_args = [
                "hadoop", "jar",
                "/opt/hadoop-3.4.3/share/hadoop/tools/lib/hadoop-streaming-3.4.3.jar",
                "-D", f"mapreduce.job.reduces={mapreduce_reducers}",
            ]

            # Teaching configuration:
            # Allow the Combiner to participate with a single spill.
            if streaming_combiner_relative:
                streaming_args.extend([
                    "-D",
                    "mapreduce.map.combine.minspills=1",
                ])

            if streaming_combiner_relative:
                combiner_source = "/workspace/" + streaming_combiner_relative
                combiner_ext = Path(streaming_combiner_relative).suffix.lower()
                combiner_alias = "combiner" + combiner_ext
                copy_commands.append(
                    f"cp {shlex.quote(combiner_source)} {shlex.quote(stage_dir + '/' + combiner_alias)}"
                )
                distributed_files.append(combiner_alias)
                combiner_executable = "python3" if combiner_ext == ".py" else "bash"
                combiner_command = f"{combiner_executable} {combiner_alias} combiner"
            else:
                combiner_command = None

            streaming_args.extend([
                "-files", ",".join(distributed_files),
                "-mapper", mapper_command,
            ])
            if combiner_command:
                streaming_args.extend(["-combiner", combiner_command])
            streaming_args.extend([
                "-reducer", reducer_command,
                "-input", hdfs_input_path,
                "-output", hdfs_output_path,
            ])

            rendered_streaming_args = " ".join(
                shlex.quote(str(argument)) for argument in streaming_args
            )

            shell = (
                "set -eu; "
                + hadoop_environment
                + f"if ! hdfs dfs -test -e {shlex.quote(hdfs_input_path)}; then "
                + f"echo {shlex.quote('HDFS input path not found: ' + hdfs_input_path)} >&2; exit 2; fi; "
                + f"if hdfs dfs -test -e {shlex.quote(hdfs_output_path)}; then "
                + f"echo {shlex.quote('HDFS output already exists: ' + hdfs_output_path)} >&2; "
                + "echo 'Choose a new HDFS output path.' >&2; exit 2; fi; "
                + "; ".join(copy_commands)
                + f"; cd {shlex.quote(stage_dir)}; "
                + "echo 'Submitting Hadoop Streaming job to YARN...'; "
                + "/usr/bin/timeout 300s "
                + rendered_streaming_args
            )
            return ["/bin/sh", "-c", shell]

        if extension == ".py":

            if execution_mode == "streaming":
                command = build_streaming_command()

            elif execution_mode == "mrjob":
                quoted_input_path = shlex.quote(hdfs_input_path)
                quoted_output_path = shlex.quote(hdfs_output_path)
                hdfs_input_uri = shlex.quote("hdfs://localhost:9000" + hdfs_input_path)
                streaming_jar = shlex.quote(
                    "/opt/hadoop-3.4.3/share/hadoop/tools/lib/hadoop-streaming-3.4.3.jar"
                )

                shell = (
                    "set -eu; "
                    + hadoop_environment
                    + "cd /workspace; "
                    + "if [ -x /opt/mrjob-venv/bin/python ]; then "
                    + "MRJOB_PYTHON=/opt/mrjob-venv/bin/python; "
                    + "elif [ -x /tmp/mrjob-venv/bin/python ]; then "
                    + "MRJOB_PYTHON=/tmp/mrjob-venv/bin/python; "
                    + "else echo 'MRJob is not installed in this lab image.' >&2; exit 127; fi; "
                    + f"if ! hdfs dfs -test -e {quoted_input_path}; then "
                    + f"echo {shlex.quote('HDFS input path not found: ' + hdfs_input_path)} >&2; exit 2; fi; "
                    + f"if hdfs dfs -test -e {quoted_output_path}; then "
                    + f"echo {shlex.quote('HDFS output already exists: ' + hdfs_output_path)} >&2; "
                    + "echo 'Choose a new HDFS output path.' >&2; exit 2; fi; "
                    + "echo 'Submitting MRJob workflow to Hadoop YARN...'; "
                    + '/usr/bin/timeout 300s "$MRJOB_PYTHON" '
                    + f"{quoted_file} "
                    + "--runner=hadoop "
                    + '--python-bin "$MRJOB_PYTHON" '
                    + '--task-python-bin "$MRJOB_PYTHON" '
                    + f"--hadoop-streaming-jar {streaming_jar} "
                    + f"--output-dir {quoted_output_path} "
                    + f"{hdfs_input_uri}"
                )
                command = ["/bin/sh", "-c", shell]

            else:
                command = [
                    "/bin/sh",
                    "-c",
                    (
                        "cd /workspace && "
                        "exec python3 "
                        f"{quoted_file}"
                    ),
                ]

        elif extension == ".java":

            class_name = requested_file.stem

            if not class_name.isidentifier():
                raise ValueError(
                    "Java filename must contain a valid Java class name."
                )

            # -------------------------------------------------
            # HADOOP MAPREDUCE EXECUTION
            # -------------------------------------------------

            if execution_mode == "mapreduce":

                container_parent = container_file.rsplit("/", 1)[0]

                build_root = (
                    container_parent
                    + "/mapreduce_builds/"
                    + f"{class_name}_{uuid.uuid4().hex[:8]}"
                )

                classes_dir = build_root + "/classes"
                jar_path = build_root + "/" + class_name + ".jar"

                quoted_classes_dir = shlex.quote(classes_dir)
                quoted_jar_path = shlex.quote(jar_path)

                quoted_input_path = shlex.quote(hdfs_input_path)
                quoted_output_path = shlex.quote(hdfs_output_path)

                command = [
                    "/bin/sh",
                    "-c",
                    (
                        "set -eu; "
                        + hadoop_environment
                        + (
                            # Create build directory.
                            f"mkdir -p {quoted_classes_dir}; "

                            # Verify HDFS input exists.
                            f"if ! hdfs dfs -test -e {quoted_input_path}; then "
                            f"echo {shlex.quote('HDFS input path not found: ' + hdfs_input_path)} >&2; "
                            "exit 2; "
                            "fi; "

                            # Do not overwrite previous HDFS output.
                            f"if hdfs dfs -test -e {quoted_output_path}; then "
                            f"echo {shlex.quote('HDFS output already exists: ' + hdfs_output_path)} >&2; "
                            "echo 'Choose a new HDFS output path.' >&2; "
                            "exit 2; "
                            "fi; "

                            # Compile with Hadoop libraries.
                            "echo 'Compiling Hadoop MapReduce Java program...'; "

                            "javac "
                            '-classpath "$(hadoop classpath)" '
                            f"-d {quoted_classes_dir} "
                            f"{quoted_file} && "

                            # Package the compiled classes.
                            "echo 'Creating Hadoop JAR...'; "

                            f"jar -cf {quoted_jar_path} "
                            f"-C {quoted_classes_dir} . && "

                            f"echo {shlex.quote('Created JAR: ' + jar_path)} && "

                            # Execute the MapReduce job.
                            "echo 'Starting Hadoop MapReduce job...'; "

                            "exec /usr/bin/timeout 300s "
                            f"hadoop jar {quoted_jar_path} "
                            f"{shlex.quote(class_name)} "
                            f"{quoted_input_path} "
                            f"{quoted_output_path}"
                        )
                    ),
                ]

            # -------------------------------------------------
            # NORMAL JAVA EXECUTION
            # -------------------------------------------------

            else:

                java_output_dir = (
                    "/tmp/"
                    + f"vlab_java_{uuid.uuid4().hex}"
                )

                command = [
                    "/bin/sh",
                    "-c",
                    (
                        "mkdir -p "
                        f"{shlex.quote(java_output_dir)} && "

                        "javac "
                        "-d "
                        f"{shlex.quote(java_output_dir)} "
                        f"{quoted_file} && "

                        "exec /usr/bin/timeout "
                        "10 "
                        "java "
                        "-cp "
                        f"{shlex.quote(java_output_dir)} "
                        f"{shlex.quote(class_name)}"
                    ),
                ]

        
        
        elif extension == ".c":

            
            output_file = (
                "/tmp/"
                + f"vlab_c_{uuid.uuid4().hex}"
            )

            if execution_mode == "mpi":

                command = [
                    "/bin/sh",
                    "-c",
                    (
                        f"mpicc {quoted_file} "
                        f"-o {shlex.quote(output_file)} && "
                        "exec /usr/bin/timeout 30s "
                        f"mpirun --allow-run-as-root "
                        f"-np {mpi_processes} "
                        f"{shlex.quote(output_file)}"
                    ),
                ]

            elif execution_mode == "openmp":

                command = [
                    "/bin/sh",
                    "-c",
                    (
                        f"gcc -fopenmp {quoted_file} "
                        f"-o {shlex.quote(output_file)} && "
                        f"OMP_NUM_THREADS={openmp_threads} "
                        "exec /usr/bin/timeout 30s "
                        f"{shlex.quote(output_file)}"
                    ),
                ]

            else:

                # Normal mode preserves ordinary C execution.
                command = [
                    "/bin/sh",
                    "-c",
                    (
                        f"gcc {quoted_file} "
                        f"-o {shlex.quote(output_file)} && "
                        f"exec {shlex.quote(output_file)}"
                    ),
                ]



        elif extension in {
            ".cpp",
            ".cc",
            ".cxx",
        }:

            output_file = (
                "/tmp/"
                + f"vlab_cpp_{uuid.uuid4().hex}"
            )

            command = [
                "/bin/sh",
                "-c",
                (
                    f"g++ {quoted_file} "
                    f"-o {shlex.quote(output_file)} && "
                    f"exec {shlex.quote(output_file)}"
                ),
            ]

        elif extension == ".sh":

            if execution_mode == "streaming":
                command = build_streaming_command()
            else:
                command = [
                    "/bin/sh",
                    "-c",
                    (
                        "cd /workspace && "
                        "exec /bin/bash "
                        f"{quoted_file}"
                    ),
                ]

        else:
            raise ValueError(
                "Unsupported executable file."
            )

        # -----------------------------------------------------
        # CREATE INTERACTIVE DOCKER EXEC
        # -----------------------------------------------------

        self.exec_id = self.client.api.exec_create(
            self.container.id,
            cmd=command,
            stdin=True,
            tty=True,
            environment={
                "TERM": "xterm-256color",
                "COLORTERM": "truecolor",
            },
        )["Id"]

        self.docker_socket = (
            self.client.api.exec_start(
                self.exec_id,
                tty=True,
                socket=True,
                detach=False,
            )
        )

        self.running = True
        self.touch_session()

        self.send(
            text_data=json.dumps({
                "type": "started",
                "file": relative_path,
            })
        )

        # -----------------------------------------------------
        # READ DOCKER OUTPUT CONTINUOUSLY
        # -----------------------------------------------------

        self.reader_thread = threading.Thread(
            target=self.read_program_output,
            daemon=True,
        )

        self.reader_thread.start()





    # =========================================================
    # SEND INPUT TO PROGRAM
    # =========================================================

    def send_to_process(self, data):

        if not self.docker_socket:
            return

        if not self.running:
            return

        try:
            self.docker_socket.send(
                data.encode(
                    "utf-8",
                    errors="ignore",
                )
            )

            self.touch_session()

        except Exception as exc:
            print(
                "CODE RUNNER INPUT ERROR:",
                exc,
            )

    # =========================================================
    # READ PROGRAM OUTPUT
    # =========================================================

    def read_program_output(self):

        exit_code = None

        while self.running:

            try:
                output = (
                    self.docker_socket.recv(
                        8192
                    )
                )

                if not output:
                    break

                if isinstance(
                    output,
                    bytes,
                ):
                    output = output.decode(
                        "utf-8",
                        errors="replace",
                    )

                self.send(
                    text_data=json.dumps({
                        "type": "output",
                        "data": output,
                    })
                )

            except Exception as exc:

                error_text = str(exc)

                if "The pipe has been ended" in error_text:
                    print(
                        "CODE RUNNER PIPE CLOSED: "
                        "program finished."
                    )
                else:
                    print(
                        "CODE RUNNER OUTPUT ERROR:",
                        exc,
                    )

                break

        # -----------------------------------------------------
        # CHECK PROCESS RESULT
        # -----------------------------------------------------

        try:

            if self.exec_id and self.client:

                result = (
                    self.client.api
                    .exec_inspect(
                        self.exec_id
                    )
                )

                exit_code = result.get(
                    "ExitCode"
                )

        except Exception as exc:

            print(
                "CODE RUNNER INSPECT ERROR:",
                exc,
            )

        self.running = False

        self.send(
            text_data=json.dumps({
                "type": "finished",
                "exit_code": exit_code,
            })
        )

        self.touch_session()

    # =========================================================
    # STOP PROGRAM
    # =========================================================

    def stop_program(self):

        if not self.running:
            return

        try:

            # Ctrl+C through the program's stdin/TTY.
            if self.docker_socket:
                self.docker_socket.send(
                    b"\x03"
                )

        except Exception as exc:

            print(
                "CODE RUNNER STOP ERROR:",
                exc,
            )

    # =========================================================
    # ERROR
    # =========================================================

    def send_error(self, message):

        try:
            self.send(
                text_data=json.dumps({
                    "type": "error",
                    "message": message,
                })
            )
        except Exception:
            pass

    # =========================================================
    # SESSION ACTIVITY
    # =========================================================

    def touch_session(self):

        try:

            if self.session:
                self.session = (
                    VirtualLabSessionService
                    .touch_session(
                        self.session
                    )
                )

        except Exception as exc:

            print(
                "CODE RUNNER SESSION TOUCH ERROR:",
                exc,
            )

    # =========================================================
    # DISCONNECT
    # =========================================================

    def disconnect(self, close_code):

        self.running = False

        print(
            "VIRTUAL LAB CODE RUNNER DISCONNECTED:",
            close_code,
        )

        try:
            if self.docker_socket:
                self.docker_socket.send(
                    b"\x03"
                )
        except Exception:
            pass

        try:
            if self.docker_socket:
                self.docker_socket.close()
        except Exception:
            pass

        try:
            if self.client:
                self.client.close()
        except Exception:
            pass