"""Tests for the conversion from longitude and latitude to Web Mercator."""

import pytest

from leafmap import common

# The value that lnglat_to_meters() uses when a latitude can't be projected.
NORTH = 20048966


@pytest.mark.parametrize("latitude", [90, 95])
def test_poles_are_finite(latitude):
    assert common.lnglat_to_meters(0, latitude)[1] == NORTH
    assert common.lnglat_to_meters(0, -latitude)[1] == -NORTH


@pytest.mark.parametrize("point", [(0, 0), (-122.4, 37.8), (151.2, -33.9), (180, 88)])
def test_round_trip_between_the_poles(point):
    x, y = common.lnglat_to_meters(*point)
    assert common.meters_to_lnglat(x, y) == pytest.approx(point)


def test_world_bounds():
    _, y_range = common.bounds_to_xy_range([-180, -90, 180, 90])
    assert y_range == (-NORTH, NORTH)
