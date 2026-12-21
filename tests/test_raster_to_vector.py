"""Tests for polygonizing classified rasters."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box

from leafmap.common import raster_to_vector

rasterio = pytest.importorskip("rasterio")


def _vectorize(tmp_path, pixels, nodata=None, mask=None):
    source = tmp_path / "classes.tif"
    output = tmp_path / "classes.gpkg"
    with rasterio.open(
        source,
        "w",
        driver="GTiff",
        width=len(pixels),
        height=1,
        count=1,
        dtype="uint8",
        crs="EPSG:3857",
        transform=rasterio.transform.from_origin(100, 200, 10, 10),
        nodata=nodata,
    ) as dst:
        dst.write(np.array([pixels], dtype="uint8"), 1)
        if mask is not None:
            dst.write_mask(np.array([mask], dtype="uint8"))

    raster_to_vector(str(source), str(output))
    return gpd.read_file(output)


def test_nonzero_nodata_is_not_a_class(tmp_path):
    result = _vectorize(tmp_path, [0, 1, 1, 255], nodata=255)

    assert result.crs.to_epsg() == 3857
    assert result["value"].tolist() == [1]
    assert result.geometry.iloc[0].equals(box(110, 190, 130, 200))


def test_dataset_mask_limits_polygon_extent(tmp_path):
    result = _vectorize(tmp_path, [0, 1, 1, 1], mask=[255, 255, 255, 0])

    assert result["value"].tolist() == [1]
    assert result.geometry.iloc[0].equals(box(110, 190, 130, 200))


def test_all_nodata_writes_an_empty_layer(tmp_path):
    result = _vectorize(tmp_path, [255, 255], nodata=255)

    assert result.empty
    assert result.crs.to_epsg() == 3857
