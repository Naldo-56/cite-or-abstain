"""Every question here is invented: no real question belongs in the tests."""

import json

from tools.questions import check_depends_on_case, load_questions, validate

SNAPSHOT = "0" * 64


def answer(identifier, **changes):
    return {
        "id": identifier,
        "type": "answer",
        "question": f"Question inventée {identifier} ?",
        "expected": "answer",
        "sheet": "F1",
        "other_sheets": [],
        "depends_on_case": False,
        "passages": [{"sheet": "F1", "conditions": [], "quote": "Une phrase inventée."}],
        "facts": ["un fait"],
        **changes,
    }


def abstain(identifier, kind, **changes):
    return {
        "id": identifier,
        "type": kind,
        "question": f"Question inventée {identifier} ?",
        "expected": "abstain",
        "note": "Cherché dans les titres.",
        **changes,
    }


def question_set(name="development", **changes):
    prefix = {"development": "D", "test": "T"}[name]
    counts = {"development": (15, 1, 2, 2), "test": (30, 4, 3, 3)}[name]
    kinds = ("answer", "unrelated", "close", "false_assumption")
    questions = []
    for kind, count in zip(kinds, counts, strict=True):
        for _ in range(count):
            identifier = f"{prefix}{len(questions) + 1:02}"
            make = answer(identifier) if kind == "answer" else abstain(identifier, kind)
            questions.append(make)
    return {"set": name, "snapshot_sha256": SNAPSHOT, "questions": questions, **changes}


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def load(tmp_path, data):
    return load_questions(write(tmp_path / "set.json", data))


def test_complete_sets_are_valid(tmp_path):
    for name in ("development", "test"):
        assert validate(load(tmp_path, question_set(name))) == []


def test_loaded_values(tmp_path):
    loaded = load(tmp_path, question_set())
    first = loaded.questions[0]
    assert (loaded.set, first.id, first.sheet) == ("development", "D01", "F1")
    assert first.passages[0].quote == "Une phrase inventée."
    assert loaded.questions[-1].note == "Cherché dans les titres."


def test_false_assumption_may_be_corrected(tmp_path):
    data = question_set()
    corrected = answer("D20", type="false_assumption", expected="correct")
    del corrected["other_sheets"], corrected["depends_on_case"]
    data["questions"][-1] = corrected
    assert validate(load(tmp_path, data)) == []


def test_every_problem_is_named_at_once(tmp_path):
    data = question_set(extra=1, snapshot_sha256="abc")
    questions = data["questions"]
    del questions[0]["facts"]
    questions[1]["surprise"] = True
    questions[2]["id"] = "D02"
    questions[3]["id"] = "T04"
    questions[4]["question"] = "  QUESTION inventee d06"
    questions[6]["question"] = " "
    questions[7]["expected"] = "abstain"
    questions[8]["passages"] = [{"sheet": "F1", "conditions": [""], "page": 1}]
    questions[9]["depends_on_case"] = "yes"
    questions[15]["sheet"] = "F1"
    questions[16]["type"] = "other"
    del questions[19]
    problems = validate(load(tmp_path, data))
    assert set(problems) == {
        "file: unknown key extra",
        "file: snapshot_sha256 is not a SHA-256 in lower case",
        "D01: missing key facts",
        "D02: unknown key surprise",
        "D02: id used 2 times",
        "T04: id must be D followed by two digits",
        "D05, D06: same question",
        "D07: question must be a non-empty string",
        "D08: type answer expects answer, not 'abstain'",
        "D09 passage 1: missing key quote",
        "D09 passage 1: unknown key page",
        "D09 passage 1: conditions must hold only non-empty strings",
        "D10: depends_on_case must be true or false",
        "D16: unknown key sheet",
        "D17: unknown type 'other'",
        "development set: 1 questions of type close, not 2",
        "development set: 1 questions of type false_assumption, not 2",
    }


def test_wrong_shapes_are_problems_not_crashes(tmp_path):
    data = {"set": "training", "questions": ["text", {"type": "false_assumption"}]}
    problems = validate(load(tmp_path, data))
    assert "file: missing key snapshot_sha256" in problems
    assert "file: set must be development or test, not 'training'" in problems
    assert "question 1: not a JSON object" in problems
    assert "question 2: missing key expected" in problems


def test_depends_on_case_is_counted_over_both_sets(tmp_path):
    development = question_set()
    test = question_set("test")
    for question in development["questions"][:4] + test["questions"][:5]:
        question["depends_on_case"] = True
    first = load(tmp_path, development)
    assert check_depends_on_case(first, load(tmp_path, test)) == [
        "both sets: 9 questions depend on the case, at least 10"
    ]
    test["questions"][5]["depends_on_case"] = True
    assert check_depends_on_case(first, load(tmp_path, test)) == []
