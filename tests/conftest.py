from pathlib import Path

import pytest

from snowflake_vfx import spec
from snowflake_vfx.build import Result
from snowflake_vfx.cache import Cache

TEMPLATES = Path(spec.__file__).parent / "templates"


@pytest.fixture(scope="session")
def ice(tmp_path_factory) -> Result:
    effect = spec.load_effect(TEMPLATES / "ice_combo.sfx.yaml")
    return Result(effect, cache=Cache(tmp_path_factory.mktemp("cache")))
