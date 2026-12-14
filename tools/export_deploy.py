r"""배포용 폴더 만들기(Streamlit Community Cloud, GitHub 공개 저장소). 2026-12-14.

앱 실행에 필요한 파일만 OneDrive 밖의 배포 폴더로 복사한다(OneDrive 안에 .git을 두면 동기화와 충돌할 수 있다).
넣지 않는 것: 작업 메모(CLAUDE.md — 개인 정보), 백업 폴더(_백업_*), 디자인 시안(demo), 화면 캡처(screenshots), 구앱(app_v1.py),
가상환경(.venv), 캐시(__pycache__). 배포 폴더의 .git은 지우지 않는다(이 스크립트를 다시 돌린 뒤 commit·push하면 앱이 갱신된다).

    .venv\Scripts\python.exe tools\export_deploy.py C:\Users\user\deploy\project-staffing-app
"""
import os
import shutil
import stat
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
DIRS = [".streamlit", "data", "data_ops", "docs", "output", "src", "static", "tests", "tools", "ui"]
FILES = ["app.py", "requirements.txt", "README.md"]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")
GITIGNORE = "__pycache__/\n*.pyc\n.venv/\n.streamlit/secrets.toml\n"


def _writable(func, path, _exc):
    """OneDrive에서 복사한 폴더는 읽기 전용 속성이 붙어 지우기가 거부된다 → 속성을 풀고 다시 시도(12-14 두 번째 실행에서 발견)."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def main(dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in dst.iterdir():                      # .git만 남기고 비운 뒤 다시 복사(지운 파일이 배포에 남지 않게)
        if item.name == ".git":
            continue
        if item.is_dir():
            shutil.rmtree(item, onexc=_writable)
        else:
            os.chmod(item, stat.S_IWRITE)
            item.unlink()
    for d in DIRS:
        shutil.copytree(SRC / d, dst / d, ignore=SKIP)
        for p in [dst / d, *(dst / d).rglob("*")]:     # 읽기 전용 속성을 풀어 다음 실행에서 지울 수 있게
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
    for f in FILES:
        shutil.copy2(SRC / f, dst / f)
    (dst / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    n = sum(1 for p in dst.rglob("*") if p.is_file() and ".git" not in p.parts)
    print(f"복사 완료: {dst} ({n}개 파일)")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "deploy" / "project-staffing-app")
