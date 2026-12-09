#!/usr/bin/env python3
"""Compare FPGA benchmark results for a model and GPT-4o."""

import argparse
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path


EVALUATION = Path(__file__).resolve().parents[1]
DEFAULT_GEMMA = (
    EVALUATION
    / "exp_gemma4:12b_constrained_20261209_131042.json"
)
DEFAULT_GPT4O = EVALUATION / "../../StudyData/experiments-gpt-4o.json"
DEFAULT_OUTPUT = (
    Path(__file__).resolve().parent
    / "Results"
    / f"{DEFAULT_GEMMA.stem}.md"
)
FAILURE_CHECKS = (
    ("Generation", "Gen"),
    ("Functional Verification", "FV"),
    ("Simulation", "Sim"),
    ("Synthesis", "Syn"),
    ("Implementation", "Imp"),
)
RESOURCE_METRICS = (
    ("LUTs", "LUTs", "", 0),
    ("Data Path Delay [ns]", "Longest delay", " ns", 2),
    ("Total Power [W]", "Total power", " W", 2),
)


def load_results(path, ids=None):
    try:
        with path.open(encoding="utf-8") as result_file:
            records = json.load(result_file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read {path}: {error}") from error

    if not isinstance(records, list):
        raise ValueError(f"{path} must contain a JSON array of result records")

    grouped = defaultdict(list)
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"{path}: record {index} is not a JSON object")
        try:
            record_id = int(record["ID"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path}: record {index} has no valid ID") from error
        if ids is None or record_id in ids:
            grouped[record_id].append(record)
    return grouped


def extract_model_name(path):
    match = re.fullmatch(
        r"exp_(.+)_constrained_\d{8}_\d{6}\.json",
        path.name,
    )
    if not match:
        raise ValueError(
            f"Expected a result filename like "
            f"'exp_MODELNAME_constrained_YYYYMMDD_HHMMSS.json': {path.name}"
        )
    return match.group(1)


def finite_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def mean_metric(records, field, fallback_field=None, duration_field=None):
    values = []
    for record in records:
        value = finite_number(record.get(field))
        if value is None and duration_field:
            token_count = (
                finite_number(record.get(fallback_field))
                if fallback_field
                else None
            )
            duration = finite_number(record.get(duration_field))
            if token_count is not None and duration is not None and duration > 0:
                value = token_count / duration
        elif value is None and fallback_field:
            value = finite_number(record.get(fallback_field))
        if value is not None:
            values.append(value)
    return statistics.mean(values) if values else None


def mean_token_rate(
    records, rate_field, count_field, fallback_count_field, duration_field,
    fallback_duration_field,
):
    values = []
    for record in records:
        value = finite_number(record.get(rate_field))
        if value is None:
            token_count = finite_number(record.get(count_field))
            if token_count is None:
                token_count = finite_number(record.get(fallback_count_field))
            duration = finite_number(record.get(duration_field))
            if duration is None:
                duration = finite_number(record.get(fallback_duration_field))
            if token_count is not None and duration is not None and duration > 0:
                value = token_count / duration
        if value is not None:
            values.append(value)
    return statistics.mean(values) if values else None


def fmt(value, digits=2):
    return "n/a" if value is None else f"{value:.{digits}f}"


def resource_metrics(records):
    return {
        label: mean_metric(records, field)
        for field, label, _, _ in RESOURCE_METRICS
    }


def fmt_resource(value, digits):
    if value is None:
        return "n/a"
    if digits == 0 or value.is_integer():
        return f"{value:.0f}"
    return f"{value:.{digits}f}"


def format_resource_metric(label, value, unit, digits, highlight):
    text = f"{label}: {fmt_resource(value, digits)}"
    if value is not None:
        text += unit
    if value is not None and highlight:
        return f"**{text}**"
    return text


def status_summary(records):
    if len(records) <= 1:
        reason = failure_reason(records[0]) if records else None
        if reason is None:
            return "**PASS**<br>"
        if reason == "Sim":
            return "ERROR: Sim<br>"
        return f"FAIL: {reason}<br>"

    counts = defaultdict(int)
    for record in records:
        counts[failure_reason(record) or "PASS"] += 1

    summary = []
    if counts["PASS"]:
        summary.append(f"PASS: {counts['PASS']}")
    summary.extend(
        f"FAIL ({reason}): {counts[reason]}"
        for _, reason in FAILURE_CHECKS
        if counts[reason]
    )
    return ", ".join(summary) + "<br>"


def failure_reason(record):
    for field, reason in FAILURE_CHECKS:
        if record.get(field) not in (None, "PASS"):
            return reason
    return None


def all_passed(records):
    return bool(records) and all(failure_reason(record) is None for record in records)


def model_summary(records, other_records):
    if not records:
        return "no results"
    reasoning_count = mean_metric(records, "reasoning_token_count_estimate")
    reasoning_rate = mean_metric(records, "reasoning_tokens_per_second_estimate")
    generation_count = mean_metric(
        records, "response_token_count_estimate", fallback_field="token_count"
    )
    generation_rate = mean_token_rate(
        records,
        "response_tokens_per_second_estimate",
        "response_token_count_estimate",
        "token_count",
        "response_generation_time [s]",
        "llm_time [s]",
    )
    own_metrics = resource_metrics(records)
    other_metrics = resource_metrics(other_records)
    own_passes = all_passed(records)
    other_passes = all_passed(other_records)
    one_model_passes = bool(other_records) and own_passes != other_passes
    resource_summary = " - ".join(
        format_resource_metric(
            label,
            own_metrics[label],
            unit,
            digits,
            own_passes
            if one_model_passes
            else (
                own_metrics[label] is not None
                and other_metrics[label] is not None
                and own_metrics[label] <= other_metrics[label]
            ),
        )
        for _, label, unit, digits in RESOURCE_METRICS
    )
    return (
        f"{status_summary(records)}"
        f"*Res: {fmt(reasoning_count, 0)} ({fmt(reasoning_rate)} tok/s); "
        f"Gen: {fmt(generation_count, 0)} ({fmt(generation_rate)} tok/s)*"
        f"<br>{resource_summary}"
    )


def build_report(model_results, gpt4o, ids, model_name):
    lines = [
        f"# FPGA design-generation comparison: {model_name} vs GPT-4o",
        "",
        "## Result key",
        "",
        "- `PASS`: All checks passed.",
        "- `FAIL: Gen`: Design generation failed.",
        "- `FAIL: FV`: Functional verification failed.",
        "- `ERROR: Sim`: Simulation failed.",
        "- `FAIL: Syn`: Synthesis failed.",
        "- `FAIL: Imp`: Implementation failed.",
        "- For multiple runs, statuses are counted as `PASS: n` or `FAIL (reason): n`.",
        "",
        "For each run, only its earliest failing stage is counted.",
        "If one model passes and the other fails, the passing model's resource metrics are bold. "
        "Otherwise, bold metrics indicate the lower value; ties are bold in both columns.",
        "",
        f"| ID | Test | {model_name} | GPT-4o |",
        "|---:|---|---|---|",
    ]

    for record_id in ids:
        model_records = model_results.get(record_id, [])
        gpt_records = gpt4o.get(record_id, [])
        all_records = model_records + gpt_records
        module = next(
            (record.get("module", "unknown") for record in all_records),
            "unknown",
        )
        lines.append(
            f"| {record_id} | {module} "
            f"| {model_summary(model_records, gpt_records)} "
            f"| {model_summary(gpt_records, model_records)} |"
        )
    return "\n".join(lines) + "\n"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Compare model and GPT-4o FPGA benchmark result JSON files."
    )
    parser.add_argument(
        "--gemma",
        "--model",
        dest="model_results",
        type=Path,
        default=DEFAULT_GEMMA,
        help="model result JSON path (model name is read from the filename)",
    )
    parser.add_argument("--gpt4o", type=Path, default=DEFAULT_GPT4O)
    parser.add_argument(
        "--ids",
        type=int,
        nargs="+",
        help="Specific IDs to include (default: IDs present in both result files)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Markdown report path (default: {DEFAULT_OUTPUT})",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        model_name = extract_model_name(args.model_results)
        model_results = load_results(args.model_results)
        gpt4o = load_results(args.gpt4o)
        ids = (
            sorted(set(args.ids))
            if args.ids
            else sorted(set(model_results) & set(gpt4o))
        )
        if not ids:
            raise ValueError("No problem IDs are present in both result files.")
        report = build_report(model_results, gpt4o, ids, model_name)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
