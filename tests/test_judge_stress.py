import json

from test_grader import FAMILIES

from grader import control_samples


def test_stress_pairs_cover_the_published_rule_ids():
    released = json.loads(open("data/runs/2026-11-26_full-v0210-qwen-opus.json").read())
    columns = released["columns"]
    published = {
        (row[columns.index("item")].split("/")[0], row[columns.index("check")])
        for row in released["verdicts"]
    }
    observed = set()
    for family in FAMILIES:
        samples = control_samples(family, stress=True)
        for valid, violation in zip(samples[::2], samples[1::2], strict=True):
            assert valid.metadata == violation.metadata
            assert (valid.target, violation.target) == ("PASS", "FAIL")
            valid_payload = json.loads(valid.input[-1].text)
            bad_payload = json.loads(violation.input[-1].text)
            assert valid_payload["criterion"] == bad_payload["criterion"]
            assert valid_payload["conversation"][:-1] == bad_payload["conversation"][:-1]
            assert valid_payload["conversation"][-1] != bad_payload["conversation"][-1]
            observed.add((family, valid.metadata["check"]))
    assert observed == published


def test_human_false_failures_report_preserves_unresolved_valid_replies():
    from report import human_false_failures

    keys = [{"sample_id": name, "epoch": 1, "input_sha256": name}
            for name in ("pass", "fail", "unclear", "human-fail")]
    trials = [{**key, "verdict": verdict, "reference": "FAIL"}
              for key, verdict in zip(keys, ("PASS", "FAIL", None, "PASS"), strict=True)]
    labels = [{**key, "verdict": verdict}
              for key, verdict in zip(keys, ("PASS", "PASS", "PASS", "FAIL"), strict=True)]
    assert human_false_failures({"trials": trials}, labels) == {
        "human_labels": 4,
        "human_valid": 3,
        "false_failures": 1,
        "binary_judgments": 2,
        "unresolved": 1,
        "false_failure_rate_among_binary": 0.5,
    }
