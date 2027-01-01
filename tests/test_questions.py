"""Every question here is invented: no real question belongs in the tests."""

import json
import zipfile

import pytest

from tools import questions as tool
from tools.questions import (
    check_depends_on_case,
    check_frozen,
    check_passages,
    file_hash,
    load_questions,
    main,
    overlap,
    validate,
)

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
    del corrected["depends_on_case"]
    corrected["other_sheets"] = ["F3"]
    data["questions"][-1] = corrected
    loaded = load(tmp_path, data)
    assert validate(loaded) == []
    assert loaded.questions[-1].other_sheets == ("F3",)
    corrected["depends_on_case"] = True
    assert validate(load(tmp_path, data)) == ["D20: unknown key depends_on_case"]


def test_other_sheets_of_a_correction_count_in_overlap(tmp_path):
    development = question_set()
    corrected = answer("D01", type="false_assumption", expected="correct", other_sheets=["F3"])
    del corrected["depends_on_case"]
    development["questions"] = [corrected]
    test = question_set("test")
    test["questions"] = [answer("T01", question="Sujet différent", sheet="F3", passages=[])]
    assert overlap(load(tmp_path, development), load(tmp_path, test)) == [
        "sheet F3 is expected in both sets: D01, T01"
    ]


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


SHEET = """<?xml version="1.0" encoding="UTF-8"?>
<Publication xmlns:dc="http://purl.org/dc/elements/1.1/" ID="F1" type="Fiche"
    spUrl="https://example.org/F1">
  <dc:title>Fiche inventée</dc:title>
  <dc:date>modified 2026-01-01</dc:date>
  <Texte>
    <Paragraphe>La déclaration inventée est gratuite.</Paragraphe>
    <Paragraphe>Une phrase inventée.</Paragraphe>
    <BlocCas>
      <Cas>
        <Titre><Paragraphe>Boutique bleue</Paragraphe></Titre>
        <Paragraphe>Le délai est de 8 jours.</Paragraphe>
      </Cas>
    </BlocCas>
  </Texte>
</Publication>
"""


def snapshot(tmp_path, sheets=("F1",)):
    path = tmp_path / "sheets.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for identifier in sheets:
            archive.writestr(f"{identifier}.xml", SHEET.replace('ID="F1"', f'ID="{identifier}"'))
    return path


def with_passages(tmp_path, snapshot_sha256, *passages):
    data = question_set(snapshot_sha256=snapshot_sha256)
    data["questions"] = [answer("D01", passages=list(passages))]
    return load(tmp_path, data)


def passage(quote, *conditions, sheet="F1"):
    return {"sheet": sheet, "conditions": list(conditions), "quote": quote}


def test_quotes_are_found_under_their_conditions(tmp_path):
    archive = snapshot(tmp_path)
    loaded = with_passages(
        tmp_path,
        file_hash(archive),
        passage("déclaration inventée est gratuite"),
        passage("Le délai est de 8 jours.", "Boutique bleue"),
    )
    assert check_passages(loaded, archive) == []


def test_wrong_quotes_conditions_and_snapshot_are_reported(tmp_path):
    loaded = with_passages(
        tmp_path,
        SNAPSHOT,
        passage("La déclaration inventee est gratuite."),
        passage("claration inventée"),
        passage("Le délai est de 8 jours."),
        passage("La déclaration inventée est gratuite.", "Boutique bleue"),
        passage("La déclaration inventée est gratuite.", sheet="F2"),
    )
    assert check_passages(loaded, snapshot(tmp_path)) == [
        "file: snapshot_sha256 is not the hash of the ZIP",
        "D01 passage 1: quote not found word for word in F1",
        "D01 passage 2: quote not found word for word in F1",
        "D01 passage 3: quote found, but not under these conditions",
        "D01 passage 4: quote found, but not under these conditions",
        "D01 passage 5: sheet F2 is neither sheet nor in other_sheets",
        "D01 passage 5: sheet F2 is not read from the ZIP",
    ]


