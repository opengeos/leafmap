"""Tests for showing HTML in a notebook."""

import importlib.util
import os
import sys
import types
from html.parser import HTMLParser

import pytest

from leafmap import common

PAGE = '<html><body title="a &amp; b">"Zürich" & more</body></html>'


class IFrameParser(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag == "iframe":
            self.iframe = dict(attrs)


@pytest.fixture
def iframe(monkeypatch):
    """Return the attributes of the iframe that was displayed last."""
    displayed = []
    monkeypatch.setattr("IPython.display.display", displayed.append)

    def attributes():
        parser = IFrameParser()
        parser.feed(displayed[-1]._repr_html_())
        return parser.iframe

    return attributes


@pytest.mark.parametrize("html", [PAGE, "\n" + PAGE, PAGE.encode("utf-8")])
def test_display_html_content(iframe, html):
    common.display_html(html, width="50%", height=300)

    text = html.decode("utf-8") if isinstance(html, bytes) else html
    assert iframe()["srcdoc"] == text
    assert iframe()["src"] == "about:blank"
    assert (iframe()["width"], iframe()["height"]) == ("50%", "300")


def test_display_html_file(iframe, tmp_path):
    path = tmp_path / "map.html"
    path.write_text(PAGE, encoding="utf-8")

    common.display_html(str(path))

    assert iframe()["srcdoc"] == PAGE


def test_kepler_static_map(iframe, monkeypatch, tmp_path):
    class KeplerGl:
        def save_to_html(self, file_name, read_only):
            with open(file_name, "w", encoding="utf-8") as f:
                f.write(PAGE)

    monkeypatch.delenv("USE_MKDOCS", raising=False)
    monkeypatch.setitem(
        sys.modules, "keplergl", types.SimpleNamespace(KeplerGl=KeplerGl)
    )
    # Load a separate copy, so that no other test gets the stand-in
    path = os.path.join(os.path.dirname(common.__file__), "kepler.py")
    spec = importlib.util.spec_from_file_location("leafmap._kepler_copy", path)
    kepler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kepler)

    m = kepler.Map.__new__(kepler.Map)
    m.static_map(out_file=str(tmp_path / "kepler.html"))

    assert iframe()["srcdoc"] == PAGE
