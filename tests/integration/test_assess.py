import csv
import hashlib
import json
import tempfile
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest
from pypdf.errors import DependencyError, PdfStreamError

from pl_job_search.cli import main
from pl_job_search.domain import Assessment, Exclusions
from pl_job_search.infra.storage import JsonlStore, read_exclusions
from tests.integration.assess_fakes import (
    Pdf,
    Run,
    decision,
    fallback_limit,
    offer,
    response,
    write_records,
)

pytestmark = pytest.mark.usefixtures("clock")


INSTRUCTIONS = "5e3b34af595b2aeef400adcc83bfda8048224ceedfad78d23bd6440c1e8dcfac"
LEVELS_JSON = "1de99eacece1222648f7ba09b552650ad846f325b457c434852bfe3ccbb80c3b"
RESPONSES_SYSTEM = "1beeb4ffc72740f92a9a5fe5950e0d8b5b1ee8a6bad25fcd9bb888babf90277d"
SCORER_INPUT = (
    '{"cv": "Python CV", "offer_title": "one engineer", '
    '"offer_description": "one work"}'
)


def sha256(text: str) -> str:
    """Return the hex SHA-256 digest of the text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_prompt_text_is_unchanged(run: Run) -> None:
    http = run.post(decision())
    assert run.main() == 0
    decisions = http.call_args.kwargs["json"]
    run.history.unlink()
    http = run.post(fallback_limit(), response())
    assert run.main() == 0
    responses = http.call_args.kwargs["json"]

    assert sha256(decisions["questions"][0]["instructions"]) == INSTRUCTIONS
    assert sha256(json.dumps(decisions["questions"][0]["levels"])) == LEVELS_JSON
    assert decisions["input"] == SCORER_INPUT
    assert sha256(responses["input"][0]["content"]) == RESPONSES_SYSTEM
    assert responses["input"][1]["content"] == SCORER_INPUT
    assert responses["store"] is False


def test_history_record_format(run: Run) -> None:
    run.post(decision())
    assert run.main() == 0
    record = json.loads(run.history.read_text(encoding="utf-8"))
    assert list(record) == [
        "url",
        "title",
        "company",
        "location",
        "date_posted",
        "score",
        "confidence",
        "assessed_at",
        "cv_hash",
        "rubric_version",
    ]
    assert record["rubric_version"] == "6:max-required-years=5"


def test_exclusion_drops_older_history_of_missing_offers(
    run: Run, tmp_path: Path
) -> None:
    run.post(decision())
    assert run.main() == 0
    write_records(run.offers, [])
    exclusions = tmp_path / "exclusions.json"
    exclusions.write_text(
        '{"exclude_title_keywords": ["engineer"], "exclude_offer_urls": [], '
        '"exclude_company_keywords": []}',
        encoding="utf-8",
    )
    history = run.history.read_bytes()

    assert run.main("--exclusions", str(exclusions)) == 0

    with run.shortlist.open(newline="", encoding="utf-8") as file:
        assert list(csv.DictReader(file)) == []
    assert run.history.read_bytes() == history


def test_cv_without_text_fails(run: Run) -> None:
    blank = Mock(pages=[Mock(extract_text=Mock(return_value=" "))])
    run.monkeypatch.setattr(
        "pl_job_search.infra.cv.pdf_reader.PdfReader", Mock(return_value=blank)
    )
    http = run.post()
    assert run.main() == 1
    http.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [PdfStreamError("broken"), DependencyError("cryptography is required for AES")],
)
def test_broken_pdf_fails(
    run: Run, capsys: pytest.CaptureFixture[str], error: Exception
) -> None:
    run.monkeypatch.setattr(
        "pl_job_search.infra.cv.pdf_reader.PdfReader", Mock(side_effect=error)
    )
    http = run.post()

    assert run.main() == 1

    http.assert_not_called()
    output = capsys.readouterr().err
    assert output.count("\n") == 1
    assert "Cannot read CV PDF" in output


@pytest.mark.parametrize(
    "key", ["sk-secret-ł", "sk-secret\r", "sk-secret\n", "sk-secret "]
)
def test_malformed_key_is_refused_without_printing_it(
    run: Run, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    run.monkeypatch.setenv("OPENAI_API_KEY", key)
    http = run.post()

    assert run.main() == 1

    http.assert_not_called()
    output = capsys.readouterr()
    assert output.err.count("\n") == 1
    assert "OPENAI_API_KEY" in output.err
    assert "sk-secret" not in output.out + output.err


def test_each_score_is_appended_to_unchanged_history(run: Run) -> None:
    old = Assessment("u", "t", None, None, None, 3, 1, "a", "h", "r")
    # Spacing that a rewrite of the file would not keep.
    old_line = json.dumps(asdict(old), separators=(",", ":")) + "\n"
    run.history.write_text(old_line, encoding="utf-8")
    write_records(run.offers, [offer("one"), offer("two")])
    seen: list[str] = []
    answers = iter([decision(), decision()])

    def post(_url: str, **_kwargs: object) -> httpx.Response:
        """Keep the history as it is before each score."""
        seen.append(run.history.read_text(encoding="utf-8"))
        return next(answers)

    run.monkeypatch.setattr(httpx, "post", post)

    assert run.main() == 0

    final = run.history.read_text(encoding="utf-8")
    assert seen[0] == old_line
    assert seen[1].startswith(old_line)
    assert seen[1].count("\n") == 2
    assert final.startswith(seen[1])
    assert run.saved_urls() == ["u", offer("one").url, offer("two").url]


@pytest.mark.parametrize("key", [None, ""])
def test_missing_key_fails_only_with_pending_offers(
    run: Run, capsys: pytest.CaptureFixture[str], key: str | None
) -> None:
    if key is None:
        run.monkeypatch.delenv("OPENAI_API_KEY")
    else:
        run.monkeypatch.setenv("OPENAI_API_KEY", key)
    http = run.post()

    assert run.main() == 1

    http.assert_not_called()
    output = capsys.readouterr().err
    assert output.count("\n") == 1
    assert "assessment_failed" in output
    assert "Set OPENAI_API_KEY to assess new offers" in output

    write_records(run.offers, [])
    assert run.main() == 0


def test_interrupt_keeps_saved_assessments_and_shortlist(
    run: Run, capsys: pytest.CaptureFixture[str]
) -> None:
    write_records(run.offers, [offer("one"), offer("two")])
    run.shortlist.write_text("old shortlist", encoding="utf-8")
    run.post(decision(), KeyboardInterrupt())

    assert run.main() == 130

    assert run.saved_urls() == [offer("one").url]
    assert run.shortlist.read_text(encoding="utf-8") == "old shortlist"
    output = capsys.readouterr().err
    assert "assessment_cancelled" in output
    assert "Traceback" not in output


@pytest.mark.parametrize(
    "options", [["--threshold", "5"], ["--max-required-years", "-1"]]
)
def test_wrong_arguments(run: Run, options: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        run.main(*options)
    assert error.value.code == 2


def test_exclusions_skip_scoring_and_shortlist() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        cv = root / "cv.pdf"
        history = root / "assessments.jsonl"
        shortlist = root / "shortlist.csv"
        exclusions = root / "exclusions.json"
        cv.write_bytes(b"CV")
        qa = offer("QA")
        tester = offer("tester")
        engineer = replace(offer("backend"), company=None)
        reviewed = offer("reviewed")
        company_match = replace(offer("partner"), company="ACME Systems")
        write_records(offers, [qa, tester, engineer, reviewed, company_match])
        exclusions.write_text(
            json.dumps(
                {
                    "exclude_title_keywords": ["qa", "TESTER"],
                    "exclude_company_keywords": ["acme"],
                    "exclude_offer_urls": [reviewed.url],
                }
            ),
            encoding="utf-8",
        )
        args = ["assess", str(offers), str(cv), str(history), str(shortlist)]

        excluded_args = [*args, "--exclusions", str(exclusions)]
        with (
            patch("pl_job_search.infra.cv.pdf_reader.PdfReader", return_value=Pdf()),
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch("httpx.post", return_value=decision()) as http,
        ):
            assert main(excluded_args) == 0
            assert http.call_count == 1
            assert main(args) == 0
            assert http.call_count == 5
            assert main(excluded_args) == 0
            assert http.call_count == 5

        assert len(JsonlStore(history, Assessment).read()) == 5
        with shortlist.open(newline="", encoding="utf-8") as file:
            assert [row["url"] for row in csv.DictReader(file)] == [engineer.url]


def test_exclusions_lists_may_be_empty(tmp_path: Path) -> None:
    path = tmp_path / "exclusions.json"
    path.write_text(
        '{"exclude_title_keywords": [], "exclude_offer_urls": [], "exclude_company_keywords": []}',
        encoding="utf-8",
    )
    assert read_exclusions(path) == Exclusions()


@pytest.mark.parametrize("contents", ["{", "[]"])
def test_exclusions_error_names_the_file(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "exclusions.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match=r"exclusions\.json: "):
        read_exclusions(path)


@pytest.mark.parametrize(
    "contents",
    [
        "{",
        "[]",
        '{"exclude_title_keywords": [], "exclude_offer_urls": []}',
        '{"exclude_title_keywords": ["QA"], "exclude_offer_urls": [42]}',
        '{"exclude_title_keywords": [""], "exclude_offer_urls": []}',
        '{"exclude_title_keywords": [], "exclude_offer_urls": [], "exclude_company_keywords": [42]}',
    ],
)
def test_invalid_exclusions_do_not_assess(contents: str) -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        exclusions = root / "exclusions.json"
        exclusions.write_text(contents, encoding="utf-8")
        args = [
            "assess",
            str(root / "offers.jsonl"),
            str(root / "cv.pdf"),
            str(root / "assessments.jsonl"),
            str(root / "shortlist.csv"),
            "--exclusions",
            str(exclusions),
        ]
        assert main(args) == 1
        assert not (root / "assessments.jsonl").exists()


def test_history_shortlist_threshold_and_cv_change() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        cv = root / "cv.pdf"
        history = root / "assessments.jsonl"
        shortlist = root / "shortlist.csv"
        cv.write_bytes(b"first CV")
        write_records(offers, [offer("one"), offer("two")])
        args = ["assess", str(offers), str(cv), str(history), str(shortlist)]

        def post(url, **kwargs):
            """Check the request and score the offer by its description."""
            assert kwargs["timeout"] == 120
            assert kwargs["follow_redirects"] is False
            assert url == "https://api.openai.com/v1/decisions"
            payload = kwargs["json"]
            assert payload["model"] == "gpt-6-luna"
            assert "Python CV" in payload["input"]
            return decision(3.2 if "one work" in payload["input"] else 1.2)

        with (
            patch(
                "pl_job_search.infra.cv.pdf_reader.PdfReader", return_value=Pdf()
            ) as pdf,
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch("httpx.post", side_effect=post) as http,
        ):
            assert main(args) == 0
            assert main(args) == 0
            assert http.call_count == 2
            assert pdf.call_count == 2

            assert main([*args, "--threshold", "1"]) == 0
            with shortlist.open(newline="", encoding="utf-8") as file:
                assert len(list(csv.DictReader(file))) == 2

            cv.write_bytes(b"changed CV")
            with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
                assert main(args) == 0
            assert http.call_count == 2
            write_records(offers, [offer("one"), offer("two"), offer("three")])
            assert main(args) == 0

        records = JsonlStore(history, Assessment).read()
        assert len(records) == 3
        assert records[-1].url == offer("three").url
        assert records[0].cv_hash != records[-1].cv_hash
        assert http.call_count == 3
        assert pdf.call_count == 5
        assert not history.with_suffix(".offers.jsonl").exists()
        with shortlist.open(newline="", encoding="utf-8") as file:
            assert [row["url"] for row in csv.DictReader(file)] == [offer("one").url]


def test_max_required_years_changes_prompt_and_assessment_reuse() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        offers = root / "offers.jsonl"
        history = root / "assessments.jsonl"
        cv = root / "cv.pdf"
        cv.write_bytes(b"CV")
        write_records(offers, [offer("backend")])
        args = [
            "assess",
            str(offers),
            str(cv),
            str(history),
            str(root / "shortlist.csv"),
        ]
        instructions = []

        def post(_url, **kwargs):
            """Record the instructions and return a score."""
            instructions.append(kwargs["json"]["questions"][0]["instructions"])
            return decision()

        with (
            patch("pl_job_search.infra.cv.pdf_reader.PdfReader", return_value=Pdf()),
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
            patch("httpx.post", side_effect=post),
        ):
            for years in (None, 5, 3):
                cli_args = (
                    args
                    if years is None
                    else [*args, "--max-required-years", str(years)]
                )
                assert main(cli_args) == 0

        assert len(instructions) == 2
        assert "more than 5 years" in instructions[0]
        assert "Requirements of 5 years or less remain eligible" in instructions[0]
        assert "5+ years is eligible" in instructions[0]
        assert "preferred" in instructions[0]
        assert "more than 3 years" in instructions[1]
        records = JsonlStore(history, Assessment).read()
        assert len(records) == 2
        assert records[0].rubric_version != records[1].rubric_version


def test_cv_text_is_not_cached(run: Run) -> None:
    cache = run.cv.with_suffix(".profile.json")
    run.post(decision())
    assert run.main() == 0
    assert not cache.exists()

    old = {"cv_hash": hashlib.sha256(b"CV").hexdigest(), "text": "Old CV"}
    cache.write_text(json.dumps(old), encoding="utf-8")
    run.history.unlink()
    http = run.post(decision())
    assert run.main() == 0

    assert "Python CV" in http.call_args.kwargs["json"]["input"]


@pytest.mark.parametrize("contents", [None, '{"url": "https'])
def test_expected_errors_are_one_line(
    run: Run, capsys: pytest.CaptureFixture[str], contents: str | None
) -> None:
    if contents is None:
        run.offers.unlink()
    else:
        run.offers.write_text(contents, encoding="utf-8")

    assert run.main() == 1

    output = capsys.readouterr().err
    assert output.count("\n") == 1
    assert "Traceback" not in output
