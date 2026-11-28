"""BUCKL on ESP-Mosaico: the standalone demo API plus the device loop.

    BUCKL_BOARD_URL=http://<board ip> uvicorn backend.app.buckl_server:app --port 8000
    open http://localhost:8000/buckl/

Environment (put in .env, never commit):
  BUCKL_BOARD_URL          Mosaico Claw address, e.g. http://192.168.1.50
  BUCKL_FRAME_SOURCE       board (default) or webcam (fallback when board frames are too slow)
  BUCKL_MAX_FRAME_GAP_MS   frame gap that counts as "face lost" (default 500)
  BUCKL_TOOL_TOKEN         shared secret the Agora agent sends to /buckl/tools/*
  BUCKL_PUBLIC_URL         HTTPS tunnel URL, used in /buckl/agent/tools
  AGORA_APP_ID, AGORA_APP_CERTIFICATE, AGORA_AREA (AP)  Agora Agents SDK, voice started from the dashboard
  BUCKL_LLM (agora | bedrock), BEDROCK_LLM_MODEL_ID       voice agent LLM
  AWS_REGION (default ap-southeast-1), BEDROCK_VISION_MODEL_ID, plus standard AWS credentials
"""
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

from .buckl.router import build_router  # noqa: E402
from .buckl.sensors import Board, FaceReader, Webcam  # noqa: E402
from .buckl.service import BucklService  # noqa: E402
from .standalone import create_standalone_app  # noqa: E402


def create_buckl_app(service=None):
    app = create_standalone_app()
    if service is None:
        board = Board()
        frames = Webcam() if os.environ.get('BUCKL_FRAME_SOURCE') == 'webcam' else board
        if frames is board and not board.configured:
            raise SystemExit('Set BUCKL_BOARD_URL, or BUCKL_FRAME_SOURCE=webcam')
        service = BucklService(board, face=FaceReader(), frame_source=frames)
        service.start()
    app.state.buckl = service
    before = len(app.router.routes)
    app.include_router(build_router(service))
    # The standalone app may serve the built web app with a catch-all route; /buckl must win.
    new = app.router.routes[before:]
    app.router.routes[:] = new + app.router.routes[:before]
    return app


app = create_buckl_app() if os.environ.get('BUCKL_NO_AUTOSTART') != '1' else None
