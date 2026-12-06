"""Tests for the read-only stats API used by overlays (e.g. AimtrainerOBS)."""

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest

_DB_FILE = os.path.join(tempfile.mkdtemp(), "test_matches.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_FILE}"

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

import main  # noqa: E402
from database import engine  # noqa: E402
from models import Match, Player  # noqa: E402
from stats_utils import duration_to_seconds, kills_per_minute  # noqa: E402


def _raw(xuid: str, kills: int) -> str:
    return json.dumps({
        "Players": [{
            "PlayerId": f"xuid({xuid})",
            "PlayerTeamStats": [{"TeamId": 0, "Stats": {"CoreStats": {"Kills": kills}}}],
        }]
    })


@pytest.fixture()
def client():
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    main.invalidate_leaderboard_cache()
    with Session(engine) as db:
        fast = Player(xuid="111", gamertag="FastGuy")
        slow = Player(xuid="222", gamertag="SlowGuy")
        db.add(fast)
        db.add(slow)
        db.commit()
        db.refresh(fast)
        db.refresh(slow)
        base = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        rows = [
            # player, match_id, duration, kills, valid, minutes after base
            (fast, "m1", timedelta(minutes=4), 100, True, 0),
            (fast, "m2", timedelta(minutes=3, seconds=20), 100, True, 10),
            (fast, "m3", timedelta(minutes=2), 40, False, 20),  # invalid: ignored
            (slow, "m4", timedelta(minutes=5), 100, True, 5),
        ]
        for player, mid, dur, kills, valid, offset in rows:
            db.add(Match(
                match_id=mid,
                player_id=player.id,
                duration=str(dur),
                played_at=base + timedelta(minutes=offset),
                raw_match_stats=_raw(player.xuid, kills),
                is_valid=valid,
            ))
        db.commit()
    return TestClient(main.app)  # no context manager: skip the background updater


def test_duration_to_seconds_formats():
    assert duration_to_seconds("0:03:20") == 200
    assert duration_to_seconds("0:03:20.500000") == pytest.approx(200.5)
    assert duration_to_seconds("1 day, 0:00:01") == 86401
    assert duration_to_seconds("PT3M20.5S") == pytest.approx(200.5)
    assert duration_to_seconds("garbage") is None
    assert duration_to_seconds("") is None


def test_kills_per_minute():
    assert kills_per_minute(100, 200) == 30.0
    assert kills_per_minute(None, 200) is None
    assert kills_per_minute(100, 0) is None


def test_player_best(client):
    r = client.get("/api/players/fastguy/best")  # case-insensitive
    assert r.status_code == 200
    body = r.json()
    assert body["gamertag"] == "FastGuy"
    assert body["rank"] == 1
    assert body["target_kills"] == 100
    assert body["best"]["match_id"] == "m2"
    assert body["best"]["duration_seconds"] == 200
    assert body["best"]["kills"] == 100
    assert body["best"]["kills_per_minute"] == 30.0


def test_player_best_unknown_player(client):
    assert client.get("/api/players/nobody/best").status_code == 404


def test_player_stats(client):
    body = client.get("/api/players/FastGuy/stats?recent=1").json()
    assert body["valid_runs"] == 2
    assert body["best"]["match_id"] == "m2"
    assert body["average_duration_seconds"] == 220
    assert len(body["recent"]) == 1
    assert body["recent"][0]["match_id"] == "m2"  # newest first


def test_world_record(client):
    body = client.get("/api/records/best").json()
    assert body["gamertag"] == "FastGuy"
    assert body["best"]["duration_seconds"] == 200


def test_leaderboard_has_seconds(client):
    board = client.get("/api/leaderboard").json()
    assert [e["gamertag"] for e in board] == ["FastGuy", "SlowGuy"]
    assert board[1]["duration_seconds"] == 300


def test_cors_header_on_get(client):
    r = client.get("/api/players/FastGuy/best", headers={"Origin": "http://localhost:8765"})
    assert r.headers.get("access-control-allow-origin") == "*"
