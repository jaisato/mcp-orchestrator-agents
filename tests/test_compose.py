"""docker-compose.yml frente a lo que hay dentro de cada imagen; sin Docker."""
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
WORKDIR = PurePosixPath("/app")  # WORKDIR de orchestrator/Dockerfile


def _mount_targets(service: str) -> list[PurePosixPath]:
    targets = []
    for volume in COMPOSE["services"][service].get("volumes", []):
        _host, target, *_mode = volume.split(":")
        targets.append(PurePosixPath(target))
    return targets


def test_orchestrator_mounts_do_not_hide_image_code():
    # `./adapters:/app/adapters:ro` tapaba orchestrator/adapters/loader.py (COPY . .
    # en /app) y el contenedor moría con ModuleNotFoundError al importar app.py.
    context = ROOT / "orchestrator"
    for target in _mount_targets("orchestrator"):
        if target == WORKDIR or WORKDIR in target.parents:
            inside = context.joinpath(*target.relative_to(WORKDIR).parts)
            assert not inside.exists(), f"el volumen {target} tapa {inside.relative_to(ROOT)}"


def test_adapter_tarball_points_into_the_mounted_directory():
    env = COMPOSE["services"]["orchestrator"]["environment"]
    tarball = PurePosixPath(env["ADAPTER_TARBALL"].replace("${ADAPTER_FILE:-adapter_v1.tar.gz}", "adapter_v1.tar.gz"))
    assert tarball.parent in _mount_targets("orchestrator")
    assert (ROOT / "adapters" / tarball.name).is_file()
