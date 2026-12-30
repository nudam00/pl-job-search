from pathlib import Path
from unittest.mock import Mock

import pytest

from pl_job_search import cli
from pl_job_search.assess_command import AssessOptions


def test_collect_gets_the_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    collect = Mock(return_value=7)
    monkeypatch.setattr(cli, "collect", collect)

    assert cli.main(["collect", "in.csv", "out.jsonl"]) == 7

    collect.assert_called_once_with(Path("in.csv"), Path("out.jsonl"))


def test_assess_gets_the_paths_and_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    assess = Mock(return_value=7)
    monkeypatch.setattr(cli, "assess", assess)

    assert cli.main(["assess", "o", "c", "h", "s"]) == 7

    assess.assert_called_once_with(
        AssessOptions(
            offers=Path("o"),
            cv=Path("c"),
            history=Path("h"),
            shortlist=Path("s"),
            threshold=2.0,
            exclusions=None,
            max_required_years=5,
        )
    )


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (["--threshold", "5"], "--threshold: must be between 0 and 4"),
        (["--threshold", "nan"], "--threshold: must be between 0 and 4"),
        (["--threshold", "x"], "--threshold: invalid float value: 'x'"),
        (["--max-required-years", "-1"], "--max-required-years: must be nonnegative"),
        (["--max-required-years", "x"], "--max-required-years: invalid int value: 'x'"),
    ],
)
def test_wrong_option_values(
    capsys: pytest.CaptureFixture[str], options: list[str], message: str
) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["assess", "o", "c", "h", "s", *options])

    assert error.value.code == 2
    assert message in capsys.readouterr().err


def test_help_shows_defaults(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["assess", "--help"])

    assert error.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "(default: 2.0)" in text
    assert "(default: 5)" in text


def test_missing_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main([])

    assert error.value.code == 2
    assert "usage: pl-job-search" in capsys.readouterr().err
