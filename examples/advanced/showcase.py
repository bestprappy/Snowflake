"""Build the five-key demo place locally using Snowflake's installation path."""
import tempfile
from pathlib import Path

from snowflake_vfx import ability, cli

KEYS = {"thunder_relay": "F", "windings": "Q", "leviathan": "E", "silk_rift": "T", "forge": "V"}
ROOT = Path(__file__).resolve().parent


def build():
    with tempfile.TemporaryDirectory() as temp:
        place = None
        for name, key in KEYS.items():
            result = cli.compile_named(name, ROOT, cli.Quality.high, key=key)
            if result.errors:
                raise ValueError(result.errors)
            package = ability.package(result, key, cooldown=2, demo=True)
            data = ability.transform(place, name, package, result.files[f"{name}.preview.rbxlx"])
            place = Path(temp) / f"{name}.rbxlx"
            place.write_bytes(data)
        path = ROOT / "build" / "SnowflakeShowcase.rbxlx"
        cli.write_file(path, data, False)
        print(path)


if __name__ == "__main__":
    build()
