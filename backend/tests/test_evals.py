import re
from collections import Counter

import pytest

from app.core import config
from evals import common

SECTIONS = set(
    re.findall(r"^## (.+)$", (config.KNOWLEDGE_DIR / "regulamento.md").read_text(), re.M)
)
SUITES = ["retrieval"]


@pytest.mark.parametrize("suite", SUITES)
def test_dataset_is_well_formed(suite):
    cases = common.load_cases(suite)

    assert len(cases) >= 20
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "há identificadores repetidos"
    assert {c["split"] for c in cases} <= {"dev", "test"}
    questions = [c["question"].strip().lower() for c in cases]
    assert len(questions) == len(set(questions)), "há perguntas repetidas"


def test_retrieval_cases_point_to_real_sections_and_cover_all_of_them():
    cases = common.load_cases("retrieval")

    expected = {s for c in cases for s in c["expected_sections"]}
    assert expected <= SECTIONS, f"secções que não existem: {expected - SECTIONS}"
    assert expected == SECTIONS, f"secções sem nenhuma pergunta: {SECTIONS - expected}"
    # Cada secção tem perguntas nos dois grupos, para o `test` não ficar com buracos.
    per_split = Counter((c["split"], s) for c in cases for s in c["expected_sections"])
    assert all(per_split[(split, s)] >= 1 for split in ("dev", "test") for s in SECTIONS)


@pytest.mark.parametrize(
    ("successes", "total", "low", "high"),
    [(0, 0, 0.0, 0.0), (10, 10, 0.72, 1.0), (5, 10, 0.24, 0.76), (0, 10, 0.0, 0.28)],
)
def test_wilson_interval(successes, total, low, high):
    got_low, got_high = common.wilson(successes, total)

    assert got_low == pytest.approx(low, abs=0.02)
    assert got_high == pytest.approx(high, abs=0.02)


def test_rate_formats_the_percentage_and_the_interval():
    result = common.rate(20, 23)

    assert (result["k"], result["n"], result["pct"]) == (20, 23, 87.0)
    assert result["ci_low"] < 87.0 < result["ci_high"]
    assert "20/23" in common.show(result)