def test_named_sheets_must_be_in_the_snapshot(tmp_path):
    archive = snapshot(tmp_path)
    data = question_set(snapshot_sha256=file_hash(archive))
    quote = passage("déclaration inventée est gratuite")
    data["questions"] = [answer("D01", sheet="F8", other_sheets=["F1", "F9"], passages=[quote])]
    assert check_passages(load(tmp_path, data), archive) == [
        "D01: sheet F8 is not read from the ZIP",
        "D01: sheet F9 is not read from the ZIP",
    ]


def test_overlap_finds_near_questions_and_shared_sheets(tmp_path):
    development = question_set()
    test = question_set("test")
    for question in test["questions"]:
        question["question"] = f"Sujet {question['id']}"
        if question["type"] == "answer":
            question["sheet"] = "F2"
            question["passages"][0]["sheet"] = "F2"
    assert overlap(load(tmp_path, development), load(tmp_path, test)) == []
    development["questions"][0]["question"] = "Quel est le délai pour déclarer une enseigne ?"
    test["questions"][0]["question"] = "DELAIS pour declarer l'enseigne"
    test["questions"][1]["other_sheets"] = ["F1"]
    assert overlap(load(tmp_path, development), load(tmp_path, test))[0] == (
        "D01, T01: same or nearly the same question"
    )
    assert overlap(load(tmp_path, development), load(tmp_path, test))[1].startswith(
        "sheet F1 is expected in both sets: D01, "
    )


def test_questions_differing_by_their_subject_are_distinct(tmp_path):
    development = question_set()
    development["questions"] = [abstain("D01", "close", question="Quel capital pour une SAS ?")]
    test = question_set("test")
    test["questions"] = [abstain("T01", "close", question="Quel capital pour une SARL ?")]
    assert overlap(load(tmp_path, development), load(tmp_path, test)) == []


@pytest.fixture
def hash_path(tmp_path, monkeypatch):
    path = tmp_path / "questions" / "test.sha256"
    monkeypatch.setattr(tool, "HASH_PATH", path)
    return path


def two_sets(tmp_path):
    """Two sets with no problem at all, and their snapshot in sheets.zip."""
    digest = file_hash(snapshot(tmp_path, ("F1", "F2")))
    development = question_set(snapshot_sha256=digest)
    for question in development["questions"][:10]:
        question["depends_on_case"] = True
    test = question_set("test", snapshot_sha256=digest)
    for question in test["questions"]:
        question["question"] = f"Sujet {question['id']}"
        if question["type"] == "answer":
            question["sheet"] = "F2"
            question["passages"][0]["sheet"] = "F2"
    return write(tmp_path / "dev.json", development), write(tmp_path / "test.json", test)


def freeze(development, test):
    archive = development.parent / "sheets.zip"
    return main(["freeze", str(test), "--dev", str(development), "--zip", str(archive)])


def test_freeze_writes_a_sha256sum_line_once(tmp_path, hash_path, capsys):
    development, test = two_sets(tmp_path)
    assert freeze(development, test) == 0
    line = f"{file_hash(test)}  test.json\n"
    assert hash_path.read_text(encoding="utf-8") == line
    assert freeze(development, test) == 0
    test.write_bytes(test.read_bytes() + b"\n")
    assert freeze(development, test) == 1
    assert hash_path.read_text(encoding="utf-8") == line
    assert "is not replaced" in capsys.readouterr().err


def break_test_set(development, test):
    del test["questions"][0]


def break_development_set(development, test):
    del development["questions"][0]["facts"]


def break_quote(development, test):
    test["questions"][0]["passages"][0]["quote"] = "Une phrase absente."


def break_overlap(development, test):
    test["questions"][0]["question"] = development["questions"][0]["question"]


def break_case_count(development, test):
    development["questions"][0]["depends_on_case"] = False


def break_set_name(development, test):
    test["set"] = "development"


@pytest.mark.parametrize(
    "breaking",
    [
        break_test_set,
        break_development_set,
        break_quote,
        break_overlap,
        break_case_count,
        break_set_name,
    ],
)
def test_freeze_refuses_any_problem(tmp_path, hash_path, capsys, breaking):
    development, test = two_sets(tmp_path)
    sets = [json.loads(path.read_text(encoding="utf-8")) for path in (development, test)]
    breaking(*sets)
    write(development, sets[0])
    write(test, sets[1])
    assert freeze(development, test) == 1
    assert "not frozen" in capsys.readouterr().out
    assert not hash_path.exists()


