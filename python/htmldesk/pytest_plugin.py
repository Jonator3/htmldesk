"""The pytest fixture ``htmldesk_app``. Turn it on in a ``conftest.py``::

    pytest_plugins = ["htmldesk.pytest_plugin"]

    def test_save(htmldesk_app):
        win = MainWindow()
        htmldesk_app.click("#save")
"""

import pytest

from .testing import headless


@pytest.fixture
def htmldesk_app():
    with headless() as driver:
        yield driver
