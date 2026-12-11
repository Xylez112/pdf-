"""本机集成测试的 Client 和运行证据目录。"""

import os
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from docqa.client import StirlingPdfClient


def _new_evidence_dir(phase: str) -> Path:
    """在对应阶段的运行目录下独占创建本次场景目录。"""
    env_name = f"DOCQA_{phase.upper()}_RUN"
    run_name = os.getenv(env_name)
    if run_name is None:
        stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d-%H%M%S-%f")
        run_name = f"{phase}-{stamp}"
    if not re.fullmatch(rf"{phase}-[0-9]{{8}}-[0-9]{{6}}-[0-9]{{6}}", run_name):
        raise ValueError(f"{env_name} 必须是 {phase}-YYYYMMDD-HHMMSS-ffffff 格式的目录名")

    repo_root = Path(__file__).resolve().parents[2]
    cases_dir = repo_root / "runs" / run_name / "cases"
    cases_dir.mkdir(parents=True)
    return cases_dir


@pytest.fixture(scope="session")
def merge_evidence_dir() -> Path:
    """提供阶段 06 合并用例本次运行的证据目录。"""
    return _new_evidence_dir("phase06")


@pytest.fixture(scope="session")
def split_evidence_dir() -> Path:
    """提供阶段 07 拆分用例本次运行的证据目录。"""
    return _new_evidence_dir("phase07")


@pytest.fixture(scope="session")
def metamorphic_evidence_dir() -> Path:
    """提供阶段 08 蜕变用例本次运行的证据目录。"""
    return _new_evidence_dir("phase08")


@pytest.fixture(scope="session")
def phase09_evidence_dir() -> Path:
    """提供阶段 09 扩展与异常场景本次运行的证据目录。"""
    return _new_evidence_dir("phase09")


@pytest.fixture(scope="session")
def historical_evidence_dir() -> Path:
    """提供阶段 11 历史缺陷回归的本轮证据目录。"""
    return _new_evidence_dir("phase11")


@pytest.fixture(scope="session")
def stirling_url() -> str:
    """返回本次测试约定的本机服务地址。"""
    return "http://localhost:8080"


@pytest.fixture(scope="session")
def stirling_client(stirling_url: str) -> Iterator[StirlingPdfClient]:
    """在本次集成测试内复用一个直接连接本机的 Session。"""
    with requests.Session() as session:
        # 回环请求使用本机连接，避免读取环境代理和 netrc 凭据。
        session.trust_env = False
        with StirlingPdfClient(base_url=stirling_url, session=session) as client:
            yield client
