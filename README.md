# PL Job Search

[![CI](https://github.com/nudam00/pl-job-search/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nudam00/pl-job-search/actions/workflows/ci.yml)

Collect job offers from listing pages and score them against a PDF CV.
Assessment uses OpenAI Decisions, with a Responses fallback when a Decisions rate limit cannot be retried during the run.

## Table of contents

- [Sample output](#sample-output)
- [Responsible collection](#responsible-collection)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Privacy and cost](#privacy-and-cost)
- [Architecture](#architecture)
- [Maintenance](#maintenance)
- [Contributing](#contributing)

## Sample output

The shortlist in `data/shortlist.csv` looks like this. The data below is made up, and the real file has all columns of
[`SHORTLIST_COLUMNS`](src/pl_job_search/infra/storage/csv_store.py): the ones shown, `url`, `date_posted` and `assessed_at`.

| title | company | location | score | confidence |
|---|---|---|---|---|
| [Python Developer](https://example.com/jobs/101) | Example Labs | Remote | 3.6 | 0.91 |
| [Data Engineer](https://example.com/jobs/102) | Sample Systems | Warszawa | 2.8 | 0.84 |
| [Backend Engineer](https://example.com/jobs/103) | Demo Software | Kraków | 2.1 | 0.72 |

## Responsible collection

Before collecting from any site, check its current terms and applicable rules, and obtain permission where required.
This project does not grant access or collection rights. You can also assess offer data obtained without using the collector.

## Requirements

- Python 3.11 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/).
- An OpenAI API key for assessment. Collection does not require one.

## Quick start

From the repository root, install dependencies:

```bash
uv sync --frozen
```

Copy [the example listings file](examples/listings.csv) to `data/listings.csv`, replace its URL with permitted listing URLs, then collect:

```bash
mkdir -p data
cp examples/listings.csv data/listings.csv
uv run pl-job-search collect data/listings.csv data/offers.jsonl
```

The collector supports Just Join IT (`https://justjoin.it/job-offers/...`), No Fluff Jobs (`https://nofluffjobs.com/pl/...`), and The Protocol (`https://theprotocol.it/filtry/...` or `https://theprotocol.it/praca`) listing URLs.
Offers are appended to `data/offers.jsonl` as they are collected. Later runs preserve saved offers and fetch details only for new URLs, so interrupted runs can resume.

The Protocol requires installed Google Chrome.
Chrome opens when the first The Protocol listing is collected. If a challenge appears, complete it manually and press Enter in the terminal when prompted.
Collection reads all listing pages before fetching details. The temporary browser session closes when the run ends.

Copy [the example exclusions file](examples/exclusions.json) and edit its lists of title keywords, company keywords, and offer URLs:

```bash
cp -n examples/exclusions.json data/exclusions.json
```

Put a text-based PDF CV at `data/cv.pdf`, set `OPENAI_API_KEY` in your environment, and assess the snapshot:

```bash
uv run pl-job-search assess data/offers.jsonl data/cv.pdf data/assessments.jsonl data/shortlist.csv --threshold 2.0 --exclusions data/exclusions.json --max-required-years 5
```

If you have [`just`](https://github.com/casey/just), you can use the shorter commands:

```bash
just install-dev
just collect
just assess data/offers.jsonl
```

Scores range from 0 to 4; the default shortlist threshold is 2.0.
With `--max-required-years 5`, requirements up to and including `5+ years` remain eligible.
A clear requirement of 6 or more years scores No fit; higher years listed only as preferred remain eligible.
Change the number to suit your experience.
The exclusions file keeps matching titles, companies, and URLs out of scoring and the shortlist, including saved assessments. Its three lists may be empty. Files in `data/` are ignored by Git.
If the PDF contains no selectable text, run OCR on it first. Assessment sends the extracted CV text and offer details to OpenAI and can incur API charges.

If you already have offer data, skip collection and pass your own JSONL file as the first argument to the assessment command.
Each line must contain the fields shown below; replace the example values with your own:

```json
{
  "url": "https://example.com/jobs/123",
  "title": "Software Engineer",
  "company": "Example",
  "location": "Remote",
  "date_posted": null,
  "valid_through": null,
  "employment_type": null,
  "description": "Build software.",
  "salary": null,
  "source_url": "https://example.com/jobs"
}
```

Successful scores, including scores below the threshold, are saved in `data/assessments.jsonl`.
Replacing the CV does not rescore saved offers or remove their scores from the shortlist. New offers use the current CV, and each assessment keeps the hash of the CV used to score it.
Changing the scoring rubric or `--max-required-years` still reassesses offers in the supplied snapshot.
`data/shortlist.csv` is rebuilt from assessment history with one row per offer URL, so manually removed rows can reappear.

## Privacy and cost

Files in `data/` and `.env` are ignored by Git; do not add private data to commits manually.
The CLI reads `OPENAI_API_KEY` from the environment. Direct `uv` commands need it set in the shell; `just` also loads it from `.env` if present.
A `cv.profile.json` file beside the PDF, left by an earlier version, is no longer used and can be deleted.
Responses requests are sent with `store: false`. For Decisions requests this project sets no storage option, so the retention rules of the OpenAI account apply.

## Architecture

```mermaid
flowchart LR
  cli --> commands["collect and assess commands"] --> application --> domain
  commands --> infra
  infra --> application & domain
```

- Ports are defined in `application`, so that a job site or a scorer can be replaced without changing the workflows.
- Each assessment is saved right after its score, so that after an interrupted run the saved offers are not paid for again.

## Maintenance

The author works on this project mainly while looking for a job. Job sites change without notice, so a source can stop working,
and answers to issues can take long.

## Contributing

See the [contributing guide](CONTRIBUTING.md) for development, the [glossary](GLOSSARY.md) for project terms
and the [security policy](SECURITY.md) to report a vulnerability.

Licensed under the [MIT License](LICENSE).
