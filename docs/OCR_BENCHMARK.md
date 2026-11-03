# OCR benchmark (Tesseract, synthetic scans)

All numbers below were measured by `backend/scripts/benchmark_ocr.py` (3 repetitions per run, one fresh
process per config x fixture so RSS is not a running maximum). Nothing is estimated.

## Caveat: synthetic renders are an upper bound

Every fixture is a vector PDF rendered to a bitmap by PyMuPDF with a clean font (Arial Unicode), then
re-embedded as an image-only PDF. `scan_kk_degraded` adds only 3x3 blur, 1.5 deg skew, grey paper,
Gaussian noise (sigma 18) and JPEG q60. Real scans (stamps, handwriting, creases, bad toner, photos,
mixed fonts, tables) will be worse. Treat CER/WER here as a ceiling and a regression guard, not as
expected production accuracy. A labelled set of real (anonymised) scans is still required.

## Environment

| Item | Value |
|---|---|
| Hardware | Apple M2, 8 GB RAM, macOS 27.0.1 arm64 |
| Tesseract | 5.5.4 (Homebrew core only, leptonica 1.87.0, NEON) |
| Python / PyMuPDF / numpy | 3.12.16 / 2.1 / 2.5.4 |
| Languages | `kaz+rus+eng`, `--psm 3`, `OMP_THREAD_LIMIT=1`, render 300 dpi (200 dpi for degraded fixtures, as stored) |
| Output | TSV via `-c tessedit_create_tsv=1` (the `tsv` config name needs `<tessdata>/configs/`, absent in a bare traineddata dir) |

### Language data (in `var/tessdata*`, gitignored)

Official `tesseract-ocr/tessdata_best` (default, `var/tessdata/`) and `tessdata_fast` (`var/tessdata_fast/`),
branch `main` at the time of download (tessdata_best commit e12c65a9, tessdata_fast commit 87416418).
URL pattern: `https://github.com/tesseract-ocr/<repo>/raw/main/<lang>.traineddata`.

| File | best (bytes) | fast (bytes) |
|---|---|---|
| rus | 15,301,764 | 3,861,738 |
| kaz | 7,528,853 | 4,734,644 |
| eng | 15,400,601 | 4,113,088 |

SHA-256 (best): eng 8280aed0..., kaz 34cbd920..., rus b617eb68...; (fast): eng 7d4322bd..., kaz fcc01eed..., rus e16e5e03....
`tesseract --list-langs --tessdata-dir var/tessdata` lists `eng kaz rus`. Directory override: `QURYLYS_TESSDATA_DIR`
or the `tessdata_dir` argument of `TesseractCli`.

## Fixtures

`scan_ru`, `scan_kk`, `scan_mixed` (300 dpi), `scan_kk_degraded` (200 dpi, JPEG): committed in
`datasets/synthetic/` with sidecars (expected fields + `reference_text`). `kk_letters` and
`kk_letters_degraded` are benchmark-only pages (12 Kazakh sentences dense in specific letters) generated
by the benchmark script; they exist only to get a usable sample size for the letter-level metric.

## Default config (tessdata_best, deskew on, no explicit binarization)

CER/WER: Levenshtein on NFC text with whitespace collapsed, case-sensitive, vs `reference_text`.
Field accuracy: contract rules run on OCR text, exact match with golden `normalized_value` (7 fields).
Latency: median wall time of full `pipeline.run` for the 1-page file (render + preprocess + tesseract + rules).
Peak RSS: Python process / largest tesseract child process (`resource.getrusage`, MB). "Conf" is the mean
Tesseract word confidence, engine-native and UNCALIBRATED.

