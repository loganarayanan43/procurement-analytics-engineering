#!/usr/bin/env python3
"""Create sanitized evidence only after a complete successful BigQuery dbt build.

This script records an existing dbt run; it does not execute SQL or manufacture
successful evidence. It requires the BigQuery adapter, all 12 project models,
and all 11 singular SQL tests to appear as passing nodes in run_results.json.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys

REQUIRED_MODELS = (
    "stg_contract_actions",
    "int_contract_actions",
    "fct_contract_actions",
    "dim_supplier",
    "dim_agency",
    "dim_date",
    "rpt_agency_summary",
    "rpt_daily_obligations",
    "rpt_industry_summary",
    "rpt_procurement_overview",
    "rpt_procurement_review_queue",
    "rpt_supplier_concentration",
)

REQUIRED_TESTS = (
    "assert_contract_row_count",
    "assert_contract_action_quality",
    "assert_fact_reconciliation",
    "assert_funding_agency_relationship",
    "assert_procurement_overview",
    "assert_daily_report_reconciliation",
    "assert_supplier_report_reconciliation",
    "assert_agency_industry_reconciliation",
    "assert_summary_grains",
    "assert_review_queue_logic",
    "assert_review_queue_thresholds",
)

PASS_STATUSES = {"success", "pass"}


def node_passed(results, name):
    """Match a dbt unique_id suffix, allowing dbt's generated test hash."""
    for item in results:
        unique_id = item.get("unique_id", "")
        node_name = unique_id.rsplit(".", 1)[-1]
        if node_name == name or node_name.startswith(name + "_"):
            return item.get("status") in PASS_STATUSES
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-results", default="target/run_results.json")
    parser.add_argument("--manifest", default="target/manifest.json")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    run_path = pathlib.Path(args.run_results)
    if not run_path.is_file():
        sys.exit(f"NOT VERIFIED: {run_path} missing. Execute dbt build against BigQuery first.")

    data = json.loads(run_path.read_text(encoding="utf-8"))
    metadata = data.get("metadata") or {}
    results = data.get("results") or []

    if not metadata.get("invocation_id"):
        sys.exit("NOT VERIFIED: dbt run-results metadata has no invocation ID.")

    adapter_type = metadata.get("adapter_type")
    manifest_path = pathlib.Path(args.manifest)
    if not adapter_type and manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        adapter_type = (manifest.get("metadata") or {}).get("adapter_type")
    if str(adapter_type or "").lower() != "bigquery":
        sys.exit(
            "NOT VERIFIED: run metadata does not identify the BigQuery adapter. "
            "Run dbt build with dbt-bigquery and retain target/manifest.json."
        )

    failing = [
        item for item in results
        if item.get("status") not in PASS_STATUSES
    ]
    if failing:
        sys.exit(
            f"NOT VERIFIED: {len(failing)} dbt result(s) are not passing. "
            "Resolve failures/warnings/skips before recording evidence."
        )

    missing_models = [name for name in REQUIRED_MODELS if not node_passed(results, name)]
    missing_tests = [name for name in REQUIRED_TESTS if not node_passed(results, name)]
    if missing_models or missing_tests:
        details = []
        if missing_models:
            details.append("models: " + ", ".join(missing_models))
        if missing_tests:
            details.append("tests: " + ", ".join(missing_tests))
        sys.exit("NOT VERIFIED: required successful dbt nodes missing — " + "; ".join(details))

    output = {
        "claim": "Complete project dbt build passed using the BigQuery adapter; this is not Power BI Desktop evidence.",
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "dbt_invocation_id": metadata["invocation_id"],
        "dbt_version": metadata.get("dbt_version"),
        "dbt_adapter": adapter_type,
        "dbt_project": metadata.get("project_name"),
        "dbt_generated_at": metadata.get("generated_at"),
        "result_count": len(results),
        "models": {name: "PASS" for name in REQUIRED_MODELS},
        "singular_tests": {name: "PASS" for name in REQUIRED_TESTS},
        "source_row_count": "500000 verified by assert_contract_row_count",
        "fact_reconciliation": "PASS by assert_fact_reconciliation",
        "total_execution_seconds": data.get("elapsed_time"),
        "powerbi_desktop_open_refresh": "NOT TESTED",
    }

    target = pathlib.Path(
        args.out or f"validation-evidence/bigquery-dbt-{metadata['invocation_id'][:12]}.json"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: sanitized evidence created at {target}. Review it before publishing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
