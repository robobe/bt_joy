from pathlib import Path


def test_client_top_level_contains_only_entrypoint_cli_and_package_marker() -> None:
    client_dir = Path(__file__).parents[1] / "bt_joy" / "client"

    top_level_python_files = sorted(path.name for path in client_dir.glob("*.py"))

    assert top_level_python_files == ["__init__.py", "cli.py", "main.py"]
