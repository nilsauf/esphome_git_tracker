"""Load the pure modules without executing ESPHome's component entry point."""

from pathlib import Path

__path__ = [str(Path(__file__).resolve().parents[2] / "components" / "git_tracker")]
