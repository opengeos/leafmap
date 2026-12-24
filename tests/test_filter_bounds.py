"""Tests for filter_bounds."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point, box

from leafmap import common


@pytest.fixture
def points():
    return gpd.GeoDataFrame(
        {"name": ["inside", "outside"]},
        geometry=[Point(10, 50), Point(30, 50)],
        crs="EPSG:4326",
    )


@pytest.mark.parametrize("data_crs", ["EPSG:4326", "EPSG:3857"])
@pytest.mark.parametrize("bbox_crs", ["EPSG:4326", "EPSG:3857"])
@pytest.mark.parametrize("within", [False, True])
def test_bbox_in_another_crs(points, data_crs, bbox_crs, within):
    data = points.to_crs(data_crs)
    bbox = gpd.GeoDataFrame(geometry=[box(5, 45, 15, 55)], crs="EPSG:4326")

    result = common.filter_bounds(data, bbox.to_crs(bbox_crs), within=within)

    assert result["name"].tolist() == ["inside"]
    assert result.crs == data.crs


def test_bbox_file_in_another_crs(points, tmp_path):
    path = str(tmp_path / "bbox.gpkg")
    bbox = gpd.GeoDataFrame(geometry=[box(5, 45, 15, 55)], crs="EPSG:4326")
    bbox.to_crs("EPSG:3857").to_file(path)

    assert common.filter_bounds(points, path)["name"].tolist() == ["inside"]


@pytest.mark.parametrize("data_crs", ["EPSG:4326", "EPSG:3857", None])
@pytest.mark.parametrize("kind", [list, tuple, np.array])
def test_bbox_coordinates(points, data_crs, kind):
    data = points.set_crs(None, allow_override=True)
    if data_crs:
        data = points.to_crs(data_crs)
    bounds = data.geometry.iloc[0].buffer(1).bounds

    result = common.filter_bounds(data, kind(bounds))

    assert result["name"].tolist() == ["inside"]


def test_bbox_with_wrong_length(points):
    with pytest.raises(ValueError):
        common.filter_bounds(points, [0, 1, 2])


def test_bbox_edges_follow_the_projection():
    """A wide box keeps points near its edges when the data is projected."""
    data = gpd.GeoDataFrame(
        {"name": ["inside", "outside"]},
        geometry=[Point(-95, 30.1), Point(-95, 45.1)],
        crs="EPSG:4326",
    ).to_crs("EPSG:5070")
    bbox = gpd.GeoDataFrame(geometry=[box(-120, 30, -70, 45)], crs="EPSG:4326")

    assert common.filter_bounds(data, bbox)["name"].tolist() == ["inside"]
