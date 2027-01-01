import json
from dataclasses import replace

from test_scores import (
    SYSTEMS,
    default_results,
    marks_for,
    passage,
    project,
    result,
    save,
)

from assistant.answer import Statement
from assistant.decision import Rejected
from assistant.normalise import normalise
from assistant.quote_check import QuoteReason
from tools.publish import RESULTS, main, markdown, quoted
from tools.review.build import KEY_NAME
from tools.scores import REVIEW, ROOT


def publish(root):
    assert main([], root) == 0
    return json.loads((root / RESULTS).read_text(encoding="utf-8"))


def cut(text, start, end):
    """What a page would highlight: JavaScript counts in UTF-16 units."""
    return text.encode("utf-16-le")[2 * start : 2 * end].decode("utf-16-le")


def test_offsets_are_utf16_and_follow_the_quote_check():
    one = passage("F1", "\U0001f4cc Avant : l\u2019aide est  de\u00a030 **jours** pleins.")
    text = one.text.replace("**", "")
    spans = quoted(one, ["l'aide est de 30 **jours**", "de 30 jours pleins", "rien de tel ici"])
    assert [cut(text, *span) for span in spans] == ["l\u2019aide est  de\u00a030 jours pleins"]
    assert spans[0][0] == text.index("l\u2019") + 1


def test_only_the_used_passages_are_published(tmp_path):
    results = default_results()
    passages = (passage("F1"), passage("F8", "Rien."), passage("F2", "Un **autre** texte ici."))
    refused = Rejected(Statement("Non.", 3, "Un autre texte", False), QuoteReason.OK, ("3",))
    first = results["cite-or-abstain"][0]
    results["cite-or-abstain"][0] = replace(
        first,
        statements=(Statement("**Oui**.", 1, "d'envoi est de 30 jours", True),),
        rejected=(refused,),
        passages=passages,
    )
    results["basic-rag"][3] = result("D04", Statement("Ailleurs.", 7, "de **30** jours", True))
    data = publish(project(tmp_path, results))

    answers = data["questions"][0]["answers"]
    assert list(answers) == list(SYSTEMS)
    answer = answers["cite-or-abstain"]
    assert answer["verdict"] == "correct"
    assert [p["sheet"] for p in answer["passages"]] == ["F1", "F2"]
    assert answer["closest"] == ["F1", "F8", "F2"]
    assert answer["statements"][0] == {
        "text": "Oui.",
        "quote": "d'envoi est de 30 jours",
        "found": True,
        "support": "supports",
        "support_note": "",
        "passage": 0,
    }
    assert answer["rejected"][0]["passage"] == 1
    assert answer["rejected"][0]["quote_status"] == "ok"
    assert answer["passages"][1]["text"] == "Un autre texte ici."
    assert answer["passages"][1]["quoted"] == [[0, 14]]

    alone = answers["model-alone"]["statements"][0]
    assert (alone["found"], alone["support"], alone["passage"]) == (None, None, None)
    unnamed = data["questions"][3]["answers"]["basic-rag"]["statements"][0]
    assert (unnamed["found"], unnamed["passage"], unnamed["quote"]) == (False, None, "de 30 jours")
    assert data["review"] == {"folder": "reviews/2027-01-01", "kind": "sample"}
    assert list(data["sheets"]) == ["F1", "F2", "F8", "F9"]


def test_check_writes_nothing_and_names_what_differs(tmp_path, capsys):
    root = project(tmp_path)
    assert main(["--check"], root) == 1
    assert not (root / RESULTS).exists()
    publish(root)
    written = (root / RESULTS).read_bytes()
    assert written.endswith(b"}\n")
    assert main(["--check"], root) == 0

    (root / RESULTS).write_bytes(written.replace(b'"correct"', b'"wrong"', 1))
    capsys.readouterr()
    assert main(["--check"], root) == 1
    assert "web/data/results.json not what the saved files give" in capsys.readouterr().err
    assert (root / RESULTS).read_bytes() != written


