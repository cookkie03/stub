"""A realistic seeded library for e2e runs and the synthetic matching evaluation."""
from __future__ import annotations

from tests.fakes.spotify import FakeSpotify, make_track

TARGETS = {
    "p-mainstage": ("mīdnįght røōm", ["Avicii", "Alesso", "Hardwell", "Nicky Romero"]),
    "p-groove": ("garage club", ["Fisher", "Chris Lake", "John Summit", "Dom Dolla"]),
    "p-slowburn": ("slow tide", ["Bonobo", "Tycho", "Ólafur Arnalds", "Rival Consoles"]),
}


def seeded_fake() -> FakeSpotify:
    fake = FakeSpotify(user_id="luca", display_name="Luca")
    n = 0
    for playlist_id, (name, artists) in TARGETS.items():
        tracks = []
        for i in range(36):
            n += 1
            tracks.append(make_track(f"tr{n:04d}", f"{name.title()} {i + 1}", [artists[i % len(artists)]],
                                     duration_ms=180_000 + 1000 * (i % 60)))
        fake.add_playlist(playlist_id, name, tracks)
    inbox = []
    for i in range(12):
        n += 1
        pool = list(TARGETS.values())[i % 3][1]
        inbox.append(make_track(f"tr{n:04d}", f"Inbox Song {i + 1}", [pool[i % len(pool)]]))
    fake.add_playlist("p-inbox", "Inbox", inbox)
    radar = []
    for i in range(6):
        n += 1
        radar.append(make_track(f"tr{n:04d}", f"Radar Song {i + 1}", ["Unknown Artist"]))
    fake.add_playlist("p-radar", "Release Radar", radar, owner_id="spotify", owner_name="Spotify")
    for i in range(8):
        n += 1
        fake.add_saved(make_track(f"tr{n:04d}", f"Liked Song {i + 1}", [list(TARGETS.values())[i % 3][1][0]]))
    return fake
