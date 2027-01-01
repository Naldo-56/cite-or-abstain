import pytest

from assistant.prompt import (
    MAX_QUESTION_LENGTH,
    EmptyQuestion,
    QuestionTooLong,
    clean_question,
)


def test_control_characters_are_removed():
    assert clean_question("  Quel\x00 est\x1b le\nseuil\t?\x7f\r\n") == "Quel est le seuil ?"


def test_unpaired_surrogates_are_removed():
    assert clean_question("Seuil\ud800 ?") == "Seuil ?"


@pytest.mark.parametrize("question", ["", "   ", "\n\t", "\x00\x01"])
def test_empty_question(question):
    with pytest.raises(EmptyQuestion):
        clean_question(question)


def test_longest_question():
    longest = "é" * MAX_QUESTION_LENGTH
    assert MAX_QUESTION_LENGTH == 500
    assert clean_question(f"  {longest}\x00 ") == longest
    with pytest.raises(QuestionTooLong):
        clean_question(longest + "é")
