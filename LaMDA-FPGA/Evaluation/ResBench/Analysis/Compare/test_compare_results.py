from compare_results import build_report, status_summary


def test_multiple_runs_count_only_statuses_that_occurred():
    passing_run = {
        "Generation": "PASS",
        "Functional Verification": "PASS",
        "Simulation": "PASS",
        "Synthesis": "PASS",
        "Implementation": "PASS",
    }
    results = [
        passing_run,
        passing_run,
        {
            "Generation": "PASS",
            "Functional Verification": "FAIL",
            "Simulation": "FAIL",
            "Synthesis": "FAIL",
            "Implementation": "FAIL",
        },
        {
            "Generation": "FAIL",
            "Functional Verification": "FAIL",
            "Simulation": "FAIL",
            "Synthesis": "FAIL",
            "Implementation": "FAIL",
        },
    ]

    summary = status_summary(results)
    assert summary == "PASS: 2, FAIL (Gen): 1, FAIL (FV): 1<br>"
    assert status_summary([passing_run, passing_run]) == "PASS: 2<br>"
    assert "Sim" not in summary
    assert "Syn" not in summary
    assert "Imp" not in summary

    report = build_report({7: results}, {}, [7], "model")
    assert "PASS: 2, FAIL (Gen): 1, FAIL (FV): 1<br>" in report


def test_single_run_keeps_existing_status_display():
    assert status_summary([{"Generation": "PASS"}]) == "**PASS**<br>"
    assert status_summary(
        [{"Generation": "PASS", "Functional Verification": "FAIL"}]
    ) == "FAIL: FV<br>"
    assert status_summary([{"Simulation": "FAIL"}]) == "ERROR: Sim<br>"
