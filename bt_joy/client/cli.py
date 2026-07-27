"""Command-line parser that returns client CLI option dataclasses only."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import click

from bt_joy.client.common.errors import CliParseError, CliParseExit
from bt_joy.client.config.models import LOG_LEVELS, CliOptions, CommandName


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--log-level",
    type=click.Choice(LOG_LEVELS, case_sensitive=False),
    help="Set diagnostic log verbosity.",
)
@click.pass_context
def _cli(ctx: click.Context, log_level: str | None) -> None:
    """Joystick client command group."""

    ctx.obj = {"log_level": _normalize_log_level(log_level)}


@_cli.command(CommandName.VERSION)
@click.pass_context
def version_command(ctx: click.Context) -> CliOptions:
    """Print the client version."""

    return _make_options(ctx, command=CommandName.VERSION)


@_cli.command(CommandName.DUMP_CONFIG)
@click.option(
    "-c",
    "--config",
    "config_path",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Path to client YAML configuration. Uses the packaged default when omitted.",
)
@click.pass_context
def dump_config_command(ctx: click.Context, config_path: Path | None) -> CliOptions:
    """Print the loaded client YAML configuration."""

    return _make_options(ctx, command=CommandName.DUMP_CONFIG, config_path=config_path)


@_cli.command(CommandName.RUN)
@click.option("-c", "--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("-d", "--device-path")
@click.option("-f", "--poll-rate-hz", type=float)
@click.option("-k", "--keep-alive-rate-hz", type=float)
@click.option("-t", "--keep-alive-timeout-sec", type=float)
@click.pass_context
def run_command(
    ctx: click.Context,
    config_path: Path | None,
    device_path: str | None,
    poll_rate_hz: float | None,
    keep_alive_rate_hz: float | None,
    keep_alive_timeout_sec: float | None,
) -> CliOptions:
    """Run the joystick client."""

    return _make_options(
        ctx,
        command=CommandName.RUN,
        config_path=config_path,
        device_path=device_path,
        poll_rate_hz=poll_rate_hz,
        keep_alive_rate_hz=keep_alive_rate_hz,
        keep_alive_timeout_sec=keep_alive_timeout_sec,
    )


@_cli.command(CommandName.SHOW)
@click.option("-c", "--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def show_command(ctx: click.Context, config_path: Path | None) -> CliOptions:
    """Show joystick input and mapped channel output."""

    return _make_options(ctx, command=CommandName.SHOW, config_path=config_path)


@_cli.command(CommandName.JTEST)
@click.option("-d", "--device-path")
@click.pass_context
def jtest_command(ctx: click.Context, device_path: str | None) -> CliOptions:
    """Show raw joystick input changes."""

    return _make_options(ctx, command=CommandName.JTEST, device_path=device_path)


@_cli.command(CommandName.CALIBRATION)
@click.option("-c", "--config", "config_path", type=click.Path(dir_okay=False, path_type=Path))
@click.option("-d", "--device-path")
@click.option(
    "-o",
    "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Directory for generated client and mapping YAML files. Defaults to ./output.",
)
@click.pass_context
def calibration_command(
    ctx: click.Context,
    config_path: Path | None,
    device_path: str | None,
    output_dir: Path | None,
) -> CliOptions:
    """Run joystick calibration."""

    return _make_options(
        ctx,
        command=CommandName.CALIBRATION,
        config_path=config_path,
        device_path=device_path,
        output_dir=output_dir,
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
        result = _cli.main(args=args, prog_name="bt-joy", standalone_mode=False)
    except click.exceptions.Exit as exc:
        raise CliParseExit(exc.exit_code) from exc
    except click.ClickException as exc:
        raise CliParseError(str(exc), exc.exit_code) from exc
    if result is None or result == 0:
        raise CliParseExit(0)
    if not isinstance(result, CliOptions):
        raise CliParseError("failed to parse client command")
    return result