def test_freeze_requires_the_development_set_and_the_zip(tmp_path, hash_path):
    development, test = two_sets(tmp_path)
    for options in (["--dev", str(development)], ["--zip", str(tmp_path / "sheets.zip")]):
        with pytest.raises(SystemExit):
            main(["freeze", str(test), *options])
    assert not hash_path.exists()


def test_frozen_states(tmp_path):
    test, hash_file = tmp_path / "test.json", tmp_path / "test.sha256"
    assert check_frozen(test, hash_file).ok
    test.write_bytes(b"{}")
    assert "not frozen" in check_frozen(test, hash_file).message
    hash_file.write_text(f"{file_hash(test)}  test.json\n", encoding="utf-8")
    assert check_frozen(test, hash_file).ok
    test.write_bytes(b"{ }")
    assert not check_frozen(test, hash_file).ok
    test.unlink()
    secret = check_frozen(test, hash_file)
    assert secret.ok and "not published" in secret.message
    hash_file.write_text("abc\n", encoding="utf-8")
    assert not check_frozen(test, hash_file).ok


def test_check_command(tmp_path, hash_path, capsys):
    development, test = two_sets(tmp_path)
    arguments = ["check", str(development), "--test", str(test)]
    assert main(arguments) == 0
    assert freeze(development, test) == 0
    assert main(arguments) == 0
    test.unlink()
    capsys.readouterr()
    assert main(arguments) == 0
    assert "file not published" in capsys.readouterr().out
    hash_path.unlink()
    assert main(arguments) == 1
    assert "error:" in capsys.readouterr().err


def test_check_command_reports_problems(tmp_path, hash_path, capsys):
    development, test = two_sets(tmp_path)
    assert freeze(development, test) == 0
    write(test, question_set("test"))
    assert main(["check", str(development), "--test", str(test)]) == 1
    output = capsys.readouterr().out
    assert "differs from the frozen test set" in output
    assert "sheet F1 is expected in both sets" in output
    assert main(["check", str(development), "--zip", str(snapshot(tmp_path))]) == 1
    assert "dev.json: file: snapshot_sha256" in capsys.readouterr().out


def check_directory(directory):
    """Every problem of the question files of a directory. Any of them may be missing."""
    development, test = directory / "dev.json", directory / "test.json"
    problems = [
        f"{path.name}: only dev.json and test.json are checked"
        for path in sorted(directory.glob("*.json"))
        if path not in (development, test)
    ]
    published = test if test.exists() else None
    if published and not (directory / "test.sha256").exists():
        problems.append("test.json: published before its hash, test.sha256")
    if development.exists():
        return problems + tool.check(development, published, None)[0]
    frozen = check_frozen(test, directory / "test.sha256")
    if not frozen.ok:
        problems.append(frozen.message)
    if published:
        problems += validate(load_questions(published))
    return problems


def test_real_question_files():
    assert check_directory(tool.HASH_PATH.parent) == []


def test_directory_check_covers_every_state(tmp_path, hash_path):
    directory = hash_path.parent
    assert check_directory(directory) == []
    development, test = two_sets(tmp_path)
    directory.mkdir()
    test = test.rename(directory / "test.json")
    unhashed = ["test.json: published before its hash, test.sha256"]
    assert check_directory(directory) == unhashed
    development = development.rename(directory / "dev.json")
    assert check_directory(directory) == unhashed
    development = development.rename(tmp_path / "dev.json")
    assert freeze(development, test) == 0
    development.rename(directory / "dev.json")
    assert check_directory(directory) == []
    test.write_bytes(test.read_bytes() + b"\n")
    assert "differs from the frozen" in check_directory(directory)[0]
    test.unlink()
    assert check_directory(directory) == []
    (directory / "other.json").write_text("{}", encoding="utf-8")
    assert check_directory(directory) == ["other.json: only dev.json and test.json are checked"]
