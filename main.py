"""저장소 루트 진입점 — 이 폴더에서 `uvicorn main:app --host 0.0.0.0 --port 6000` 한 줄로 실행.

실제 서비스 코드는 app/ 에 있다 (app/main.py · core.py · geo.py · report.py · config.json · data/).
app/main.py 도 이름이 main 이라 그냥 import 하면 이 파일 자신과 겹치므로 다른 이름(pr4_app)으로 불러온다.
모든 자료 경로는 app/ 파일 위치 기준이라 어느 폴더에서 실행해도 같다.
"""
import importlib.util
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent / "app"
sys.path.insert(0, str(APP_DIR))            # app/ 안의 core·geo·report 를 찾게
_spec = importlib.util.spec_from_file_location("pr4_app", APP_DIR / "main.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
app = _mod.app
