from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from warehouse_optimizer.api.app import create_app
from warehouse_optimizer.api.settings import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(log_format="text", results_dir=tmp_path, max_locations=50)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as c:
        yield c
