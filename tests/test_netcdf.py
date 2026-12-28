"""Tests for the netCDF functions."""

from pathlib import Path
from unittest import mock

import numpy as np
import pytest
import rasterio
import rioxarray  # noqa: F401, registers the rio accessor
import xarray as xr

from leafmap import common

NAMES = {"lat": "latitude", "lon": "longitude"}


@pytest.fixture
def dataset():
    """A dataset that names its dimensions like ERA5."""
    levels = np.array([1000, 850, 500])
    values = np.ones((3, 3, 4), dtype="float32") * levels[:, None, None]
    return xr.Dataset(
        {"t": (("level", "latitude", "longitude"), values)},
        coords={
            "level": levels,
            "latitude": [60.0, 50.0, 40.0],
            "longitude": [0.0, 90.0, 180.0, 270.0],
        },
    )


def test_level_with_another_name(dataset, tmp_path):
    filename = str(tmp_path / "era5.nc")
    dataset.to_netcdf(filename)

    output = common.netcdf_to_tif(filename, lev="level", level_index=1, **NAMES)

    with rasterio.open(output) as src:
        assert src.count == 1
        assert (src.read(1) == 850).all()


@pytest.mark.parametrize("name", ["DATA.NC", "DATA.NC4", "a.nc_files/data.nc"])
def test_default_output_path(dataset, tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    dataset.isel(level=0, drop=True).to_netcdf(path)
    content = path.read_bytes()

    output = common.netcdf_to_tif(str(path), **NAMES)

    assert Path(output) == path.with_suffix(".tif")
    assert Path(output).exists()
    assert path.read_bytes() == content


def test_tile_layer_with_another_longitude_name(dataset, tmp_path):
    path = tmp_path / "DATA.NC"
    dataset.isel(level=0, drop=True).to_netcdf(path)
    content = path.read_bytes()

    with mock.patch.object(common, "get_local_tile_layer") as get_layer:
        common.netcdf_tile_layer(str(path), **NAMES)

    output = get_layer.call_args.args[0]
    assert Path(output) == path.with_suffix(".tif")
    assert path.read_bytes() == content
    with rasterio.open(output) as src:
        assert src.bounds.left == -225
        assert src.crs.to_epsg() == 4326


def test_tile_layer_keeps_the_crs_of_the_file(tmp_path):
    path = tmp_path / "projected.nc"
    data = xr.Dataset(
        {"t": (("y", "x"), np.ones((2, 2), dtype="float32"))},
        coords={"y": [2000.0, 1000.0], "x": [1000.0, 2000.0]},
    )
    data.rio.write_crs("EPSG:3857").to_netcdf(path)

    with mock.patch.object(common, "get_local_tile_layer") as get_layer:
        common.netcdf_tile_layer(str(path), lat="y", lon="x", shift_lon=False)

    with rasterio.open(get_layer.call_args.args[0]) as src:
        assert src.count == 1
        assert src.crs.to_epsg() == 3857
