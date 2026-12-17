from evaluation.run_eval import evaluate_cases, load_dataset


def test_dataset_has_at_least_thirty_labeled_queries():
    cases = load_dataset()
    assert len(cases) >= 30
    assert len({case["id"] for case in cases}) == len(cases)


def test_scripted_evaluation_is_measured_and_llm_scores_stay_empty(db, graph):
    report = evaluate_cases(db, graph, "scripted")
    assert report["dataset_size"] >= 30
    assert report["llm_intent_accuracy"] is None
    assert report["llm_tool_selection_accuracy"] is None
    assert report["token_usage"] is None
    assert report["estimated_cost_usd"] is None
    assert report["scripted_task_completion_rate"] == 1.0
    assert report["scripted_tool_selection_accuracy"] == 1.0
    assert report["failures"] == []
