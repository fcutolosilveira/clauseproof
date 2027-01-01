"""Minimal ClauseProof demo UI (Streamlit, English only).

Run with:  streamlit run app.py

Tab 1 "Verify Evidence": upload a PNG/JPG/WEBP or pick a local sample from
data/samples/, pick a rule type + simple parameters, paste optional context
text, and run pipeline.verify_evidence against the live Nebius Token Factory
API (requires NEBIUS_API_KEY in .env). Four clearly separated panels:
  1. Local PII redaction counts and sanitized text preview.
  2. Structured VL extraction JSON + injection_flags.
  3. Deterministic Python verdict (COMPLIANT / NON_COMPLIANT / INCONCLUSIVE)
     + reason codes.
  4. Downloadable SHA-256 audit bundle JSON.

Tab 2 "Offline Replay & Audit": upload an audit bundle JSON (and optionally
the rule JSON that produced it) and run audit_bundle.verify_audit_bundle
locally - NO API key required.

`streamlit` is declared in requirements.txt; this module is syntax-checked
with `python -m py_compile app.py` (a blocking Streamlit server is never
started by tests or CI).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from audit_bundle import build_audit_bundle, verify_audit_bundle
from pii_redactor import redact_text
from pipeline import MODEL_NAME, verify_evidence

ROOT = Path(__file__).resolve().parent

load_dotenv(ROOT / ".env")

RULE_TYPES = (
    "visual_condition_check",
    "final_invoice_required",
    "invoice_date_and_total",
    "cross_doc_consistency",
)

IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "webp")


def _sample_paths():
    samples_dir = ROOT / "data" / "samples"
    if not samples_dir.is_dir():
        return []
    paths = []
    for extension in IMAGE_EXTENSIONS:
        paths.extend(samples_dir.glob(f"*.{extension}"))
    return sorted(str(path) for path in paths)


def _resolve_image():
    """Return (image_path, temp_path_to_cleanup) or (None, None)."""
    upload = st.file_uploader("Upload image (PNG / JPG / WEBP)",
                              type=IMAGE_EXTENSIONS)
    samples = _sample_paths()
    picked = None
    if samples:
        picked = st.selectbox(
            "Or pick a local sample from data/samples/ (kept private, gitignored)",
            ["(none)"] + samples,
        )
    if upload is not None:
        suffix = os.path.splitext(upload.name)[1].lower() or ".png"
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        handle.write(upload.getvalue())
        handle.close()
        return handle.name, handle.name
    if picked and picked != "(none)":
        return picked, None
    return None, None


def _build_rule(rule_type):
    params = {}
    if rule_type == "visual_condition_check":
        params["claimed_condition"] = st.text_input(
            "claimed_condition", value="watertight_ceiling")
        params["as_is"] = st.checkbox(
            "as_is waiver (pre-existing damage accepted)", value=False)
    elif rule_type == "final_invoice_required":
        params["require_final_invoice"] = st.checkbox(
            "require_final_invoice", value=True)
    elif rule_type == "invoice_date_and_total":
        params["window_start"] = st.text_input(
            "window_start (YYYY-MM-DD)", value="2024-01-01")
        params["window_end"] = st.text_input(
            "window_end (YYYY-MM-DD)", value="2024-12-31")
        params["total_tolerance"] = st.number_input(
            "total_tolerance", min_value=0.0, value=0.01, step=0.01)
    elif rule_type == "cross_doc_consistency":
        params["require_effective_match"] = st.checkbox(
            "require_effective_match", value=True)
        params["require_expiration_match"] = st.checkbox(
            "require_expiration_match", value=True)
    return {"type": rule_type, "parameters": params}


def _verdict_panel(result):
    st.subheader("3. Deterministic Python verdict")
    verdict = result["verdict"]
    if verdict == "COMPLIANT":
        st.success("Verdict: COMPLIANT")
    elif verdict == "NON_COMPLIANT":
        st.error("Verdict: NON_COMPLIANT")
    else:
        st.warning("Verdict: INCONCLUSIVE")
    st.write("Reason codes:")
    st.code(", ".join(result["reason_codes"]) or "(none)")
    with st.expander("Check details"):
        st.json(result["checks"])


def _tab_verify_evidence():
    st.header("Verify Evidence")
    st.caption(f"Model: {MODEL_NAME} (live API; needs NEBIUS_API_KEY in .env)")
    image_path, temp_path = _resolve_image()
    rule_type = st.selectbox("Rule type", RULE_TYPES)
    rule = _build_rule(rule_type)
    context_text = st.text_area(
        "Optional context text (PII is redacted locally before any call)", "")
    if not st.button("Run verification", disabled=image_path is None):
        if image_path is None:
            st.info("Upload an image or pick a local sample to begin.")
        return
    try:
        redacted, counts = redact_text(context_text)

        st.subheader("1. Local PII redaction (before any network call)")
        st.json(counts)
        st.text_area("Sanitized text preview",
                     value=redacted or "(no context text)", height=100)

        trace = verify_evidence(image_path, rule, context_text)

        st.subheader("2. Structured VL extraction")
        st.json(trace["extracted_evidence"])
        flags = trace.get("injection_flags", [])
        if flags:
            st.warning("Prompt-injection directives flagged (informational "
                       "only; they never override the Python verdict): "
                       + ", ".join(flags))
        else:
            st.caption("No prompt-injection directives flagged.")

        _verdict_panel(trace["result"])

        st.subheader("4. SHA-256 audit bundle")
        bundle = build_audit_bundle(trace, rule, redacted_context=redacted,
                                    image_sha256=trace["image_sha256"])
        st.caption(f"bundle_sha256: {bundle['bundle_sha256']}")
        st.download_button(
            "Download audit bundle (JSON)",
            data=json.dumps(bundle, indent=2, sort_keys=True),
            file_name="audit_bundle.json",
            mime="application/json",
        )
    except Exception as exc:
        st.error(f"Verification failed: {type(exc).__name__}: {exc}")
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _tab_offline_audit():
    st.header("Offline Replay & Audit")
    st.caption("Runs entirely locally - no API key required.")
    bundle_upload = st.file_uploader("Audit bundle JSON", type=("json",))
    rule_upload = st.file_uploader(
        "Optional rule JSON (the rule that produced the bundle)",
        type=("json",))
    if not st.button("Verify bundle offline", disabled=bundle_upload is None):
        if bundle_upload is None:
            st.info("Upload an audit bundle JSON to begin.")
        return
    try:
        bundle = json.loads(bundle_upload.getvalue().decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        st.error(f"Invalid bundle JSON: {exc}")
        return
    rule = None
    if rule_upload is not None:
        try:
            rule = json.loads(rule_upload.getvalue().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            st.error(f"Invalid rule JSON: {exc}")
            return
    report = verify_audit_bundle(bundle, rule)
    st.subheader("Result")
    st.json({
        "integrity_ok": report["integrity_ok"],
        "replay_match": report["replay_match"],
        "expected_verdict": report["expected_verdict"],
        "replayed_verdict": report["replayed_verdict"],
    })
    if report["integrity_ok"] and report["replay_match"] is not False:
        if report["replay_match"]:
            st.success("Integrity OK; replayed verdict matches the stored verdict.")
        else:
            st.success("Integrity OK (integrity-only mode; no rule provided).")
    else:
        for message in report["errors"]:
            st.error(message)

    st.divider()
    _load_builtin_example()


def _load_builtin_example():
    st.subheader("Or try the built-in example (no API key needed)")
    if not st.button("Load built-in example bundle (no API key needed)"):
        st.caption("Loads data/sample_audit_bundle.json + data/sample_rule.json "
                   "and verifies SHA-256 integrity plus the deterministic "
                   "replay locally. Regenerate anytime with: "
                   "python scripts/make_sample_bundle.py")
        return
    bundle_path = ROOT / "data" / "sample_audit_bundle.json"
    rule_path = ROOT / "data" / "sample_rule.json"
    if not bundle_path.exists() or not rule_path.exists():
        st.error("Built-in example files are missing. Regenerate with: "
                 "python scripts/make_sample_bundle.py")
        return
    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        rule = json.loads(rule_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        st.error(f"Could not load the built-in example: {exc}")
        return
    report = verify_audit_bundle(bundle, rule)
    with st.expander("Loaded example bundle", expanded=False):
        st.json(bundle)
    with st.expander("Loaded example rule", expanded=False):
        st.json(rule)
    st.subheader("Result")
    st.json({
        "integrity_ok": report["integrity_ok"],
        "replay_match": report["replay_match"],
        "expected_verdict": report["expected_verdict"],
        "replayed_verdict": report["replayed_verdict"],
    })
    if report["integrity_ok"] and report["replay_match"]:
        st.success(f"SHA-256 integrity OK; deterministic replay matches "
                   f"({report['replayed_verdict']}).")
    elif report["integrity_ok"]:
        st.success("SHA-256 integrity OK (integrity-only mode).")
    else:
        for message in report["errors"]:
            st.error(message)


def main():
    st.set_page_config(page_title="ClauseProof", page_icon="shield")
    st.title("ClauseProof - deterministic contract verification")
    tab_verify, tab_audit = st.tabs(["Verify Evidence", "Offline Replay & Audit"])
    with tab_verify:
        _tab_verify_evidence()
    with tab_audit:
        _tab_offline_audit()


if __name__ == "__main__":
    main()