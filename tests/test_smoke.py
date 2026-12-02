import warehouse_optimizer


def test_version_is_semver() -> None:
    parts = warehouse_optimizer.__version__.split(".")
    assert len(parts) == 3
    assert all(p.isdigit() for p in parts)
