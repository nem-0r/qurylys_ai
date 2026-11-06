# Reproducible synthetic demo

From `backend/`, against the already configured local stack:

```sh
uv run python scripts/demo.py
```

To include the separate offline research pilot in the same command:

```sh
uv run python scripts/demo.py --research
```

The default API origin is `http://127.0.0.1:8001`. The alternative
`--api-url http://127.0.0.1:3100` uses the existing Next.js BFF. Only HTTP loopback
origins on ports 8001 and 3100 are accepted. Bearer credentials come from the usual
`QURYLYS_API_TOKEN` settings/environment; never put credentials in the URL. Proxy
environment variables are ignored and HTTP redirects are refused.

## Preconditions and scope

Use the stack described in `DEV_SETUP.md`: migrated Postgres, API and working document
queue/worker; use an existing production frontend for the optional BFF origin. This command
starts or stops no services, applies no migrations and installs or downloads no models.
The normal upload pipeline can enqueue background indexing: configure the existing worker
with its already cached embedding model and offline Hugging Face/Transformers settings
before the demo if external model downloads must be impossible. A missing prerequisite
fails the demo; it is never reported as a pass.

Each invocation creates a new `SYNTHETIC-DEMO-<timestamp>-<random>` project and an exclusively
created artifact directory under `var/synthetic_demo/`. Inputs are fixed committed fixtures:
`datasets/synthetic/contract_ru_boq.pdf` and `boq_ru_grid.pdf`. No arbitrary input-document path
is accepted. There are no chat or LLM extraction requests, hosted calls or real/private inputs.
The script never deletes projects, reviews, runs or history. Repeating the command creates a
separate namespace rather than replacing an earlier result.

The default product scenario verifies:

1. Both uploads complete through real processing jobs; contract values match the committed
   synthetic expected values and are extracted by rules.
2. The amount has a valid located PDF bounding box; the four BoQ item quantities, prices
   and totals match their fixture.
3. Initial contract/BoQ totals are consistent under the dated VAT comparison.
4. An approval is appended. A deliberate synthetic amount correction introduces a mismatch,
   creates an automatic validation run and changes the field status to warning.
5. A second correction restores the fixture amount and status to OK. All three review
   decisions and all validation runs remain in history.

This is a synthetic application smoke, not proof that every product requirement, document
layout, jurisdictional interpretation or model-quality target has been met. Per-document
processing is bounded to 120 seconds by default (`--timeout 1..600`).

## Optional research scenario

`--research` additionally uses the same configured loopback database as the API and checks
that it contains the freshly created demo project. It copies only the committed
`backend/tests/fixtures/research/synthetic_pilot_v1` fixture into the new artifact directory,
renames its dataset/glossary, imports it through the research service and creates a fresh
**draft** mock configuration. Nothing is frozen and no final run is created.

The pilot makes 90 offline mock calls: five synthetic samples, six conditions, three
repetitions. The existing empty mock emits `{}` or `{"lines": []}`; predictions never copy gold
labels. Scoring and persisted analysis/export use the normal services. Correct-unit count
must remain zero, model spend must remain zero, and outputs must retain **PILOT — not
confirmatory** labels. The fixture's generated labels are software-test data, not independent
human annotations or evidence of real model accuracy.

The 100 bootstrap resamples are a bounded smoke-test setting. Dataset/config/run UUIDs,
ordering seeds and timestamps differ across new invocations; reproducibility here means
repeating the documented procedure and checks, not identical IDs or bytes across namespaces.

## Outputs and failures

On success, stdout and `result.json` contain the created IDs, actual checks and artifact paths.
`research-export/` contains the normal persisted CSV tables and JSON manifest when requested.
The `SYNTHETIC_DEMO.json` marker labels every invocation as synthetic.

A nonzero exit and `failure.json` indicate an incomplete demo. A partially created synthetic
project/run can remain under its namespace. Inspect it normally; do not rerun processing or
rewrite immutable records to manufacture a passing result. Credentials, response bodies and
raw service exception messages are not printed in failure output.
