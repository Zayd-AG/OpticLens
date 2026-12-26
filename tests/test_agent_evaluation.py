import json
from dataclasses import asdict

from services.agent.evaluate import _snapshot, evaluate
from services.analysis.warehouse_fixture import make_case


def test_heldout_scorer_keeps_truth_out_of_operational_snapshot():
    operational = make_case(6101, 3, 2, 0.25, 1, "combined_faults")
    snapshot = _snapshot("opaque-fixture", operational)
    serialized = json.dumps(asdict(snapshot))
    for hidden in ("combined_faults", "magnitude", "onset", "ground_truth",
                   "latent_quality", "seed"):
        assert hidden not in serialized


def test_evaluation_marks_model_methods_unrun_without_endpoint():
    result = evaluate(max_cases=9)
    assert result["cases"] == 9
    assert result["methods"]["deterministic_rule"]["cases"] == 9
    assert result["methods"]["fixed_summary_llm"]["status"] == "not_run_no_authorized_model_endpoint"
    assert result["methods"]["tool_calling_llm"]["status"] == "not_run_no_authorized_model_endpoint"
