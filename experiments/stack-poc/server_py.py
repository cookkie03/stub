"""The real Stub app on a given data folder, plus the same Library slice with a declared contract under /typed.

    python server_py.py DATA_DIR PORT      serve
    python server_py.py --openapi FILE     write the contract of the /typed routes
"""
import json
import sys
from pathlib import Path
from typing import Annotated

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.api import library  # noqa: E402
from backend.app.api.deps import active_user_id, db_of  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.track_query import TrackQuery  # noqa: E402
from fastapi import APIRouter, FastAPI, Query, Request  # noqa: E402

from contract import SimilarPage, TrackPage  # noqa: E402

router = APIRouter(prefix="/typed")


@router.get("/tracks", response_model=TrackPage)
def tracks(query: Annotated[TrackQuery, Query()], request: Request):
    return library.tracks(query, request)


@router.get("/tracks/{track_id}/similar", response_model=SimilarPage)
def similar(track_id: str, request: Request):
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return {"similar": library._similar(db, track_id, uid)}


if __name__ == "__main__":
    if sys.argv[1] == "--openapi":
        contract = FastAPI(title="Stub PoC")
        contract.include_router(router)
        Path(sys.argv[2]).write_text(json.dumps(contract.openapi(), indent=1) + "\n")
    else:
        import uvicorn

        app = create_app(Settings(data_dir=Path(sys.argv[1]), static_dir=Path("none"), session_secret="poc"))  # noqa: S106
        app.include_router(router)
        uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[2]), log_level="warning")
