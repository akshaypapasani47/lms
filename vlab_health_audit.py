import docker
from virtuallab.models import StudentLabEnvironment

client = docker.from_env()

try:
    client.ping()

    environments = (
        StudentLabEnvironment.objects
        .select_related("lab")
        .exclude(status="DELETED")
        .order_by("lab_id", "student_id")
    )

    print("\n=== VIRTUAL LAB HEALTH AUDIT ===")
    print("Total environments:", environments.count())

    for env in environments:
        print(
            f"\nStudent: {env.student_id}"
            f" | Lab: {env.lab.name}"
            f" | DB Status: {env.status}"
        )

        if not env.container_id:
            print("Docker Status: NO CONTAINER ID")
            continue

        try:
            container = client.containers.get(env.container_id)
            container.reload()

            print("Docker Status:", container.status)
            print("Container:", container.name)
            print("Image:", container.attrs["Config"]["Image"])

        except docker.errors.NotFound:
            print("Docker Status: CONTAINER NOT FOUND")

        except docker.errors.DockerException as exc:
            print("Docker Error:", exc)

finally:
    client.close()
