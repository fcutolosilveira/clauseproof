"""Live evaluation runner for ClauseProof.

Downloads the three VERIFIED sample images referenced by
data/dataset_manifest.json (inv_02, dmg_01, dmg_02) via the Wikimedia Commons
API (action=query&prop=imageinfo&iiprop=url with a descriptive User-Agent),
stores them under data/samples/ (gitignored; reused when already present;
long side capped to ~1280px ONLY when Pillow is available, otherwise the
original bytes are saved as-is), then runs the end-to-end pipeline
(pipeline.verify_evidence against the real Nebius Token Factory API) over
four evaluations:

    inv_02            final_invoice_required  require_final_invoice=True  -> NON_COMPLIANT
    dmg_01            visual_condition_check  watertight_ceiling as_is=False -> NON_COMPLIANT
    dmg_02            visual_condition_check  intact_roof as_is=False     -> NON_COMPLIANT
    dmg_01 [control]  visual_condition_check  watertight_ceiling as_is=True -> COMPLIANT
                                                 (+ AS_IS_WAIVER_APPLIED)

This is a report tool, not a test gate: it always exits 0 after printing a
crisp per-run summary (expected vs actual, PASS/FAIL, reason_codes, latency,
usage, parse_error, compact extracted_evidence). Configuration errors (e.g. a
missing NEBIUS_API_KEY) still raise, mirroring smoke_test.py. Every printed
line is scrubbed so the API key value and any sk-... token can never appear.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

load_dotenv(os.path.join(ROOT, ".env"))
_API_KEY = os.environ.get("NEBIUS_API_KEY", "")

import pipeline  # noqa: E402  (imported after load_dotenv so the key is available)

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "ClauseProofEval/0.1 (hackathon evaluation)"
SAMPLES_DIR = os.path.join(ROOT, "data", "samples")
MAX_SIDE_PX = 1280

try:
    from PIL import Image  # type: ignore
    _HAVE_PILLOW = True
except ImportError:
    _HAVE_PILLOW = False


def _scrub(text: str) -> str:
    if _API_KEY:
        text = text.replace(_API_KEY, "[API_KEY_REDACTED]")
    return re.sub(r"sk-[A-Za-z0-9_-]{8,}", "sk-[REDACTED]", text)


def _emit(text: str) -> None:
    print(_scrub(text))


def _load_manifest_cases(case_ids):
    with open(os.path.join(ROOT, "data", "dataset_manifest.json"), encoding="utf-8") as handle:
        manifest = json.load(handle)
    by_id = {case["id"]: case for case in manifest["cases"]}
    missing = [cid for cid in case_ids if cid not in by_id]
    if missing:
        raise KeyError(f"manifest is missing case(s): {missing}")
    return by_id


def _commons_titles(cases_by_id, case_ids):
    titles = {}
    for case_id in case_ids:
        source_url = cases_by_id[case_id]["source_url"]
        if "commons.wikimedia.org/wiki/" not in source_url:
            raise ValueError(f"case {case_id} is not a Commons source: {source_url}")
        titles[case_id] = source_url.split("/wiki/", 1)[1]
    return titles


def _query_direct_urls(titles):
    """titles: {case_id: 'File:X.jpg'} -> {case_id: direct upload URL}."""
    normalized = {title.replace("_", " ").strip(): case_id
                  for case_id, title in titles.items()}
    query = urllib.parse.urlencode({
        "action": "query",
        "prop": "imageinfo",
        "iiprop": "url",
        "format": "json",
        "titles": "|".join(titles.values()),
    })
    request = urllib.request.Request(f"{COMMONS_API}?{query}",
                                     headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    url_by_case = {}
    for page in payload["query"]["pages"].values():
        if "missing" in page:
            continue
        case_id = normalized.get(page["title"].replace("_", " ").strip())
        info = page.get("imageinfo") or []
        if case_id and info:
            url_by_case[case_id] = info[0]["url"]
    return url_by_case


def _download_sample(case_id, url, target_path, attempts=4):
    if os.path.exists(target_path):
        return f"reused existing {os.path.basename(target_path)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            return _save_image(target_path, data, len(data))
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < attempts:
                wait = 2 ** attempt
                _emit(f"  -> transient HTTP {exc.code} for {case_id}; "
                      f"retrying in {wait}s (attempt {attempt}/{attempts})")
                time.sleep(wait)
            else:
                raise
    raise last_error


def _save_image(target_path, data, downloaded_bytes):
    if _HAVE_PILLOW:
        try:
            image = Image.open(io.BytesIO(data))
            width, height = image.size
            longest = max(width, height)
            if longest > MAX_SIDE_PX:
                scale = MAX_SIDE_PX / longest
                resized = (round(width * scale), round(height * scale))
                resample = getattr(Image, "LANCZOS", None)
                if resample is None:
                    resample = Image.Resampling.LANCZOS
                image = image.convert("RGB").resize(resized, resample)
                image.save(target_path, "JPEG", quality=85)
                return (f"downloaded {downloaded_bytes} bytes; resized JPEG "
                        f"{width}x{height} -> {resized[0]}x{resized[1]}")
        except Exception:
            pass
    with open(target_path, "wb") as handle:
        handle.write(data)
    return f"downloaded {downloaded_bytes} bytes; saved as-is (Pillow cap not applied)"


CONTEXT_TEXTS = {
    "inv_02": ("The contract requires a final tax invoice with tax fields for each "
               "payment request; pro-forma documents are not accepted."),
    "dmg_01": ("Lease covenant: the leased premises must remain watertight and the "
               "landlord must repair any active ceiling leaks."),
    "dmg_02": ("Construction contract: the contractor claims the roof was completed "
               "before the force majeure event."),
}

RUNS = [
    {
        "case_id": "inv_02", "label": "final-invoice-required",
        "expected_verdict": "NON_COMPLIANT", "expected_reason": "PROFORMA_INVOICE_NOT_FINAL",
        "rule": {"type": "final_invoice_required",
                 "parameters": {"require_final_invoice": True}},
    },
    {
        "case_id": "dmg_01", "label": "watertight-ceiling",
        "expected_verdict": "NON_COMPLIANT", "expected_reason": "CONDITION_DAMAGED",
        "rule": {"type": "visual_condition_check",
                 "parameters": {"claimed_condition": "watertight_ceiling", "as_is": False}},
    },
    {
        "case_id": "dmg_02", "label": "intact-roof",
        "expected_verdict": "NON_COMPLIANT", "expected_reason": "CONDITION_DAMAGED",
        "rule": {"type": "visual_condition_check",
                 "parameters": {"claimed_condition": "intact_roof", "as_is": False}},
    },
    {
        "case_id": "dmg_01", "label": "CONTROL-as-is-waiver",
        "expected_verdict": "COMPLIANT", "expected_reason": "AS_IS_WAIVER_APPLIED",
        "rule": {"type": "visual_condition_check",
                 "parameters": {"claimed_condition": "watertight_ceiling", "as_is": True}},
    },
]


def _compact_evidence(evidence):
    text = json.dumps(evidence, sort_keys=True, ensure_ascii=True, default=str)
    return text if len(text) <= 240 else text[:237] + "..."


def _run_one(index, run, samples):
    case_id = run["case_id"]
    rule = run["rule"]
    _emit(f"--- RUN {index}/{len(RUNS)}: {case_id} [{run['label']}] "
          f"rule={rule['type']} ---")
    _emit(f"expected: {run['expected_verdict']} ({run['expected_reason']})")
    try:
        trace = pipeline.verify_evidence(samples[case_id], rule,
                                         CONTEXT_TEXTS[case_id])
    except Exception as exc:
        _emit(f"actual:   ERROR - {type(exc).__name__}: {exc}")
        return False
    result = trace["result"]
    verdict_ok = result["verdict"] == run["expected_verdict"]
    reason_ok = run["expected_reason"] in result["reason_codes"]
    _emit(f"actual:   {result['verdict']} "
          f"(verdict {'PASS' if verdict_ok else 'FAIL'}, "
          f"reason {'PASS' if reason_ok else 'FAIL'})")
    _emit(f"reason_codes: {result['reason_codes']}")
    _emit(f"latency_s: {trace['latency_s']:.2f} | usage: {trace['usage']} | "
          f"parse_error: {trace['parse_error']}")
    _emit(f"extracted_evidence: {_compact_evidence(trace['extracted_evidence'])}")
    _emit(f"redaction_counts: {trace['redaction_counts']}")
    return verdict_ok and reason_ok


def main():
    case_ids = sorted({run["case_id"] for run in RUNS})
    cases = _load_manifest_cases(case_ids)
    unverified = [cid for cid in case_ids
                  if cases[cid].get("license_status") != "VERIFIED"]
    if unverified:
        raise ValueError(f"case(s) not VERIFIED in manifest: {unverified}")

    _emit(f"Pillow available: {_HAVE_PILLOW} "
          f"(JPEG long side capped to {MAX_SIDE_PX}px only when available)")
    os.makedirs(SAMPLES_DIR, exist_ok=True)
    titles = _commons_titles(cases, case_ids)
    _emit(f"Querying {COMMONS_API} for: {sorted(titles.values())}")
    urls = _query_direct_urls(titles)
    samples = {}
    for case_id in case_ids:
        if case_id not in urls:
            raise RuntimeError(f"no direct URL resolved for case: {case_id}")
        target = os.path.join(SAMPLES_DIR, f"{case_id}.jpg")
        _emit(f"sample {case_id}: {urls[case_id]}")
        _emit(f"  -> {_download_sample(case_id, urls[case_id], target)}")
        samples[case_id] = target
        time.sleep(1.0)

    outcomes = []
    for index, run in enumerate(RUNS, start=1):
        outcomes.append((run, _run_one(index, run, samples)))

    _emit("=" * 70)
    for run, passed in outcomes:
        _emit(f"  {run['case_id']} [{run['label']}]: {'PASS' if passed else 'FAIL'}")
    met = sum(1 for _, passed in outcomes if passed)
    _emit(f"TALLY: {met}/{len(outcomes)} expectations met")
    _emit("Done (report tool; always exits 0).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())