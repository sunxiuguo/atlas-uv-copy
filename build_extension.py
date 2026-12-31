# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the native extension from the same source as legacy installation."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent
FILES = {"__init__.py", "atlas_uv_copy.py", "blender_manifest.toml", "LICENSE"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--blender", default="blender")
    args = parser.parse_args()
    metadata = tomllib.loads((ROOT / "blender_manifest.toml").read_text(encoding="utf-8"))
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifact = output / f"{metadata['id']}-{metadata['version']}.zip"
    if artifact.exists():
        parser.error(f"Refusing to overwrite {artifact}")
    with tempfile.TemporaryDirectory(prefix="atlas-extension-") as directory:
        stage = Path(directory) / "source"
        stage.mkdir()
        for name in FILES - {"__init__.py"}:
            shutil.copyfile(ROOT / name, stage / name)
        (stage / "__init__.py").write_text(
            "# SPDX-License-Identifier: GPL-3.0-or-later\n"
            "from .atlas_uv_copy import register, unregister\n",
            encoding="utf-8",
        )
        built = Path(directory) / artifact.name
        subprocess.run([args.blender, "--command", "extension", "build",
                        "--source-dir", str(stage), "--output-filepath", str(built)], check=True)
        subprocess.run([args.blender, "--command", "extension", "validate", str(built)], check=True)
        with zipfile.ZipFile(built) as package:
            if set(package.namelist()) != FILES or len(package.namelist()) != len(FILES):
                raise RuntimeError(f"Unexpected archive members: {package.namelist()}")
            for name in FILES:
                if package.read(name) != (stage / name).read_bytes():
                    raise RuntimeError(f"Archive bytes differ for {name}")
        with artifact.open("xb") as destination:
            destination.write(built.read_bytes())
    print(artifact)


if __name__ == "__main__":
    main()
