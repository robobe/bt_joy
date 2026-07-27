"""Command-line parser that returns server CLI option dataclasses only."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import click

from bt_joy.server.common.errors import CliParseError, CliParseExit
from bt_joy.server.config.models import LOG_LEVELS, CliOptions, CommandName


@click.group(
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog=(
        "\b\n"
        "Examples:\n"
        "  bt-joy-server run -c server.yaml -p 5010\n"
        "  bt-joy-server run_mavlink -c server.yaml\n"
        "  bt-joy-server dump_config -c server.yaml > effective-server.yaml\n"
    ),
)
@click.option(
    "--log-level",
    type=click.Choice(LOG_LEVELS, case_sensitive=False),
    help="Set diagnostic log verbosity.",
)
@click.pass_context
def _cli(ctx: click.Context, log_level: str | None) -> None:
    """Joystick server command group."""

    ctx.obj = {"log_level": _normalize_log_level(log_level)}


@_cli.command(CommandName.VERSION)
@click.pass_context
def version_command(ctx: click.Context) -> CliOptions:
    """Print the server version."""

    return _make_options(ctx, command=CommandName.VERSION)


@_cli.command(CommandName.DUMP_CONFIG)
@click.option(
    "-c",
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Path to server YAML configuration. Uses built-in defaults when omitted.",
)
@click.pass_context
def dump_config_command(ctx: click.Context, config_path: Path | None) -> CliOptions:
    """Print the loaded server YAML configuration."""

    return _make_options(ctx, command=CommandName.DUMP_CONFIG, config_path=config_path)


@_cli.command(CommandName.RUN)
@click.option("-c", "--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("-a", "--bind-host")
@click.option("-p", "--bind-port", type=int)
@click.option("-t", "--joystick-timeout-s", type=float)
@click.pass_context
def run_command(
    ctx: click.Context,
    config_path: Path | None,
    bind_host: str | None,
    bind_port: int | None,
    joystick_timeout_s: float | None,
) -> CliOptions:
    """Run the joystick server."""

    return _make_options(
        ctx,
        command=CommandName.RUN,
        config_path=config_path,
        bind_host=bind_host,
        bind_port=bind_port,
        joystick_timeout_s=joystick_timeout_s,
    )


@_cli.command(CommandName.RUN_MAVLINK)
@click.option("-c", "--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def run_mavlink_command(ctx: click.Context, config_path: Path | None) -> CliOptions:
    """Run the MAVLink listener event printer."""

    return _make_options(
        ctx,
        command=CommandName.RUN_MAVLINK,
        config_path=config_path,
    )


def _make_options(ctx: click.Context, **kwargs: object) -> CliOptions:
    return CliOptions(log_level=_context_log_level(ctx), **kwargs)


def _context_log_level(ctx: click.Context) -> str | None:
    if not isinstance(ctx.obj, dict):
        return None
    value = ctx.obj.get("log_level")
    return None if value is None else str(value)


def _normalize_log_level(log_level: str | None) -> str | None:
    return None if log_level is None else log_level.upper()


def parse_cli_args(args: Sequence[str] | None = None) -> CliOptions:
    """Parse command-line arguments into a `CliOptions` value."""

    try:
        result = _cli.main(args=args, prog_name="bt-joy-server", standalone_mode=False)
    except click.exceptions.Exit as exc:
        raise CliParseExit(exc.exit_code) from exc
    except click.ClickException as exc:
        raise CliParseError(str(exc), exc.exit_code) from exc
    if result is None or result == 0:
        raise CliParseExit(0)
    if not isinstance(result, CliOptions):
        raise CliParseError("failed to parse server command")
    return result
