"""Fixtures for all backend tests.

The fakes and builders of the AI search are in ``ai_search_fakes.py``. A test imports them
from that module by its name: "conftest" is not a safe module name, because each test
directory can have its own ``conftest.py``.
"""

from ai_search_fakes import make_ranker, make_search  # noqa: F401
