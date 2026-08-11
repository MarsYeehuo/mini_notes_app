#!/usr/bin/env python3
"""Build the notes-summarizer Executa into a self-contained binary archive.

The archive follows the Anna Executa binary-distribution layout:

    <tool_id>-<platform>.tar.gz | .zip
      |-- manifest.json        # name / version / platform / runtime.binary.entrypoint
      `-- <entrypoint-binary>  # PyInstaller --onefile stdio binary (chmod +x on POSIX)

Platform keys: darwin-arm64, darwin-x86_64, windows-x86_64.
When run on a real machine the host platform is auto-detected so the archive is
guaranteed to run on THIS machine; pass --platform to override (used by CI,
which builds each platform on its own runner so the archive is always native).

Usage:
    python scripts/build_binary.py                     # host platform, output dist/
    python scripts/build_binary.py --platform darwin-arm64
    python scripts/build_binary.py --out dist --no-smoke
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO_ROOT / "executas" / "notes-summarizer"
VENDOR_SDK = REPO_ROOT / "vendor" / "executa-sdk"
PLATFORM_MACOS = ("darwin-arm64", "darwin-x86_64")
PLATFORM_WINDOWS = "windows-x86_64"

# PyInstaller refuses to run under Pythons with an obsolete `pathlib` backport
# (e.g. Anaconda base), so builds run inside this project-local venv.
BUILD_VENV = REPO_ROOT / ".venv-build"


def build_python() -> Path:
    if sys.platform == "win32":
        return BUILD_VENV / "Scripts" / "python.exe"
    return BUILD_VENV / "bin" / "python"


def ensure_pyinstaller(py: Path) -> None:
    if subprocess.run([str(py), "-c", "import PyInstaller"],
                      capture_output=True).returncode == 0:
        return
    # Some mirrors (e.g. Tsinghua) do not carry pyinstaller; fall back to PyPI.
    for index in (None, "https://pypi.org/simple"):
        cmd = [str(py), "-m", "pip", "install", "pyinstaller"]
        if index:
            cmd += ["-i", index]
        print(f"[build] installing pyinstaller (index={index or 'default'}) ...",
              file=sys.stderr)
        if subprocess.run(cmd).returncode == 0:
            return
    raise SystemExit("could not install PyInstaller")


def ensure_build_venv() -> Path:
    py = build_python()
    if py.is_file():
        return py
    print(f"[build] creating venv {BUILD_VENV}")
    subprocess.run([sys.executable, "-m", "venv", str(BUILD_VENV)], check=True)
    ensure_pyinstaller(py)
    return py


def detect_platform() -> str:
    system = sys.platform
    machine = platform.machine().lower()
    if system == "darwin":
        return "darwin-arm64" if machine in ("arm64", "aarch64") else "darwin-x86_64"
    if system in ("win32", "cygwin"):
        return PLATFORM_WINDOWS
    raise SystemExit(f"unsupported host platform: {system}/{machine} "
                     f"(expected darwin-* or windows-x86_64)")


def load_executa_config() -> dict:
    cfg = json.loads((PLUGIN_DIR / "executa.json").read_text(encoding="utf-8"))
    return cfg


def pyinstaller(py: Path, stage: Path, work: Path, plugin_src: Path, name: str) -> None:
    cmd = [
        str(py), "-m", "PyInstaller",
        "--onefile",
        "--name", name,
        "--distpath", str(stage),
        "--workpath", str(work),
        "--specpath", str(work),
        "--paths", str(VENDOR_SDK),
        "--paths", str(PLUGIN_DIR),
        "--hidden-import", "executa_sdk",
        "--clean",
        "--noupx",
        str(plugin_src),
    ]
    print(f"[build] pyinstaller: {' '.join(cmd[3:])}")
    subprocess.run(cmd, check=True)


def write_manifest(stage: Path, tool_id: str, version: str, platform_key: str,
                   entrypoint: str) -> None:
    manifest = {
        "name": tool_id,
        "version": version,
        "platform": platform_key,
        "runtime": {
            "binary": {
                "entrypoint": entrypoint,
            }
        },
    }
    (stage / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def make_archive(stage: Path, out: Path, tool_id: str, platform_key: str,
                 entrypoint: str) -> Path:
    binary = stage / entrypoint
    if not binary.is_file():
        raise SystemExit(f"expected binary at {binary} (entrypoint from executa.json)")

    # POSIX archives must carry the executable bit so the platform can run the
    # entrypoint straight out of the archive.
    if platform_key in PLATFORM_MACOS:
        binary.chmod(binary.stat().st_mode | 0o755)

    out.mkdir(parents=True, exist_ok=True)
    stem = f"{tool_id}-{platform_key}"
    if platform_key == PLATFORM_WINDOWS:
        archive = out / f"{stem}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(binary, arcname=entrypoint)
            zf.write(stage / "manifest.json", arcname="manifest.json")
    else:
        archive = out / f"{stem}.tar.gz"
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(binary, arcname=entrypoint)
            tf.add(stage / "manifest.json", arcname="manifest.json")
    return archive


def smoke_test(binary: Path, tool_id: str) -> None:
    """Send a `describe` JSON-RPC frame and check the reply names the tool."""
    request = json.dumps({"jsonrpc": "2.0", "method": "describe", "id": 1}) + "\n"
    proc = subprocess.run(
        [str(binary)], input=request, capture_output=True, text=True,
        timeout=120,
    )
    frames = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    if not frames:
        raise RuntimeError("smoke: binary produced no stdout frames "
                           f"(stderr: {proc.stderr[-300:]})")
    reply = json.loads(frames[-1])
    got = (reply.get("result") or {}).get("name")
    if got != tool_id:
        raise RuntimeError(f"smoke: describe returned name={got!r}, expected {tool_id!r}")
    print(f"[smoke] describe name={got!r} OK")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--platform", default=None,
                    help=f"platform key (default: auto-detect host). "
                         f"One of: {', '.join(PLATFORM_MACOS)}, {PLATFORM_WINDOWS}")
    ap.add_argument("--out", default=str(REPO_ROOT / "dist"), help="output dir (default: dist/)")
    ap.add_argument("--no-smoke", action="store_true", help="skip the describe smoke test")
    args = ap.parse_args()

    cfg = load_executa_config()
    tool_id = cfg["tool_id"]
    version = cfg.get("version", "0.1.0")
    binary_profile = cfg["distribution"]["profiles"]["binary"]

    platform_key = args.platform or detect_platform()
    print(f"[build] tool_id={tool_id} version={version} platform={platform_key}")

    url_entry = binary_profile["binary_urls"][platform_key]
    entrypoint = url_entry["entrypoint"]

    out_dir = Path(args.out)
    stage = out_dir / "stage"
    work = out_dir / "build"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)

    py = ensure_build_venv()
    pyinstaller(py, stage, work, PLUGIN_DIR / "notes_summarizer_plugin.py", tool_id)
    write_manifest(stage, tool_id, version, platform_key, entrypoint)

    archive = make_archive(stage, out_dir, tool_id, platform_key, entrypoint)
    print(f"[build] archive: {archive}")

    with zipfile.ZipFile(archive) if archive.suffix == ".zip" else tarfile.open(archive, "r:gz") as tf:
        names = tf.namelist() if isinstance(tf, zipfile.ZipFile) else tf.getnames()
        print("[build] contents:")
        for n in names:
            print(f"    {n}")

    if not args.no_smoke:
        smoke_test(stage / entrypoint, tool_id)

    shutil.rmtree(stage)
    shutil.rmtree(work, ignore_errors=True)
    print("[build] done")


if __name__ == "__main__":
    main()
