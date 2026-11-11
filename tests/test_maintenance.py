"""Exercise the adopted note checker with valid and invalid project trees."""

import subprocess
import sys
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/notes_guard.py"


@pytest.mark.parametrize(
    ("state", "header", "expected"),
    [
        ("proposed", "Status: proposed", 0),
        ("proposed", "Status: implemented", 1),
        ("proposed", "Status: proposed\nNo blank line", 1),
    ],
)
def test_note_contract(tmp_path, state, header, expected):
    note = tmp_path / f".agents/notes/{state}/architecture/2026-11-11-example.md"
    note.parent.mkdir(parents=True)
    note.write_text(f"# Agent Note: Example\n\n{header}\n\nReason and acceptance.\n")
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(tmp_path)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == expected, result.stdout + result.stderr


def test_missing_notes_is_not_success(tmp_path):
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--root", str(tmp_path)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
