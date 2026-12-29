import pytest
import structlog

from pl_job_search.log_setup import configure_logging


def test_logs_escape_control_characters(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()

    structlog.get_logger().error(
        "failed", error="a\x1b[31m\u202e\nb", url="q\x1bz", company="Łódź"
    )

    output = capsys.readouterr().err
    assert "\x1b" not in output
    assert "\u202e" not in output
    assert output.count("\n") == 1
    assert "Łódź" in output
