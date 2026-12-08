"""Run the real app against the in-process fake Spotify, for Playwright and demos.

Never talks to Spotify: ``spotify_client.urlopen`` is replaced by the fake before the
app starts. ``GET /__e2e/login`` logs the browser in through the real PKCE callback.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from fastapi import Request  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402

from backend.app import auth, spotify_client  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from tests.fakes.scenario import seeded_fake  # noqa: E402


def build(port: int):
    fake = seeded_fake()
    spotify_client.urlopen = fake.urlopen
    data_dir = Path(tempfile.mkdtemp(prefix="curator-e2e-"))
    settings = Settings(data_dir=data_dir, static_dir=ROOT / "dist", spotify_client_id="e2e-client",
                        spotify_redirect_uri=f"http://127.0.0.1:{port}/auth/callback", session_secret="e2e")  # noqa: S106
    app = create_app(settings)

    @app.get("/__e2e/login", include_in_schema=False)
    def e2e_login(request: Request):
        # Reuse the real flow: build the authorize URL, approve it on the fake, hit the callback.
        state, (verifier, challenge) = "e2e-state", auth.pkce_pair()
        request.session["spotify_oauth_state"] = state
        request.session["spotify_oauth_verifier"] = verifier
        url = auth.authorize_url(settings, settings.spotify_redirect_uri, state, challenge)
        code = fake.approve(url)
        return RedirectResponse(f"/auth/callback?code={code}&state={state}")

    app.state.fake = fake
    return app


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(build(port), host="127.0.0.1", port=port, log_level="warning")