| Fixture | CER | WER | Field acc. | Latency/page (ms) | RSS py / tess (MB) | Conf |
|---|---|---|---|---|---|---|
| scan_ru | 0.50% | 1.22% | 6/7 (contract_number) | 1422 | 254 / 220 | 95.6 |
| scan_kk | 0.00% | 0.00% | 7/7 | 1145 | 252 / 218 | 95.5 |
| scan_mixed | 1.05% | 5.63% | 7/7 | 951 | 254 / 212 | 95.0 |
| scan_kk_degraded | 0.19% | 1.37% | 7/7 | 4128 | 316 / 193 | 94.8 |
| kk_letters | 0.00% | 0.00% | n/a | 1138 | 300 / 215 | 96.2 |
| kk_letters_degraded | 0.30% | 2.44% | n/a | 4368 | 363 / 182 | 95.5 |

The `scan_ru` miss is a real OCR error: `15/СМР-2025` read as `15/CMP-2025` (Cyrillic С М Р replaced by Latin
look-alikes, because `eng` competes in `kaz+rus+eng`). The same page read correctly in other runs/configs
(tessdata_fast gets scan_ru 7/7 but misses contract_number on scan_kk). A homoglyph normaliser for identifiers
belongs in the rules layer (not done here).
Estimated skew on the degraded fixtures: -1.5 deg (sign convention: content rotated by +1.5 deg), recovered
exactly by `estimate_skew`; below 0.3 deg deskew is skipped.

## Kazakh-specific letters (recognition rate)

Per-letter recall from the Levenshtein alignment (reference occurrence aligned to the identical character,
case-insensitive), aggregated over all six fixtures of each config. n is small for rare letters.

| Letter | ә | ғ | қ | ң | ө | ұ | ү | һ | і | All |
|---|---|---|---|---|---|---|---|---|---|---|
| best (default) | 22/23 | 27/27 | 75/75 | 27/27 | 7/8 | 53/53 | 14/14 | 2/2 | 115/117 | 342/346 = 98.8% |
| best + binarize | 22/23 | 27/27 | 75/75 | 27/27 | 8/8 | 53/53 | 14/14 | 2/2 | 115/117 | 343/346 = 99.1% |
| best, no deskew | 20/23 | 26/27 | 70/75 | 25/27 | 7/8 | 53/53 | 14/14 | 1/2 | 110/117 | 325/346 = 93.9% |
| fast | 22/23 | 27/27 | 71/75 | 27/27 | 7/8 | 49/53 | 14/14 | 2/2 | 115/117 | 334/346 = 96.5% |

The misses were not broken down further (error confusions were not inspected).

## Config comparison

| Config | scan_kk_degraded CER | kk_letters_degraded CER | scan_ru CER | Field acc. (4 scans, 28 fields) | Latency clean / degraded (ms) |
|---|---|---|---|---|---|
| best + deskew (default) | 0.19% | 0.30% | 0.50% | 27/28 | ~1000-1400 / ~4100-4400 |
| best + deskew + binarize | 0.00% | 0.15% | 0.50% | 27/28 | ~1000-1700 / ~3100-4200 |
| best, no deskew | 0.38% | 15.87% | 0.50% | 27/28 | ~1100-2700 / ~5000-8900 |
| fast + deskew | 0.57% | 0.30% | 0.00% | 25/28 | ~1800-2000 / ~7600-8800 |

Findings: deskew matters (15.9% -> 0.3% CER on the degraded Kazakh-letter page, and it also cuts time because
tesseract struggles on skewed lines). Explicit Otsu binarization was neutral to slightly better on noisy pages
here but is OFF by default (n=2 degraded pages, not enough evidence; one extra pass costs ~100 ms).
`tessdata_fast` was not faster on this machine in the benchmark (the sequential runs overlapped with other
machine load, so treat latency differences between configs as indicative only) and was less accurate.

## Not measured / pending

* PaddleOCR (and any VLM-based OCR) comparison: pending owner approval, heavy dependency (`CLAUDE.md`: no heavy
  deps without asking). Not installed, no numbers claimed.
* Real scans, handwriting, stamps, tables, multi-page documents, rotated scans (page /Rotate is handled; scans
  that are physically rotated 90/180 deg inside the image are not auto-rotated).
* Confidence calibration (Tesseract confidences are not probabilities).
* Latencies were taken while other tests/agents used the machine; rerun `uv run python scripts/benchmark_ocr.py`
  on an idle machine for publishable timings.
