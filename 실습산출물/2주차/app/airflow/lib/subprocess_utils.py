"""DAG 태스크가 각 서비스(fmc-simulator·fmc-tracer·fmc-data)를 그 서비스의 uv 가상환경에서 부르는 공용 함수.

ADR-205(W2-P3-01 §2): 로직은 서비스(FC-09·FC-10)에 둔다. DAG는 호출만 한다.

구현 메모(2026-11-28 실측 — R-6, 끝까지 실행해서 진짜 원인을 찾았다): 처음에는 `uv run --project <서비스> ...`로
불렀다가 Airflow 태스크 안에서만 간헐적으로 `ModuleNotFoundError: No module named 'fmc_data'`가 나 `uv`를 거치지
않고 venv 파이썬을 직접 부르는 것으로 바꿨는데도 **똑같이** 났다. `cd /tmp && .venv/bin/python -m fmc_data...`로
직접 재현해 보니 **uv·Airflow와 무관했다** — `fmc_data`는 이 venv의 site-packages에 editable 설치가 안 돼 있고
(`uv sync`가 `pyproject.toml`에 빌드 백엔드가 없어 패키지를 안 깔고 의존성만 깐 것으로 보인다, 확인 필요),
그동안 되던 건 `python -m`이 cwd를 `sys.path`에 자동으로 넣어 **그 프로젝트 폴더 안에서 실행할 때만** 우연히
찾아졌기 때문이다. Airflow 태스크의 cwd는 서비스 폴더가 아니라서 실패했다 — 그래서 `cwd=`를 그 서비스 폴더로
명시해 준다(uv든 venv 파이썬 직접 호출이든 이 설명과 무관하게 cwd만 맞으면 된다 — venv 직접 호출을 그대로 둔다).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

SERVICES_DIR = Path(__file__).resolve().parents[2] / "services"


class TaskSubprocessError(RuntimeError):
    def __init__(self, cmd: list[str], returncode: int, stdout: str, stderr: str):
        super().__init__(f"{' '.join(cmd)} -> exit {returncode}\nSTDOUT:\n{stdout}\nSTDERR:\n{stderr}")
        self.cmd, self.returncode, self.stdout, self.stderr = cmd, returncode, stdout, stderr


def _venv_bin(project: str, name: str) -> Path:
    exe = SERVICES_DIR / project / ".venv" / "bin" / name
    if not exe.exists():
        raise FileNotFoundError(f"{exe} 없음 — 먼저 `cd services/{project} && uv sync`로 venv를 만들어야 한다")
    return exe


def run_uv(project: str, args: list[str], *, timeout_s: float) -> str:
    """services/<project>/.venv/bin/<args[0]>를 그 venv의 실행 파일로 직접 부른다(위 모듈 설명 참고).
    args[0] == "python"이면 `.venv/bin/python`, 그 밖은 그 이름의 콘솔 스크립트(`.venv/bin/<args[0]>`)."""
    exe = _venv_bin(project, args[0])
    cmd = [str(exe), *args[1:]]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, cwd=str(SERVICES_DIR / project))
    if p.returncode != 0:
        raise TaskSubprocessError(cmd, p.returncode, p.stdout, p.stderr)
    return p.stdout


def last_json_line(stdout: str) -> dict:
    """fmc-tracer·fmc-data 쪽 CLI는 사람이 읽는 줄 뒤에 JSON 요약 한 줄을 마지막으로 찍는다(§8 관측 지표와 같은 규칙)."""
    lines = [l for l in stdout.splitlines() if l.strip().startswith("{")]
    if not lines:
        raise ValueError(f"JSON 줄을 찾지 못함, stdout 끝부분: {stdout[-500:]}")
    return json.loads(lines[-1])
