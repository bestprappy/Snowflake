
import pytest

from snowflake_vfx import project
from snowflake_vfx.build import Result
from snowflake_vfx.cache import Cache

TEMPLATES = project.TEMPLATES


@pytest.fixture(scope="session")
def ice(tmp_path_factory) -> Result:
    effect = project.load_effect(TEMPLATES / "ice_combo.sfx.yaml")
    return Result(effect, cache=Cache(tmp_path_factory.mktemp("cache")))
