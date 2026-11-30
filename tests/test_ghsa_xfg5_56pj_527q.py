"""Regression tests for GHSA-xfg5-56pj-527q:
Remote code execution via eval() of toolbar inputs and EE expressions.
"""

import sys
from types import SimpleNamespace
from unittest.mock import patch

import ipywidgets as widgets
import pytest

from leafmap import leafmap
import leafmap.common as common
import leafmap.toolbar as toolbar


def _walk_widgets(widget):
    yield widget
    for child in getattr(widget, "children", ()) or ():
        yield from _walk_widgets(child)
    if hasattr(widget, "widget"):
        yield from _walk_widgets(widget.widget)


def _pick_widget(m, widget_type, predicate=lambda x: True):
    for ctrl in m.controls:
        for w in _walk_widgets(ctrl):
            if isinstance(w, widget_type) and predicate(w):
                return w
    raise AssertionError(f"Widget of type {widget_type} not found")


def test_parse_dict_input_accepts_valid_and_rejects_code():
    assert toolbar._parse_dict_input("{'min': 0, 'max': 255}") == {
        "min": 0,
        "max": 255,
    }
    assert toolbar._parse_dict_input('{"rescale": "0,1", "flag": true}') == {
        "rescale": "0,1",
        "flag": True,
    }
    assert toolbar._parse_dict_input(
        "{'palette': ['red', 'blue'], 'none': None}"
    ) == {
        "palette": ["red", "blue"],
        "none": None,
    }

    for payload in [
        "{__import__('os').system('echo PWNED')}",
        "{'a': __import__('os').getcwd()}",
        "{1, 2, 3}",
        "[1, 2, 3]",
        "__import__('os').system('id')",
        "1 + 1",
    ]:
        with pytest.raises(ValueError):
            toolbar._parse_dict_input(payload)


def test_open_raster_gui_blocks_eval_rce_poc(tmp_path):
    """Reproduce the exact GHSA-xfg5-56pj-527q PoC against open_raster_gui."""
    marker = tmp_path / "toolbar_pwned.txt"
    payload = (
        f"{{__import__('os').system({sys.executable!r} + ' -c ' + "
        f"\"\\\"open({str(marker)!r}, 'w').write('pwned')\\\"\")}}"
    )

    m = leafmap.Map()
    toolbar.open_raster_gui(m)

    _pick_widget(
        m, widgets.ToggleButtons, lambda x: "COG" in x.options
    ).value = "COG"
    _pick_widget(
        m, widgets.Text, lambda x: "URL" in x.description or "http" in x.placeholder
    ).value = "https://example.com/test.tif"
    _pick_widget(
        m, widgets.Checkbox, lambda x: x.description == "Additional params"
    ).value = True
    _pick_widget(m, widgets.Textarea).value = payload

    with patch.object(m, "add_cog_layer") as mock_add_cog:
        _pick_widget(
            m, widgets.ToggleButtons, lambda x: "Apply" in x.options
        ).value = "Apply"
        assert not marker.exists(), "Toolbar COG eval() payload executed!"
        mock_add_cog.assert_not_called()


def test_oam_search_gui_blocks_eval_rce(tmp_path):
    """Search OpenAerialMap additional params textarea must not execute code."""
    marker = tmp_path / "oam_pwned.txt"
    payload = (
        f"{{__import__('os').system({sys.executable!r} + ' -c ' + "
        f"\"\\\"open({str(marker)!r}, 'w').write('pwned')\\\"\")}}"
    )

    m = leafmap.Map()
    m.set_trait("bounds", ((37.0, -123.0), (38.0, -122.0)))
    toolbar.oam_search_gui(m)

    _pick_widget(
        m, widgets.Checkbox, lambda x: "Additional" in x.description
    ).value = True
    _pick_widget(m, widgets.Textarea).value = payload

    with patch.object(m, "oam_search") as mock_oam:
        _pick_widget(
            m, widgets.ToggleButtons, lambda x: "Search" in x.options
        ).value = "Search"
        assert not marker.exists(), "Toolbar OAM eval() payload executed!"
        mock_oam.assert_not_called()


