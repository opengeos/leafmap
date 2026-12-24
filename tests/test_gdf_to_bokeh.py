"""Tests for gdf_to_bokeh."""

import math

import pytest

pytest.importorskip("bokeh")

import geopandas as gpd
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Point, box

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


def test_missing_geometry_has_no_coordinates():
    gdf = gpd.GeoDataFrame({"n": [1, 2]}, geometry=[box(0, 0, 1, 1), None], crs=4326)

    data = common.gdf_to_bokeh(gdf).data

    assert len(data["x"][0]) == len(data["y"][0]) == 5
    assert data["x"][1] == data["y"][1] == []


def test_line_is_not_drawn_as_a_polygon():
    line = LineString([(0, 0), (1, 1), (2, 0)])
    gdf = gpd.GeoDataFrame({"n": [1, 2]}, geometry=[box(0, 0, 1, 1), line], crs=4326)

    with pytest.raises(AttributeError):
        common.gdf_to_bokeh(gdf)


def test_missing_geometry_in_the_first_row():
    """The first row with a geometry decides the type."""
    gdf = gpd.GeoDataFrame({"n": [1, 2]}, geometry=[None, box(0, 0, 1, 1)], crs=4326)

    data = common.gdf_to_bokeh(gdf).data

    assert list(data["n"]) == [1, 2]
    assert [len(x) for x in data["x"]] == [len(y) for y in data["y"]] == [0, 5]


def test_all_geometries_missing():
    """A table without any geometry gives empty coordinates."""
    gdf = gpd.GeoDataFrame({"n": [1, 2]}, geometry=[None, None], crs=4326)

    data = common.gdf_to_bokeh(gdf).data

    assert list(data["x"]) == list(data["y"]) == [[], []]


@pytest.mark.parametrize("value", [None, Point()])
@pytest.mark.parametrize("missing", [0, 1])
def test_missing_point_is_nan(missing, value):
    """Point tables keep one number per row, NaN where the point is missing."""
    points = [Point(1, 2), Point(1, 2)]
    points[missing] = value
    gdf = gpd.GeoDataFrame({"n": [1, 2]}, geometry=points, crs=4326)

    data = common.gdf_to_bokeh(gdf).data

    x, y = common.lnglat_to_meters(1, 2)
    assert math.isnan(data["x"][missing]) and math.isnan(data["y"][missing])
    assert data["x"][1 - missing] == pytest.approx(x)
    assert data["y"][1 - missing] == pytest.approx(y)


def test_geometry_collection_is_not_unpacked():
    """A collection in a polygon table is a mixed table, even around a polygon."""
    square = box(0, 0, 1, 1)
    gdf = gpd.GeoDataFrame(
        {"n": [1, 2]}, geometry=[square, GeometryCollection([square])], crs=4326
    )

    with pytest.raises(AttributeError):
        common.gdf_to_bokeh(gdf)
