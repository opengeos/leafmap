"""Tests for vector_area (issue #1432)."""

import geopandas as gpd
import pytest
from pyproj import Geod
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiPolygon,
    Point,
    Polygon,
    box,
)

from leafmap.common import vector_area


def _geodesic_km2(gdf):
    geod = Geod(ellps="WGS84")
    return sum(abs(geod.geometry_area_perimeter(g)[0]) for g in gdf.geometry) / 1e6


@pytest.mark.parametrize("lat", [0, 45, 60])
def test_default_is_ground_area_at_any_latitude(lat):
    """A 1x1 degree box gives its geodesic area, not its Web Mercator area."""
    gdf = gpd.GeoDataFrame(geometry=[box(10, lat, 11, lat + 1)], crs="EPSG:4326")

    assert vector_area(gdf, unit="km2") == pytest.approx(_geodesic_km2(gdf), rel=1e-9)


def test_default_agrees_with_an_equal_area_crs():
    gdf = gpd.GeoDataFrame(
        geometry=[box(10, 60, 11, 61), box(-5, 30, -3, 31)], crs="EPSG:4326"
    )

    assert vector_area(gdf, unit="km2") == pytest.approx(
        vector_area(gdf, unit="km2", crs="EPSG:6933"), rel=1e-3
    )


def test_projected_input_and_units():
    gdf = gpd.GeoDataFrame(geometry=[box(10, 45, 11, 46)], crs="EPSG:4326")
    m2 = vector_area(gdf.to_crs("EPSG:32632"))

    assert m2 == pytest.approx(_geodesic_km2(gdf) * 1e6, rel=1e-9)
    assert vector_area(gdf, unit="ha") == pytest.approx(m2 / 1e4)
    assert vector_area(gdf, unit="acres") == pytest.approx(m2 / 4046.8564224)


def test_explicit_crs_measures_in_that_crs():
    """Passing a CRS keeps the planar area in that CRS, as image_filesize relies on."""
    gdf = gpd.GeoDataFrame(geometry=[box(10, 60, 11, 61)], crs="EPSG:4326")

    assert vector_area(gdf, crs="EPSG:3857") == pytest.approx(
        gdf.to_crs("EPSG:3857").area.sum()
    )


def test_multipolygon_measures_each_component_regardless_of_winding():
    left = box(0, 0, 1, 1)
    right = box(2, 0, 3, 1)
    clockwise = Polygon(list(right.exterior.coords)[::-1])
    combined = gpd.GeoDataFrame(geometry=[MultiPolygon([left, clockwise])], crs=4326)
    separate = gpd.GeoDataFrame(geometry=[left, right], crs=4326)

    assert vector_area(combined, unit="km2") == pytest.approx(_geodesic_km2(separate))


def test_polygon_subtracts_hole_with_same_winding_as_shell():
    shell = box(0, 0, 3, 3)
    hole = box(1, 1, 2, 2)
    polygon = Polygon(shell.exterior.coords, [hole.exterior.coords])
    with_hole = gpd.GeoDataFrame(geometry=[polygon], crs=4326)
    correct_winding = Polygon(shell.exterior.coords, [list(hole.exterior.coords)[::-1]])
    expected = gpd.GeoDataFrame(geometry=[correct_winding], crs=4326)

    assert vector_area(with_hole, unit="km2") == pytest.approx(_geodesic_km2(expected))


def test_rejects_a_hole_larger_than_the_measured_shell():
    shell = box(-179, -80, 179, 80)
    hole = box(-10, -10, 10, 10)
    polygon = Polygon(shell.exterior.coords, [hole.exterior.coords])
    gdf = gpd.GeoDataFrame(geometry=[polygon], crs=4326)

    with pytest.raises(ValueError, match="holes exceed the measured shell area"):
        vector_area(gdf)


def test_only_polygonal_members_contribute_area():
    line = LineString([(0, 0), (1, 0), (1, 1)])
    polygon = box(0, 0, 1, 1)
    collection = GeometryCollection([line, GeometryCollection([Point(0, 0), polygon])])
    without_polygons = gpd.GeoDataFrame(geometry=[line, Polygon(), None], crs=4326)
    mixed = gpd.GeoDataFrame(geometry=[collection, line], crs=4326)
    expected = gpd.GeoDataFrame(geometry=[polygon], crs=4326)

    assert vector_area(without_polygons) == 0
    assert vector_area(mixed, unit="km2") == pytest.approx(_geodesic_km2(expected))
