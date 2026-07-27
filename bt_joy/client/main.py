"""Application entrypoint and command dispatcher for the joystick client."""

from __future__ import annotations

from collections.abc import Sequence
import logging
import sys

try:
    from loguru import logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logger = logging.getLogger(__name__)

from bt_joy.client.cli import parse_cli_args
from bt_joy.client.commands import calibration as command_calibration
from bt_joy.client.commands import dump_config as command_dump_config
from bt_joy.client.commands import jtest as command_jtest
from bt_joy.client.commands import run as command_run
from bt_joy.client.commands import show as command_show
from bt_joy.client.commands import version as command_version
from bt_joy.client.common.errors import CliParseError, CliParseExit, CommandError
from bt_joy.client.config.builder import ClientConfigBuilder, ConfigValidationError
from bt_joy.client.config.loader import ConfigLoadError
from bt_joy.client.config.loader import YamlConfigLoader
from bt_joy.client.config.models import LOG_LEVELS, CliOptions, ClientConfig, CommandName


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


def build_config_for_command(options: CliOptions) -> ClientConfig | None:
    """Load and build config for commands that require validated config."""

    if options.command not in CommandName.CONFIG_BACKED:
        return None

    raw_config = YamlConfigLoader().load(options.config_path)
    return ClientConfigBuilder().build(raw_config, options)


def dispatch_command(options: CliOptions, config: ClientConfig | None = None) -> None:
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
    if options.command == CommandName.SHOW:
        command_show.execute(options, config)
        return
    if options.command == CommandName.JTEST:
        command_jtest.execute(options, config)
        return
    if options.command == CommandName.CALIBRATION:
        command_calibration.execute(options, config)
        return
    raise CommandError(f"unknown client command: {options.command}")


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
    logger.setLevel(logging_level)


def _log_error(message: str, *args: object) -> None:
    try:
        logger.error(message, *args)
    except TypeError:
        logger.error(message.replace("{}", "%s"), *args)


if __name__ == "__main__":
    main()
