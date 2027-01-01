"""The settings of the measured run of cite-or-abstain, for the local assistant.

A test compares them with the saved run: changing one means the measures no longer apply.
"""

from assistant.search import SearchParameters
from pipeline.index import DEFAULT_MODEL

EMBEDDING_MODEL = DEFAULT_MODEL
EMBEDDING_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
SEARCH = SearchParameters()
THRESHOLD = 0.55
