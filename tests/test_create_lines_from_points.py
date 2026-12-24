"""Tests for create_lines_from_points."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point

from leafmap.common import create_lines_from_points


def _points(ids, coords, crs="EPSG:4326"):
    geometry = [Point(xy) for xy in coords]
    return gpd.GeoDataFrame({"id": ids}, geometry=geometry, crs=crs)


def test_geodataframes_pair_by_id_column_not_row_index():
    src = _points([1, 2], [(0, 0), (10, 0)])
    dst = _points([2, 1], [(11, 0), (1, 0)])

    lines = create_lines_from_points(src, dst, return_gdf=True)

    ends = {row["id"]: row.geometry.coords[-1] for _, row in lines.iterrows()}
    assert ends == {1: (1, 0), 2: (11, 0)}
    # One degree of longitude on the equator of the WGS84 ellipsoid
    assert list(lines["distance"]) == pytest.approx([111319.49, 111319.49])


def test_distance_is_geodesic_away_from_the_equator():
    src = _points([1], [(0, 60)])
    dst = _points([1], [(1, 60)])

    lines = create_lines_from_points(src, dst, return_gdf=True)

    # One degree of longitude at 60 degrees on WGS84 is about 55.8 km
    assert lines["distance"].iloc[0] == pytest.approx(55799.47, abs=0.01)


def test_projected_input_gives_longitude_latitude_lines():
    src = _points([1], [(10, 60)]).to_crs("EPSG:32632")
    dst = _points([1], [(11, 60)]).to_crs("EPSG:32632")

    lines = create_lines_from_points(src, dst, return_gdf=True)

    coords = [v for xy in lines.geometry.iloc[0].coords for v in xy]
    assert coords == pytest.approx([10, 60, 11, 60])
    assert lines["distance"].iloc[0] == pytest.approx(55799.47, abs=0.01)


def test_no_matching_points_gives_an_empty_result():
    src = _points([1], [(0, 0)])
    dst = _points([2], [(1, 0)])

    lines = create_lines_from_points(src, dst, return_gdf=True)
    assert len(lines) == 0
    assert lines.crs == "EPSG:4326"
    assert {"id", "distance", "geometry"} <= set(lines.columns)

    geojson = create_lines_from_points(src, dst)
    assert geojson == {"type": "FeatureCollection", "features": []}


def test_points_without_an_id_or_a_geometry_are_skipped():
    src = _points([1, None, 3, 4], [(0, 0), (5, 5), (6, 6), (7, 7)])
    dst = _points([1, None, 3, 4], [(1, 0), (8, 8), (9, 9), (9, 0)])
    src.loc[2, "geometry"] = None
    dst.loc[3, "geometry"] = None

    lines = create_lines_from_points(src, dst, return_gdf=True)
    assert list(lines["id"]) == [1]


def test_dict_features_without_a_match_key_are_skipped():
    """Skip GeoJSON features that lack the match key in both places."""
    src = _points([1, 2], [(0, 0), (5, 5)]).__geo_interface__
    dst = _points([1, 2], [(1, 0), (8, 8)]).__geo_interface__
    for collection in (src, dst):
        del collection["features"][1]["id"]
        del collection["features"][1]["properties"]["id"]

    lines = create_lines_from_points(src, dst, return_gdf=True)
    assert list(lines["id"]) == [1]


def test_unknown_column_raises():
    """Report a column that no feature has instead of returning no lines."""
    points = _points([1], [(0, 0)])
    with pytest.raises(KeyError, match="name"):
        create_lines_from_points(points, points, col="name")


def test_dict_features_with_nan_id_or_no_geometry_member_are_skipped():
    """Skip NaN ids, even the same NaN object, and absent geometry members."""
    src = _points([1, 2, 3], [(0, 0), (5, 5), (6, 6)]).__geo_interface__
    dst = _points([1, 2, 3], [(1, 0), (8, 8), (9, 9)]).__geo_interface__
    for collection in (src, dst):
        collection["features"][1]["properties"]["id"] = np.nan
        del collection["features"][2]["geometry"]

    lines = create_lines_from_points(src, dst, return_gdf=True)
    assert list(lines["id"]) == [1]
