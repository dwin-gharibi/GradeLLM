from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
EMITTERS = REPO / "backend" / "gradellm" / "notifications" / "emitters.py"
APP = REPO / "frontend" / "src" / "app"

_TARGET = re.compile(r"""target_path\s*=\s*f?["'](?P<path>/[^"']*)["']""")


def emitted_paths() -> list[str]:
    return [match.group("path") for match in _TARGET.finditer(EMITTERS.read_text())]


def route_exists(path: str) -> bool:
    route = path.split("?", 1)[0].strip("/")
    if not route:
        return (APP / "page.tsx").exists()

    directory = APP
    for segment in route.split("/"):
        if segment.startswith("{"):
            dynamic = [
                child
                for child in directory.iterdir()
                if child.is_dir() and child.name.startswith("[")
            ]
            if not dynamic:
                return False
            directory = dynamic[0]
            continue
        candidate = directory / segment
        if not candidate.is_dir():
            return False
        directory = candidate
    return (directory / "page.tsx").exists()


@pytest.mark.skipif(not APP.exists(), reason="the console is not in this checkout")
@pytest.mark.parametrize("path", emitted_paths())
def test_the_console_has_a_page_for_every_notification_target(path):
    assert route_exists(path), (
        f"notifications route to {path!r}, which the console does not serve. "
        "Either add the page or point the emitter at one that exists."
    )
