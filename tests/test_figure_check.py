import pytest

from assistant.figure_check import check_figures

EQUAL = [
    ("1 500 €", "1500 euros"),
    ("1.500 €", "1\u202f500 €"),
    ("1 500,00 €", "1500 EUR"),
    ("€ 1500", "1 500 euros"),
    ("83 600 €", "83,6 k€"),
    ("83 600 €", "83,6 K €"),
    ("2 millions d'euros", "2 000 000 €"),
    ("1,5 M€", "1 500 000 euros"),
    ("3 milliards d'euros", "3 Md€"),
    ("50 centimes", "0,50 €"),
    ("5 %", "5%"),
    ("5 %", "5 pour cent"),
    ("5,50 %", "5,5 %"),
    ("3 salariés", "jusqu'à 3 personnes"),
]

DIFFERENT = [
    ("5 %", "5 €"),
    ("5 €", "5 %"),
    ("5 %", "5"),
    ("50 €", "50"),
    ("50", "50 €"),
    ("5 %", "50 %"),
    ("5 %", "5,5 %"),
    ("100 €", "2 100 €"),
    ("1 500 €", "1 500 $"),
    ("83 600 €", "83,6 €"),
    ("2 millions d'euros", "2 milliards d'euros"),
    ("20 €", "-20 €"),
    ("1,500 €", "1 500 €"),
    ("1,500 €", "1,5 €"),
    ("5 M€", "5 m€"),
    ("10 %", "10 ‰"),
    ("½", "0,5"),
]


@pytest.mark.parametrize(("statement", "quote"), EQUAL)
def test_accepts_the_same_figure_written_differently(statement, quote):
    result = check_figures(statement, quote)

    assert result.ok
    assert result.missing == []


@pytest.mark.parametrize(("statement", "quote"), DIFFERENT)
def test_rejects_another_value_or_unit(statement, quote):
    result = check_figures(statement, quote)

    assert not result.ok
    assert result.missing


@pytest.mark.parametrize(
    "text",
    ["Le taux est de 1,500 % sur 2.1.3", "Une pièce P0 de 20 m² à 10k", "Aucun chiffre ici."],
)
def test_a_text_proves_itself(text):
    assert check_figures(text, text).ok


def test_lists_each_unproved_figure_once_as_written():
    statement = "La prime est de 1\u202f500 €, soit 1500 euros, avec 7 % et 3 parts."

    result = check_figures(statement, "La prime couvre 3 parts.")

    assert result.missing == ["1\u202f500 €", "7 %"]