def test_stac_custom_gui_blocks_eval_rce(tmp_path):
    """Discover STAC Catalog (custom) query_params and add_params must not eval()."""
    marker = tmp_path / "stac_custom_pwned.txt"
    payload = (
        f"{{__import__('os').system({sys.executable!r} + ' -c ' + "
        f"\"\\\"open({str(marker)!r}, 'w').write('pwned')\\\"\")}}"
    )

    m = leafmap.Map()
    m.set_trait("bounds", ((37.0, -123.0), (38.0, -122.0)))
    m.set_catalog_source({"TestCat": "https://example.com/stac/v1"})
    toolbar.stac_custom_gui(m)

    checkboxes = [
        w
        for ctrl in m.controls
        for w in _walk_widgets(ctrl)
        if isinstance(w, widgets.Checkbox) and "Additional" in w.description
    ]
    assert checkboxes
    for cb in checkboxes:
        cb.value = True

    textareas = [
        w
        for ctrl in m.controls
        for w in _walk_widgets(ctrl)
        if isinstance(w, widgets.Textarea)
    ]
    assert textareas
    for ta in textareas:
        ta.value = payload

    with patch.object(toolbar, "stac_search") as mock_search:
        _pick_widget(
            m, widgets.ToggleButtons, lambda x: "Items" in x.options
        ).value = "Items"
        assert not marker.exists(), "stac_custom_gui query eval() payload executed!"
        mock_search.assert_not_called()


def test_safe_parse_ee_object_allows_valid_and_blocks_code():
    """get_ee_tile_url helper parses safe ee.* calls without eval()."""
    calls = []

    class FakeEEObj:
        def __init__(self, name, args, kwargs):
            self.name = name
            self.args = args
            self.kwargs = kwargs

        def first(self):
            calls.append(("first",))
            return self

        def select(self, *args):
            calls.append(("select", args))
            return self

    fake_ee = SimpleNamespace(
        Image=lambda *a, **kw: FakeEEObj("Image", a, kw),
        ImageCollection=lambda *a, **kw: FakeEEObj("ImageCollection", a, kw),
        FeatureCollection=lambda *a, **kw: FakeEEObj("FeatureCollection", a, kw),
        Geometry=SimpleNamespace(
            Point=lambda *a, **kw: FakeEEObj("Geometry.Point", a, kw)
        ),
        data=SimpleNamespace(deleteAsset=lambda *a: calls.append(("DELETE", a))),
    )

    obj1 = common._safe_parse_ee_object("ee.Image('USGS/SRTMGL1_003')", fake_ee)
    assert obj1.name == "Image"
    assert obj1.args == ("USGS/SRTMGL1_003",)

    obj2 = common._safe_parse_ee_object(
        "ee.ImageCollection('ESA/WorldCover/v200').first().select('Map')", fake_ee
    )
    assert obj2.name == "ImageCollection"
    assert ("first",) in calls
    assert ("select", ("Map",)) in calls

    obj3 = common._safe_parse_ee_object("ee.Geometry.Point([-122.4, 37.8])", fake_ee)
    assert obj3.name == "Geometry.Point"

    for payload in [
        "ee.__class__.__init__.__globals__['os'].system('id')",
        "ee.Image(__import__('os').system('id'))",
        "ee.Image('x').__class__",
        "ee.data.deleteAsset('projects/foo/assets/bar')",
        "__import__('os').system('id')",
        "ee.Image('x') or __import__('os').system('id')",
        "ee.Image(*['x'])",
    ]:
        with pytest.raises(ValueError):
            common._safe_parse_ee_object(payload, fake_ee)
    assert not any(c[0] == "DELETE" for c in calls)