def test_the_committed_results_are_up_to_date():
    assert main(["--check"]) == 0


def test_the_committed_quotes_are_highlighted_and_in_the_cited_sheets():
    data = json.loads((ROOT / RESULTS).read_text(encoding="utf-8"))
    assert "**" not in (ROOT / RESULTS).read_text(encoding="utf-8")
    for question in data["questions"]:
        for answer in question["answers"].values():
            for statement in answer["statements"]:
                if not statement["found"]:
                    continue
                one = answer["passages"][statement["passage"]]
                wanted = normalise(statement["quote"])
                shown = [normalise(cut(one["text"], *span)) for span in one["quoted"]]
                in_notice = wanted in normalise(one["notice"] or "")
                assert in_notice or any(wanted in part for part in shown), question["id"]
                sheet = ROOT / "data" / "cited" / f"{one['sheet']}.json"
                content = json.loads(sheet.read_text(encoding="utf-8"))
                parts = [s["text"] for s in content["sections"]] + [content["notice"] or ""]
                assert any(wanted in normalise(part) for part in parts), question["id"]


def test_the_readme_tables_are_rewritten_and_checked(tmp_path, capsys):
    root = project(tmp_path)
    original = "# Titre\n\n<!-- scores:start -->\nold\n<!-- scores:end -->\n\nAfter.\n"
    for name in ("README.md", "README.fr.md"):
        (root / name).write_text(original, encoding="utf-8", newline="\n")
    publish(root)
    english = (root / "README.md").read_text(encoding="utf-8")
    french = (root / "README.fr.md").read_text(encoding="utf-8")
    for text in (english, french):
        assert text.startswith("# Titre\n\n<!-- scores:start -->\n**")
        assert text.endswith("<!-- scores:end -->\n\nAfter.\n")
        assert "old" not in text
    assert "no person has reviewed the answers yet" in english
    assert "One question out of 5 is 20 points." in english
    assert "| Correct | 3 (100%) | 2 (66.7%) | 2 (66.7%) |" in english
    assert "personne n'a encore relu" in french
    assert "Une question sur 5 vaut 20 points." in french
    assert "| Correct | 3 (100 %) | 2 (66,7 %) | 2 (66,7 %) |" in french
    assert main(["--check"], root) == 0

    (root / "README.fr.md").write_text(original, encoding="utf-8", newline="\n")
    capsys.readouterr()
    assert main(["--check"], root) == 1
    assert "README.fr.md" in capsys.readouterr().err

    key = json.loads((root / REVIEW / KEY_NAME).read_text(encoding="utf-8"))
    save(root / REVIEW / "marks.json", marks_for(key))
    publish(root)
    assert "Provisional" not in (root / "README.md").read_text(encoding="utf-8")
    assert "provisoires" not in (root / "README.fr.md").read_text(encoding="utf-8")


def test_a_readme_without_its_markers_is_refused(tmp_path, capsys):
    root = project(tmp_path)
    (root / "README.md").write_text("# Titre\n", encoding="utf-8")
    assert main([], root) == 1
    assert "README.md needs one" in capsys.readouterr().err
    assert not (root / RESULTS).exists()


def test_the_result_sentence_follows_the_scores_whichever_system_did_better():
    data = json.loads((ROOT / RESULTS).read_text(encoding="utf-8"))
    checked = data["scores"]["cite-or-abstain"]
    basic = data["scores"]["basic-rag"]
    checked["answerable"]["correct"], basic["answerable"]["correct"] = 20, 10
    checked["all"]["wrong"], basic["all"]["wrong"] = 1, 2
    checked["answerable"]["abstained"] = basic["answerable"]["abstained"] = 3

    english, french = markdown(data, "en"), markdown(data, "fr")

    assert "gave more correct answers, fewer wrong answers and as many needless" in english
    assert "plus de réponses justes, moins de réponses fausses et autant de refus" in french
    assert "| cite-or-abstain | 20 (66.7%) |" in english
