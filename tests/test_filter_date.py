"""Tests for filter_date and disjoint."""

import warnings

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

from leafmap import common


@pytest.fixture
def points():
    return gpd.GeoDataFrame(
        {"date": ["2023-01-01", "2023-06-01"]},
        geometry=[Point(0, 0), Point(1, 1)],
        crs="EPSG:4326",
    )


def test_filter_date_leaves_the_data_alone(points):
    result = common.filter_date(points, "2023-02-01", "2023-12-31")

    assert result["date"].tolist() == ["2023-06-01"]
    assert list(result.columns) == ["date", "geometry"]
    assert list(points.columns) == ["date", "geometry"]


def test_filter_date_result_can_be_changed(points):
    """Pandas 2 warns when a column is assigned to an uncopied selection."""
    result = common.filter_date(points, "2023-02-01", "2023-12-31")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result["new"] = 1

    assert "new" not in points.columns


@pytest.mark.parametrize("tz", [None, "UTC"])
def test_filter_date_without_end_includes_today(tz):
    now = pd.Timestamp.now(tz=tz)
    ages = {"a day": "1D", "a minute": "1min", "tomorrow": "-1D"}
    df = pd.DataFrame(
        {"age": list(ages), "date": [now - pd.Timedelta(age) for age in ages.values()]}
    )

    assert common.filter_date(df)["age"].tolist() == ["a day", "a minute"]


def test_filter_date_with_dates_left_as_text(monkeypatch):
    """Before pandas 3, to_datetime(errors="ignore") returned the text as it was."""
    monkeypatch.setattr(pd, "to_datetime", lambda dates, **kwargs: dates)
    df = pd.DataFrame({"date": ["2023-01-01", "2023-06-01", "unknown"]})

    result = common.filter_date(df, date_args={"errors": "ignore"})

    assert result["date"].tolist() == ["2023-01-01", "2023-06-01"]


def test_disjoint_leaves_the_data_alone(points):
    result = common.disjoint(points, points.iloc[[0]])

    assert result["date"].tolist() == ["2023-06-01"]
    assert list(result.columns) == ["date", "geometry"]
    assert list(points.columns) == ["date", "geometry"]
