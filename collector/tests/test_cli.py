import argparse

import pytest

from foodie_collector import cli
from foodie_collector.cli import build_parser, parse_country_argument


def test_parse_country_argument_normalises_case_and_spaces():
    assert parse_country_argument(" pt ") == "PT"


@pytest.mark.parametrize("value", ["Portugal", "P", "P1", ""])
def test_parse_country_argument_rejects_non_iso_codes(value):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_country_argument(value)


@pytest.mark.parametrize("command", ["restaurants", "boundaries"])
def test_osm_commands_accept_repeated_countries(command):
    args = build_parser().parse_args([command, "--country", "PT", "--country", "es"])
    assert args.country == ["PT", "ES"]


@pytest.mark.parametrize("command", ["restaurants", "boundaries"])
def test_osm_commands_require_a_country(command, capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args([command])


def test_city_mode_is_gone():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["restaurants", "--city", "Porto,PT"])


def test_unsupported_country_fails_before_any_request(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost/db")
    settings_class = cli.CollectorSettings
    monkeypatch.setattr(cli, "CollectorSettings", lambda: settings_class(_env_file=None))
    monkeypatch.setattr(cli, "make_engine", lambda settings: pytest.fail("must not connect"))
    assert cli.main(["restaurants", "--country", "PT", "--country", "US"]) == 2
