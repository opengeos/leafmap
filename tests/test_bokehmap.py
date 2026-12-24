"""Tests for the bokeh backend."""

import pytest

pytest.importorskip("bokeh")

import geopandas as gpd
from bokeh.embed import file_html
from bokeh.resources import CDN
from shapely.geometry import Point

import leafmap.bokehmap as leafmap


@pytest.mark.parametrize(
    "kwargs, glyph",
    [({}, "Scatter"), ({"size": 10}, "Scatter"), ({"radius": 5}, "Circle")],
)
def test_add_points(kwargs, glyph):
    """Points use a scatter glyph, or a circle glyph when a radius is given."""
    m = leafmap.Map()
    points = gpd.GeoDataFrame({"n": [1]}, geometry=[Point(10, 20)], crs="EPSG:4326")

    m.add_gdf(points, **kwargs)

    renderer = m.figure.renderers[-1]
    assert type(renderer.glyph).__name__ == glyph
    for name, value in kwargs.items():
        assert getattr(renderer.glyph, name) == value
    assert glyph in file_html(m.figure, CDN)
