from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def event_samples() -> dict[str, tuple[Path, ...]]:
    """Файлы с образцами сообщений по имени события, от старой формы к новой."""
    samples_dir = Path(__file__).parent / "event_samples"
    return {
        event_dir.name: tuple(sorted(event_dir.glob("*.json")))
        for event_dir in samples_dir.iterdir()
        if event_dir.is_dir()
    }
