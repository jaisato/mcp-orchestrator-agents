import importlib.util
import shutil
import tarfile
import tempfile
from pathlib import Path, PurePosixPath


class Adapter:
    def __init__(self, name: str, module, directory=None):
        self.name = name
        self.module = module
        # Keep resources available for postprocess; clean them when the adapter is released.
        self._directory = directory

    def postprocess(self, tool_name: str, tool_data: dict, user_input: dict) -> dict:
        return self.module.postprocess(tool_name, tool_data, user_input)


def load_adapter(tarball: str) -> Adapter:
    if not Path(tarball).is_file():
        raise FileNotFoundError(f"No existe ADAPTER_TARBALL={tarball}")
    directory = tempfile.TemporaryDirectory(prefix="mcp_adapter_")
    root = Path(directory.name)
    try:
        with tarfile.open(tarball, "r:gz") as tar:
            members = tar.getmembers()
            # Validate the entire archive before writing anything. Only regular
            # files/directories are needed: reject links, devices and traversal.
            for member in members:
                path = PurePosixPath(member.name)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or "\\" in member.name
                    or not (member.isfile() or member.isdir())
                ):
                    raise ValueError(f"Entrada TAR no permitida: {member.name!r}")
            for member in members:
                target = root.joinpath(*PurePosixPath(member.name).parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source = tar.extractfile(member)
                    if source is None:
                        raise ValueError(f"Entrada TAR ilegible: {member.name!r}")
                    with source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)
        candidates = list(root.rglob("adapter.py"))
        if len(candidates) != 1:
            raise ValueError("El TAR debe contener exactamente un adapter.py")
        spec = importlib.util.spec_from_file_location("hot_adapter", candidates[0])
        if spec is None or spec.loader is None:
            raise ValueError("No se puede cargar adapter.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if not callable(getattr(module, "postprocess", None)):
            raise ValueError("El adapter debe definir postprocess")  # noqa: TRY004  # contrato: todo adapter inválido es ValueError
        return Adapter(getattr(module, "NAME", "unknown"), module, directory)
    except BaseException:
        directory.cleanup()
        raise
