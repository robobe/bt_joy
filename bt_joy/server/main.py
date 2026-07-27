"""Application entrypoint and command dispatcher for the joystick server."""

from __future__ import annotations

from collections.abc import Sequence
import logging
import sys

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.server.cli import parse_cli_args
from bt_joy.server.commands import dump_config as command_dump_config
from bt_joy.server.commands import run as command_run
from bt_joy.server.commands import run_mavlink as command_run_mavlink
from bt_joy.server.commands import version as command_version
from bt_joy.server.common.errors import CliParseError, CliParseExit, CommandError
from bt_joy.server.config.builder import ConfigValidationError, ServerConfigBuilder
from bt_joy.server.config.loader import ConfigLoadError, YamlConfigLoader
from bt_joy.server.config.models import LOG_LEVELS, CliOptions, CommandName, ServerConfig


def main(args: Sequence[str] | None = None, standalone_mode: bool = True) -> None:
    try:
        options = parse_cli_args(args)
    except CliParseExit as exc:
        _handle_exit(exc.exit_code, standalone_mode)
        return
    except CliParseError as exc:
        _configure_logging("INFO")
        _handle_error(exc.message, exc.exit_code, standalone_mode)
        return

    try:
        config = build_config_for_command(options)
        _configure_logging(
            config.log_level if config is not None else options.log_level or "INFO"
        )
        dispatch_command(options, config)
    except (ConfigLoadError, ConfigValidationError, CommandError) as exc:
        _configure_logging(options.log_level or "INFO")
        _handle_error(str(exc), getattr(exc, "exit_code", 1), standalone_mode)
        return


def build_config_for_command(options: CliOptions) -> ServerConfig | None:
    """Load and build config for commands that require validated config."""

    if options.command not in CommandName.CONFIG_BACKED:
        return None

    raw_config = YamlConfigLoader().load(options.config_path)
    return ServerConfigBuilder().build(raw_config, options)


def dispatch_command(options: CliOptions, config: ServerConfig | None = None) -> None:
    """Select and execute the requested command module."""

    if options.command == CommandName.VERSION:
        command_version.execute(options, config)
        return
    if options.command == CommandName.DUMP_CONFIG:
        command_dump_config.execute(options, config)
        return
    if options.command == CommandName.RUN:
        command_run.execute(options, config)
        return
    if options.command == CommandName.RUN_MAVLINK:
        command_run_mavlink.execute(options, config)
        return
    raise CommandError(f"unknown server command: {options.command}")


def _handle_error(message: str, exit_code: int, standalone_mode: bool) -> None:
    if not standalone_mode:
        raise CommandError(message, exit_code)
    _log_error(message)
    raise SystemExit(exit_code)


def _handle_exit(exit_code: int, standalone_mode: bool) -> None:
    if not standalone_mode:
        raise CliParseExit(exit_code)
    raise SystemExit(exit_code)


def _configure_logging(log_level: str) -> None:
    level = log_level.upper()
    if level not in LOG_LEVELS:
        level = "INFO"
    if hasattr(logger, "remove") and hasattr(logger, "add"):
        logger.remove()
        logger.add(
            sys.stderr,
            level=level,
            format="<green>{time:HH:mm:ss.SSS}</green> | <level>{level:<8}</level> | {module}:{line} | {message}",
        )
        return
    logging_level = getattr(logging, level, logging.INFO)
    if hasattr(logger, "setLevel"):
        logger.setLevel(logging_level)


def _log_error(message: str, *args: object) -> None:
    try:
        logger.error(message, *args)
    except TypeError:
        logger.error(message.replace("{}", "%s"), *args)


if __name__ == "__main__":
    main()
