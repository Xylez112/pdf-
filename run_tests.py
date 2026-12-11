"""执行 DocQA 单测与本机集成测试，保存证据并生成离线报告。"""

import http.client
import json
import os
import platform
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import monotonic

from docqa.report_evidence import phase_run_names
from docqa.reporter import SUITES, write_report

PROJECT_ROOT = Path(__file__).resolve().parent
SERVICE_URL = "http://localhost:8080"
LOCAL_TIME = timezone(timedelta(hours=8))


def create_run_dir(project: Path, when: datetime) -> Path:
    """独占创建运行目录，同时规避现有阶段证据目录。"""
    runs = project.resolve() / "runs"
    runs.mkdir(exist_ok=True)
    if runs.resolve() != runs:
        raise OSError("runs 必须是项目内的实际目录")
    timestamp = when.astimezone(LOCAL_TIME)
    while True:
        name = f"phase10-{timestamp:%Y%m%d-%H%M%S-%f}"
        directory = runs / name
        # pytest fixture 仍负责独占创建各阶段的 cases 目录。
        if not any((runs / phase).exists() for phase in phase_run_names(name).values()):
            try:
                directory.mkdir()
            except FileExistsError:
                pass
            else:
                return directory
        timestamp += timedelta(microseconds=1)


def read_git_sha(project: Path) -> str:
    """记录当前提交，Git 不可用时明确显示 UNKNOWN。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=project, capture_output=True,
            encoding="utf-8", errors="replace", timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "UNKNOWN"
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else "UNKNOWN"


def probe_service() -> str:
    """直连现有本机服务读取 OpenAPI 版本。"""
    with closing(http.client.HTTPConnection("localhost", 8080, timeout=5)) as connection:
        connection.request("GET", "/v1/api-docs")
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"本机 OpenAPI 返回 HTTP {response.status}")
            doc = json.loads(response.read())
    if not isinstance(doc, dict) or not isinstance(doc.get("paths"), dict):
        raise ValueError("本机响应缺少 OpenAPI 接口定义")
    info = doc.get("info")
    token = info.get("version") if isinstance(info, dict) else None
    return str(token) if token is not None else "UNKNOWN"


def _run_pytest(project: Path, run_dir: Path, suite: str, environment: dict[str, str]) -> dict:
    command = [
        sys.executable, "-m", "pytest", f"tests/{suite}", "-v", "--color=no",
        "-o", "junit_family=xunit1",
        f"--junitxml={run_dir / f'pytest-{suite}.xml'}",
        f"--basetemp={run_dir / f'tmp-{suite}'}",
    ]
    log = run_dir / f"pytest-{suite}.txt"
    start = monotonic()
    record = {"args": command, "log": log.name, "junit": f"pytest-{suite}.xml", "exit_code": None}
    try:
        with log.open("xb") as stream:
            completed = subprocess.run(
                command, cwd=project, env=environment, stdout=stream,
                stderr=subprocess.STDOUT, check=False,
            )
        record["exit_code"] = completed.returncode
    except (OSError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    record["duration_seconds"] = round(monotonic() - start, 3)
    return record


def run(project: Path = PROJECT_ROOT) -> int:
    """运行回归并返回 0（通过）、1（失败）、2（执行异常）或 3（报告异常）。"""
    project = project.resolve()
    started = datetime.now(LOCAL_TIME)
    start_tick = monotonic()
    try:
        run_dir = create_run_dir(project, started)
    except OSError as exc:
        print(f"运行目录无法创建 {exc}", file=sys.stderr)
        return 2
    print(f"运行目录 {run_dir}", flush=True)
    names = phase_run_names(run_dir.name)
    metadata: dict = {
        "project": "DocQA", "run_id": run_dir.name, "started_at": started.isoformat(),
        "service": "Stirling PDF", "service_url": SERVICE_URL, "service_version": "UNKNOWN",
        "git_sha": read_git_sha(project), "python_version": platform.python_version(),
        "pytest_version": "UNKNOWN", "platform": platform.platform(), "phase_runs": names,
        "commands": {}, "execution_errors": [],
    }
    errors = metadata["execution_errors"]
    try:
        metadata["pytest_version"] = version("pytest")
        for suite in SUITES:
            if not (project / "tests" / suite).is_dir():
                raise FileNotFoundError(f"测试目录缺失 tests/{suite}")
        metadata["service_version"] = probe_service()
    except (OSError, http.client.HTTPException, PackageNotFoundError, UnicodeError, ValueError) as exc:
        errors.append(f"环境检查失败 {type(exc).__name__} {exc}")
    else:
        environment = os.environ.copy()
        environment.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
        environment.update({f"DOCQA_{phase.upper()}_RUN": name for phase, name in names.items()})
        for suite in SUITES:
            record = _run_pytest(project, run_dir, suite, environment)
            metadata["commands"][suite] = record
            code = record["exit_code"]
            print(f"Pytest {suite} 退出码 {code if code is not None else 'UNKNOWN'}", flush=True)
            if code not in (0, 1):
                errors.append(f"Pytest {suite} 执行异常 {record.get('error') or code}")

    metadata["finished_at"] = datetime.now(LOCAL_TIME).isoformat()
    metadata["duration_seconds"] = round(monotonic() - start_tick, 3)
    try:
        result = write_report(project, run_dir, metadata)
        metadata.update({"status": result["status"], "exit_code": result["exit_code"]})
    except Exception as exc:
        # 报告边界仍保存执行元数据，方便根据 XML 和日志定位失败。
        metadata.update({"status": "REPORT_ERROR", "exit_code": 3, "report_error": str(exc)})
        print(f"报告生成失败 {type(exc).__name__} {exc}", file=sys.stderr)
    try:
        with (run_dir / "run-metadata.json").open("x", encoding="utf-8") as stream:
            json.dump(metadata, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except OSError as exc:
        print(f"运行元数据写入失败 {exc}", file=sys.stderr)
        return 3
    if metadata["exit_code"] != 3:
        print(f"HTML 报告 {run_dir / 'report.html'}")
        print(f"结构化结果 {run_dir / 'summary.json'}")
    print(f"运行状态 {metadata['status']}，退出码 {metadata['exit_code']}")
    return metadata["exit_code"]


if __name__ == "__main__":
    raise SystemExit(run())
