import importlib

import pytest


@pytest.mark.parametrize("name", ["pipeline", "assistant"])
def test_package_imports_and_has_docstring(name):
    package = importlib.import_module(name)

    assert package.__doc__ and package.__doc__.strip()
