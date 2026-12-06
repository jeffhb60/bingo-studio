"""The OpenAPI version and package version describe the same release."""

import tomllib
from pathlib import Path

from bingo_studio.main import create_app


def test_openapi_matches_package_version():
    root = Path(__file__).resolve().parents[2]
    with (root / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    assert create_app().openapi()["info"]["version"] == version
