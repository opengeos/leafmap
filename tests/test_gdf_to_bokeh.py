"""Tests for gdf_to_bokeh."""

import math

import pytest

pytest.importorskip("bokeh")

import geopandas as gpd
from shapely.geometry import MultiPolygon, box

from leafmap import common


def split(values):
    """Split coordinates into the parts between NaN values."""
    parts = [[]]
    for value in values:
        if math.isnan(value):
            parts.append([])
        else:
            parts[-1].append(value)
    return parts


def test_all_parts_of_a_multipolygon():
    first, second, third = box(0, 0, 1, 1), box(5, 5, 6, 7), box(-3, -3, -2, -1)
    gdf = gpd.GeoDataFrame(
        {"name": ["two parts", "one part"]},
        geometry=[MultiPolygon([first, second]), third],
        crs="EPSG:4326",
    )

    data = common.gdf_to_bokeh(gdf).data

    for row, polygons in enumerate([[first, second], [third]]):
        xs, ys = split(data["x"][row]), split(data["y"][row])
        assert len(xs) == len(ys) == len(polygons)
        for x, y, polygon in zip(xs, ys, polygons):
            edge = [
                common.lnglat_to_meters(*point) for point in polygon.exterior.coords
            ]
            assert x == pytest.approx([point[0] for point in edge])
            assert y == pytest.approx([point[1] for point in edge])
