from app.evaluation import as_csv, run_evaluation


def test_reproducible_development_report():
    result = run_evaluation(split="development")
    assert result["cases"] == 1
    assert result["mode"] == "Offline extractive"
    assert len(result["rows"]) == 3
    assert all(row["qa_accuracy"] is None for row in result["rows"])
    relay = result["rows"][-1]
    assert relay["constraint_retention"] == 1
    assert relay["budget_compliance"] == 1
    assert "retrieval_recall" in as_csv(result).splitlines()[0]
