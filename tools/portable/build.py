"""Build independent Windows distributions from the tested environment, never from .env/data."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# https://www.python.org/downloads/release/python-31317/ (Windows embeddable package x64)
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
MODULES = "agent app diagnostics extraction handouts lesson_flow llm pedagogy samples scenes science storage studio trial".split()
CONFIG = b"DEEPSEEK_API_KEY=\r\n"
START = r"""@echo off
setlocal
cd /d "%~dp0" || goto failed
chcp 65001 >nul
if not exist "runtime\python.exe" goto failed
"runtime\python.exe" -I -B -X utf8 "program\launcher.py" {args}
if errorlevel 1 goto failed
{after}
exit /b 0
:failed
echo Please extract the entire ZIP to a writable folder before running.
pause
exit /b 1
"""
SETTINGS = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".env" copy /y ".env.example" ".env" >nul
"%SystemRoot%\System32\notepad.exe" "%~dp0.env"
"""


def win(text, encoding="ascii"):
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode(encoding)


def packages():
    """Follow declared runtime dependencies only. Skip development and Postgres extras."""
    site = ROOT / ".venv/Lib/site-packages"
    installed = {canonicalize_name(d.name): d for d in distributions(path=[str(site)])}
    todo = [
        Requirement(line)
        for line in (ROOT / "requirements.txt").read_text(encoding="utf8").splitlines()
        if line.strip() and not line.startswith(("#", "pytest", "psycopg"))
    ]
    seen = set()
    while todo:
        req = todo.pop()
        name = canonicalize_name(req.name)
        dist = installed[name]
        if not req.specifier.contains(dist.version, prereleases=True):
            raise ValueError(f"{req} does not match {dist.version}")
        for extra in req.extras | {""}:
            if (name, extra) in seen:
                continue
            seen.add((name, extra))
            for dep in map(Requirement, dist.requires or []):
                if not dep.marker or dep.marker.evaluate({"extra": extra}):
                    todo.append(dep)
    return [installed[name] for name in sorted({name for name, _ in seen})]


def libraries():
    site = (ROOT / ".venv/Lib/site-packages").resolve()
    for dist in packages():
        for item in dist.files or []:
            if ".." in item.parts or item.suffix in (".pyc", ".pth") or item.is_absolute():
                continue
            if item.name in {"RECORD", "direct_url.json", "REQUESTED", "INSTALLER"}:
                continue
            path = dist.locate_file(item).resolve()
            if not path.is_relative_to(site) or not item.hash or item.hash.mode != "sha256":
                raise ValueError(item)
            raw = path.read_bytes()
            sha = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
            if sha != item.hash.value:
                raise ValueError(f"Wheel RECORD mismatch: {item}")
            yield f"runtime/lib/{item}", raw


def frontend_licenses():
    ui = ROOT / "ui"
    lock = json.loads((ui / "package-lock.json").read_text(encoding="utf8"))
    notices = []
    for name, info in lock["packages"].items():
        if not name or info.get("dev"):
            continue
        folder = (ui / name).resolve()
        if not folder.is_relative_to((ui / "node_modules").resolve()):
            raise ValueError(name)
        texts = [
            f.read_text(encoding="utf8")
            for f in folder.iterdir()
            if f.is_file() and f.name.lower().startswith(("license", "notice", "copying"))
        ]
        if not texts:
            raise ValueError(f"Missing license: {name}")
        notices.extend([name + " " + info["version"], *texts])
    return win("\n\n".join(notices), "utf-8-sig")


def reviewed_ui(batch_id, dist):
    """Rebuild both UIs in staging. The teacher sees only the public, already sampled pairs."""
    sys.path.insert(0, str(ROOT))
    try:
        import review
    finally:
        sys.path.pop(0)
    public = review.published_review(batch_id)
    version = review.pedagogy.VERSION
    ui = ROOT / "ui"
    subprocess.run(
        ["node", "node_modules/vite/bin/vite.js", "build", "--mode", "teacher",
         "--outDir", str(dist), "--logLevel", "warn"],
        cwd=ui, check=True,
    )
    subprocess.run(
        ["node", "build-review.mjs", str(dist / "offline.html"), str(dist / "assets")],
        cwd=ui, check=True, input=json.dumps(public, ensure_ascii=False).encode("utf8"),
    )
    return version, len(public["items"])


