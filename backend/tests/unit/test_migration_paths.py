import os
from pathlib import Path

from alembic.config import Config


def test_migration_import_paths_keep_directory_names_with_spaces_and_commas(tmp_path: Path) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    paths: list[str] = [str(tmp_path / "review data"), str(tmp_path / "revision, 2")]
    config.set_main_option("prepend_sys_path", os.pathsep.join(paths))

    assert config.get_prepend_sys_paths_list() == paths
