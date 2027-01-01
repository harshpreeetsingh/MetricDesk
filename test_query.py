"""Network-free checks for CSV parsing, plan validation, and aggregates."""
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from main import Query, app, execute, parse, run

client = TestClient(app)
SAMPLE = (
    "city,channel,revenue,orders\n"
    "Patiala,web,9500,20\n"
    "Delhi,app,14500,40\n"
    "Patiala,app,7300,16\n"
    "Pune,web,8300,12\n"
    "Delhi,web,5700,11\n"
    "Pune,app,3000,8"
)


def expect_422(fn):
    try:
        fn()
    except HTTPException as err:
        assert err.status_code == 422
        return err
    raise AssertionError("expected HTTP 422")


def test_parse_trims_cells_and_blank_lines():
    cols, rows, numeric = parse("city,revenue\n Delhi , 10 \n\nPune,4\n")
    assert cols == ["city", "revenue"]
    assert rows == [["Delhi", "10"], ["Pune", "4"]]
    assert numeric == ["revenue"]


def test_parse_rejects_nul_and_unclosed_quotes():
    expect_422(lambda: parse("city,revenue\nDelhi,10\x00"))
    expect_422(lambda: parse('city,revenue\n"Delhi,10'))


def test_execute_groups_equivalent_numeric_labels():
    result = execute(
        "score,revenue\n1.5,10\n1.50,20\n2,5",
        {"operation": "sum", "measure": "revenue", "group": "score"},
    )
    assert result["rows"] == [["1.5", 30.0], ["2", 5.0]]


def test_execute_rejects_injected_plan_identifiers():
    expect_422(
        lambda: execute(
            "city,revenue\nDelhi,10",
            {
                "operation": "sum",
                "measure": 'revenue") FROM records; DROP TABLE records;--',
                "group": "city",
            },
        )
    )
    expect_422(
        lambda: execute(
            "city,revenue\nDelhi,10",
            {"operation": "sum", "measure": "revenue", "group": 'city";--'},
        )
    )


def test_execute_reports_truncated_groups():
    data = "g,v\n" + "\n".join(f"g{i},{i}" for i in range(60))
    result = execute(data, {"operation": "sum", "measure": "v", "group": "g"})
    assert len(result["rows"]) == 50
    assert result["group_count"] == 60
    assert result["truncated"] is True
    assert result["rows"][0] == ["g59", 59.0]


def test_unknown_and_ambiguous_questions_do_not_call_the_model():
    with patch("main.ask") as model:
        expect_422(lambda: run(Query(data=SAMPLE, question="total profit by city")))
        expect_422(lambda: run(Query(data=SAMPLE, question="total revenue by town")))
        expect_422(lambda: run(Query(data=SAMPLE, question="What is the total?")))
        expect_422(lambda: run(Query(data=SAMPLE, question="total revenue orders by city")))
        model.assert_not_called()


def test_named_columns_override_a_wrong_model_plan():
    with patch(
        "main.ask",
        return_value={"operation": "average", "measure": "orders", "group": "(all)"},
    ):
        result = run(Query(data=SAMPLE, question="total revenue by city"))
    assert result["plan"] == {"operation": "sum", "measure": "revenue", "group": "city"}
    assert result["rows"][0] == ["Delhi", 20200.0]
    assert result["truncated"] is False


def test_count_accepts_star_measure_from_the_model_schema():
    with patch(
        "main.ask",
        return_value={"operation": "count", "measure": "*", "group": "city"},
    ) as model:
        result = run(Query(data=SAMPLE, question="Count rows by city"))
    assert result["rows"] == [["Delhi", 2], ["Patiala", 2], ["Pune", 2]]
    model.assert_called_once()
    schema = model.call_args[0][1]
    assert "*" in schema["properties"]["measure"]["enum"]


def test_filter_column_is_case_insensitive_and_trimmed():
    result = run(
        Query(
            data=SAMPLE,
            question="total revenue by city",
            filter_column=" Channel ",
            filter_value=" web ",
            fast=True,
        )
    )
    assert result["records"] == 3
    assert result["rows"][0] == ["Patiala", 9500.0]


def test_numeric_group_column_is_not_treated_as_the_measure():
    data = "score,revenue\n1.5,10\n2,5\n1.50,20"
    with patch(
        "main.ask",
        return_value={"operation": "sum", "measure": "revenue", "group": "(all)"},
    ):
        result = run(Query(data=data, question="total revenue by score"))
    assert result["plan"]["group"] == "score"
    assert result["rows"][0] == ["1.5", 30.0]


def test_for_each_grouping_uses_the_fast_path():
    result = run(Query(data=SAMPLE, question="total revenue by city", fast=True))
    assert result["route"].startswith("exact")
    with patch("main.ask") as model:
        grouped = run(Query(data=SAMPLE, question="total revenue per city", fast=True))
        model.assert_not_called()
    assert grouped["plan"]["group"] == "city"
    assert grouped["rows"][0][1] == 20200.0


def test_api_rejects_cross_origin_posts():
    response = client.post(
        "/run",
        json={"question": "total revenue by city", "data": SAMPLE, "fast": True},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(name, "ok")