def common(runtime, dist):
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != PYTHON_SHA256:
        raise ValueError("Expected the official CPython 3.13.17 Windows embedded x64 archive")
    with ZipFile(runtime) as archive:
        for name in archive.namelist():
            if name != "python313._pth":
                yield "runtime/" + name, archive.read(name)
    yield "runtime/python313._pth", win("python313.zip\n.\n../program\nlib\n")
    yield from libraries()
    yield "program/ui/LICENSES.txt", frontend_licenses()
    yield "program/launcher.py", (HERE / "launcher.py").read_bytes()
    for mod in MODULES:
        yield f"program/{mod}.py", (ROOT / (mod + ".py")).read_bytes()
    manifest = json.loads((ROOT / "teaching/manifest.json").read_text(encoding="utf8"))
    for file in ["manifest.json", manifest["core"], *manifest["strategies"].values()]:
        if not re.fullmatch(r"manifest\.json|TEACHING\.md|strategies/[a-z]+\.md", file):
            raise ValueError(file)
        yield "program/teaching/" + file, (ROOT / "teaching" / file).read_bytes()
    for name in ["ui/bulb.svg", "teaching/examples/scenes.json"]:
        yield "program/" + name, (ROOT / name).read_bytes()
    yield "program/ui/dist/index.html", (dist / "index.html").read_bytes()
    for path in sorted((dist / "assets").iterdir()):
        if re.fullmatch(r"(?:index|markdown|KaTeX_[\w-]+)-[\w-]+\.(js|css|ttf|woff2?)", path.name):
            yield "program/ui/dist/assets/" + path.name, path.read_bytes()
    yield ".env", CONFIG
    yield ".env.example", CONFIG
    yield "start.bat", win(START.format(args="%*", after=""))
    yield "settings.bat", win(SETTINGS)


def build(runtime, output, teacher_review=None):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32:
        raise SystemExit("Build with the project's 64-bit Python 3.13 on Windows.")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wendeng-build-") as stage:
        dist = Path(stage) / "dist" if teacher_review else ROOT / "ui/dist"
        if teacher_review:
            version, count = reviewed_ui(teacher_review, dist)
        content = dict(common(runtime, dist))
        if teacher_review:
            content["化学答疑评测.html"] = (dist / "offline.html").read_bytes()
            for name in ("review.js", "review.html"):
                content["program/ui/dist/assets/" + name] = (dist / "assets" / name).read_bytes()
    for kind in (("Teacher",) if teacher_review else ("Teacher", "Host")):
        files = content.copy()
        if kind == "Host":
            files["invite-teacher.bat"] = win(START.format(args="--invite", after="pause"))
            for name in ("invite.py", "tools/localhost-run.known_hosts"):
                files["program/" + name] = (ROOT / name).read_bytes()
        guide = HERE / ("TeacherReview.txt" if teacher_review else f"{kind}.txt")
        instructions = guide.read_text(encoding="utf8")
        if teacher_review:
            instructions = instructions.replace("{count}", str(count)).replace("{version}", version)
        files["使用说明.txt"] = win(instructions, "utf-8-sig")
        folder = "Wendeng-" + kind + (f"-v{version}" if teacher_review else "")
        dest = output / (folder + "-Win64.zip")
        temp = dest.with_suffix(".partial")
        with ZipFile(temp, "w", compression=ZIP_DEFLATED, compresslevel=5) as archive:
            for name, data in files.items():
                if set(Path(name).parts) & {"..", ".git", "data", "node_modules", ".venv"}:
                    raise ValueError(name)
                if name.endswith((".db", ".log", ".key", ".sqlite", ".pyc", "private.json")):
                    raise ValueError(name)
                if name.endswith(".pem") and name != "runtime/lib/certifi/cacert.pem":
                    raise ValueError(name)
                if re.search(rb"\bsk-[a-zA-Z0-9_-]{24,}", data):
                    raise ValueError(f"Possible secret in {name}")
                if name.endswith(".env") and (name != ".env" or data != CONFIG):
                    raise ValueError(name)
                archive.writestr(folder + "/" + name, data)
        with ZipFile(temp) as archive:
            if archive.testzip() or archive.read(folder + "/.env") != CONFIG:
                raise ValueError("Archive integrity failure")
            with tempfile.TemporaryDirectory(prefix="wendeng-") as check:
                archive.extractall(check)
                home = Path(check) / folder
                smoke = (
                    "import launcher; launcher.configure(); import app, llm, scenes, storage, ssl;"
                    "assert not llm.settings()[0] and scenes.PRESETS;"
                    "assert storage.engine.dialect.name == 'sqlite'; storage.initialize()"
                )
                if kind == "Host":
                    smoke += "; import invite; assert (invite.TOOLS/'localhost-run.known_hosts').is_file()"
                subprocess.run(
                    [str(home / "runtime/python.exe"), "-I", "-B", "-X", "utf8", "-c", smoke],
                    cwd=home, check=True, timeout=60,
                )
        temp.replace(dest)
        print(dest, dest.stat().st_size, hashlib.sha256(dest.read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--teacher-review", metavar="BATCH_ID",
                        help="Only build the teacher edition with this published blind review")
    args = parser.parse_args()
    build(args.runtime, args.output, args.teacher_review)
