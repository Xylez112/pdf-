"""本机合并集成测试的 Client 和运行证据目录。"""

import os
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from docqa.client import StirlingPdfClient


@pytest.fixture(scope="session")
def merge_evidence_dir() -> Path:
    """每次执行只创建一份场景目录，历史运行保持独立。"""
    run_name = os.getenv("DOCQA_PHASE06_RUN")
    if run_name is None:
        stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d-%H%M%S-%f")
        run_name = f"phase06-{stamp}"
    if not re.fullmatch(r"phase06-[0-9]{8}-[0-9]{6}-[0-9]{6}", run_name):
        raise ValueError("DOCQA_PHASE06_RUN 必须是 phase06-YYYYMMDD-HHMMSS-ffffff 格式的目录名")

    repo_root = Path(__file__).resolve().parents[2]
    cases_dir = repo_root / "runs" / run_name / "cases"
    cases_dir.mkdir(parents=True)
    return cases_dir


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
