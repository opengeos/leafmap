"""Tests for convert_to_gdf and df_to_gdf."""

import pandas as pd
import pytest

from leafmap import common


@pytest.fixture
def cities():
    return pd.DataFrame({"name": ["a", "b"], "lat": [1.0, 2.0], "lon": [3.0, 4.0]})


def test_convert_to_gdf_leaves_the_data_alone(cities):
    before = cities.copy()
    gdf = common.convert_to_gdf(cities, lat="lat", lon="lon")
    assert [(p.x, p.y) for p in gdf.geometry] == [(3, 1), (4, 2)]
    pd.testing.assert_frame_equal(cities, before)


@pytest.mark.parametrize("columns", [["name"], ["name", "lat", "lon"]])
def test_convert_to_gdf_can_reuse_the_included_list(cities, columns):
    included = list(columns)
    for _ in range(2):
        gdf = common.convert_to_gdf(cities, lat="lat", lon="lon", included=included)
        assert list(gdf.columns) == ["name", "lat", "lon", "geometry"]
    assert included == columns


def test_convert_to_gdf_with_a_geometry_column():
    df = pd.DataFrame({"geom": ['{"type": "Point", "coordinates": [1, 2]}', None]})
    before = df.copy()
    gdf = common.convert_to_gdf(df, geometry="geom")
    assert [(p.x, p.y) for p in gdf.geometry] == [(1, 2)]
    pd.testing.assert_frame_equal(df, before)


def test_df_to_gdf_can_convert_the_same_data_twice():
    df = pd.DataFrame({"geometry": ["POINT (1 2)"]})
    for _ in range(2):
        gdf = common.df_to_gdf(df)
        assert (gdf.geometry[0].x, gdf.geometry[0].y) == (1, 2)
    assert df["geometry"].tolist() == ["POINT (1 2)"]
