"""
Playlist parsing against the Spotify Web API shapes before and after Feb 2026.

Spotify renamed playlist "tracks" to "items" and each entry's "track" to "item":
https://developer.spotify.com/documentation/web-api/references/changes/february-2026
"""

import pytest

from backend.music_dl.types import playlist as playlist_module
from backend.spotify_manager import SpotifyManager

TRACK = {
    "id": "t1",
    "name": "Song",
    "uri": "spotify:track:t1",
    "type": "track",
    "artists": [{"name": "A"}, {"name": "B"}],
    "album": {"name": "Album", "images": [{"url": "art", "width": 1, "height": 1}]},
    "duration_ms": 1000,
    "disc_number": 1,
    "track_number": 1,
    "explicit": False,
    "external_urls": {"spotify": "https://open.spotify.com/track/t1"},
}


class InlineExecutor:
    """Runs submitted work at once, so no thread or event loop is needed."""

    def submit(self, fn):
        from concurrent.futures import Future

        future = Future()
        future.set_result(fn())
        return future

    def shutdown(self, *args, **kwargs):
        pass


class FakeSpotify:
    def __init__(self, contents_key, entry_key):
        self.contents_key = contents_key
        self.entry_key = entry_key

    def current_user_playlists(self, limit):
        return {
            "items": [
                None,
                {
                    "id": "p1",
                    "name": "Mix",
                    "uri": "spotify:playlist:p1",
                    "images": None,
                    self.contents_key: {"total": 42},
                },
            ]
        }

    def playlist(self, url):
        return {
            "name": "Mix",
            "description": "",
            "external_urls": {"spotify": url},
            "owner": {"display_name": "Me"},
            "images": [],
        }

    def playlist_items(self, playlist_id, limit=100, additional_types=("track",)):
        return {"items": [{self.entry_key: None}, {self.entry_key: TRACK}], "next": None}


@pytest.fixture(params=[("items", "item"), ("tracks", "track")], ids=["current", "legacy"])
def spotify(request):
    return FakeSpotify(*request.param)


@pytest.fixture
def manager(qapp, spotify):
    mgr = SpotifyManager()
    mgr._executor.shutdown()
    mgr._executor = InlineExecutor()
    mgr._sp = spotify
    yield mgr
    mgr._sp = None


def test_playlists_load_with_track_count(manager):
    errors = []
    manager.errorOccurred.connect(errors.append)
    manager._refresh_playlists()

    assert errors == []
    assert [(p["id"], p["track_count"], p["image"]) for p in manager.get_playlists()] == [
        ("p1", 42, "")
    ]


def test_selecting_playlist_loads_tracks(manager):
    manager.select_spotify_playlist("p1")

    assert manager.get_spotify_tracks() == [
        {
            "id": "t1",
            "name": "Song",
            "uri": "spotify:track:t1",
            "artist": "A, B",
            "album": "Album",
            "duration_ms": 1000,
            "image": "art",
        }
    ]


def test_music_dl_playlist_metadata(monkeypatch, spotify):
    monkeypatch.setattr(playlist_module, "SpotifyClient", lambda: spotify)
    _, songs = playlist_module.Playlist.get_metadata("https://open.spotify.com/playlist/p1")

    assert [song.song_id for song in songs] == ["t1"]
