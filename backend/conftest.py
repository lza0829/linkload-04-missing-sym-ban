# -*- coding: utf-8 -*-
"""pytest 引导：本仓库的 FastAPI 包 ``app`` 位于本目录（backend/）下。

从仓库根 /workspace 直接运行 ``pytest`` 时，默认 prepend 导入模式只会把
``backend/tests`` 加入 sys.path，导致既有 ``tests/test_smoke.py`` 的
``from app.main import app`` 失败。这里显式把 backend/ 自身放入 sys.path，
使“仓库根全量 pytest”与“cd backend && pytest”两种跑法都能收集。

仅影响 pytest 收集路径；不改动任何应用代码。
"""
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
