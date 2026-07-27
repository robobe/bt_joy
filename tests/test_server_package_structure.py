from pathlib import Path


def test_server_top_level_contains_only_entrypoint_cli_and_package_marker() -> None:
    server_dir = Path(__file__).parents[1] / "bt_joy" / "server"

    top_level_python_files = sorted(path.name for path in server_dir.glob("*.py"))

    assert top_level_python_files == ["__init__.py", "cli.py", "main.py"]
