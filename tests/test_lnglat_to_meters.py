"""Tests for the conversion from longitude and latitude to Web Mercator."""

import pytest

from leafmap import common

# Web Mercator is a square, so x and y have the same limit.
LIMIT = 20037508.342789244


@pytest.mark.parametrize("latitude", [85.06, 89.9, 90, 95])
def test_latitude_is_limited_to_web_mercator(latitude):
    assert common.lnglat_to_meters(0, latitude)[1] == pytest.approx(LIMIT)
    assert common.lnglat_to_meters(0, -latitude)[1] == pytest.approx(-LIMIT)


@pytest.mark.parametrize("point", [(0, 0), (-122.4, 37.8), (151.2, -33.9), (180, 85)])
def test_round_trip_inside_the_limits(point):
    x, y = common.lnglat_to_meters(*point)
    assert common.meters_to_lnglat(x, y) == pytest.approx(point)


def test_world_bounds():
    x_range, y_range = common.bounds_to_xy_range([-180, -90, 180, 90])
    assert x_range == pytest.approx((-LIMIT, LIMIT))
    assert y_range == pytest.approx((-LIMIT, LIMIT))
