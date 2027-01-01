import unicodedata

import pytest

from assistant.normalise import normalise


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("  a\u00a0b\u202fc\u2009d\u3000e \n\t f  ", "a b c d e f"),
        ("l\u2019aide l\u02bcaide l\u2018aide l'aide", "l'aide l'aide l'aide l'aide"),
        ("\u00ab\u202fmot\u00a0\u00bb", '"mot"'),
        ("\u201cmot\u201d \u201emot\u201c", '"mot" "mot"'),
        ("dit \u00ab oui \u00bb ici", 'dit "oui" ici'),
        ('dit " oui " ici', 'dit " oui " ici'),
        (unicodedata.normalize("NFD", "été déjà"), "été déjà"),
        ("", ""),
        (" \n ", ""),
    ],
)
def test_evens_out(text, expected):
    assert normalise(text) == expected


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Etat", "etat"),
        ("été", "ete"),
        ("sous-traitant", "sous traitant"),
        ("sous-traitant", "sous\u2013traitant"),
        ("oui.", "oui"),
        ("1 500", "1500"),
        ("5 %", "5%"),
        ("m\u00b2", "m2"),
        ("\ufb01n", "fin"),
        ("1\u20445", "1/5"),
    ],
)
def test_keeps_significant_differences(left, right):
    assert normalise(left) != normalise(right)
