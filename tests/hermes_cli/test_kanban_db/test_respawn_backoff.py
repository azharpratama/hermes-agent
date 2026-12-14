"""Respawn-guard backoff for consecutive rate-limited runs (#169749)."""

from __future__ import annotations

from pathlib import Path

import pytest
from hermes_cli import kanban_db as kb
from hermes_cli import kanban_db_connect as kbc
from hermes_cli import kanban_db_dispatch as kbd


@pytest.fixture
def kanban_home(tmp_path, monkeypatch):
    """Isolated HERMES_HOME with an empty kanban DB."""
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    kb.init_db()
    return home


def test_respawn_guard_backs_off_consecutive_rate_limit_hits(kanban_home, monkeypatch):
    """Consecutive quota-wall hits double the wait instead of burning one
    worker run per flat cooldown window through a multi-hour outage (#169749).
    The first hit keeps the plain cooldown and its reason."""
    import hermes_cli.kanban_db as _kb

    monkeypatch.setenv("HERMES_KANBAN_RATE_LIMIT_COOLDOWN_SECONDS", "100")
    now = 6_000_000

    with kbc.connect() as conn:
        tid = kb.create_task(conn, title="rl-backoff", assignee="a")
        for offset in (0, 1, 2):
            conn.execute(
                "INSERT INTO task_runs (task_id, status, started_at, ended_at, outcome) "
                "VALUES (?, 'rate_limited', ?, ?, 'rate_limited')",
                (tid, now - offset - 10, now - offset),
            )
        conn.execute(
            "UPDATE tasks SET status='ready', last_failure_error=? WHERE id=?",
            ("pid 1 exited rate-limited (quota wall) — requeued", tid),
        )
        conn.commit()

        # Third consecutive hit: 100s * 2^2 = 400s, so +300s is still inside it.
        monkeypatch.setattr(_kb.time, "time", lambda: now + 300)
        assert kbd.check_respawn_guard(conn, tid) == "rate_limit_backoff"

        # Past the doubled cooldown the card probes again.
        monkeypatch.setattr(_kb.time, "time", lambda: now + 401)
        assert kbd.check_respawn_guard(conn, tid) is None

        # A single trailing hit keeps the plain base cooldown and reason.
        conn.execute("DELETE FROM task_runs WHERE task_id=?", (tid,))
        conn.execute(
            "INSERT INTO task_runs (task_id, status, started_at, ended_at, outcome) "
            "VALUES (?, 'rate_limited', ?, ?, 'rate_limited')",
            (tid, now - 10, now),
        )
        conn.commit()
        monkeypatch.setattr(_kb.time, "time", lambda: now + 50)
        assert kbd.check_respawn_guard(conn, tid) == "rate_limit_cooldown"
