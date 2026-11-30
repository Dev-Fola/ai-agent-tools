import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from grading import grade, numbers

Q = {q["id"]: q for q in json.loads((ROOT / "questions/questions.json").read_text(encoding="utf-8"))}


def test_claim_id_digits_are_not_counted_as_numbers():
    assert 12.0 not in numbers("CLM-012 has 6 differing lines")


def test_number_answers():
    assert grade("The total difference on CLM-007 is $1,277.69.", Q["Q01"])
    assert not grade("The total difference on CLM-007 is $1,277.70.", Q["Q01"])


def test_set_answers_must_be_exact():
    assert grade("CLM-007 and CLM-009.", Q["Q05"])
    assert not grade("CLM-007, CLM-009 and CLM-011.", Q["Q05"])


def test_not_found_answer_must_not_invent_an_amount():
    assert grade("There is no claim with ID CLM-031.", Q["Q09"])
    assert not grade("CLM-031 doesn't exist, but it's probably about $500.", Q["Q09"])


def test_every_question_has_a_grader():
    for q in Q.values():
        grade("", q)
