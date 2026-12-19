"""Tests for the inputs accepted by zonal_stats."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import box, mapping

from leafmap.common import zonal_stats

rasterio = pytest.importorskip("rasterio")
rxr = pytest.importorskip("rioxarray")
pytest.importorskip("rasterstats")

TRANSFORM = rasterio.transform.from_origin(0, 20, 1, 1)
VALUES = np.arange(400, dtype="float32").reshape(20, 20)
MEANS = [332.5, 180.5]


@pytest.fixture
def gdf():
    return gpd.GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[box(1, 1, 5, 5), box(8, 8, 14, 14)],
        crs="EPSG:4326",
    )


def _write(path, bands, crs="EPSG:4326", transform=TRANSFORM, nodata=None):
    bands = np.asarray(bands)
    count, height, width = bands.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        count=count,
        height=height,
        width=width,
        dtype=bands.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
    ) as dst:
        dst.write(bands)
    return str(path)


def _means(stats):
    return [s["mean"] for s in stats]


def test_ndarray(gdf):
    stats = zonal_stats(gdf, VALUES, affine=TRANSFORM, stats=["mean"])

    assert _means(stats) == pytest.approx(MEANS)


@pytest.mark.parametrize(
    "arrange",
    [
        lambda da: da,
        lambda da: da.squeeze("band"),
        lambda da: da.transpose("y", "x", "band"),
        lambda da: da.sortby("y"),
    ],
    ids=["bands_first", "2d", "bands_last", "south_up"],
)
def test_data_array(tmp_path, gdf, arrange):
    path = _write(tmp_path / "raster.tif", [VALUES])
    with rxr.open_rasterio(path) as da:
        stats = zonal_stats(gdf, arrange(da), stats=["mean"])

    assert _means(stats) == pytest.approx(MEANS)


def test_data_array_band_num(tmp_path, gdf):
    path = _write(tmp_path / "raster.tif", [VALUES, VALUES * 10])
    with rxr.open_rasterio(path) as da:
        stats = zonal_stats(gdf, da, band_num=2, stats=["mean"])

    assert _means(stats) == pytest.approx([m * 10 for m in MEANS])


def test_data_array_is_reprojected_like_a_path(tmp_path):
    path = _write(
        tmp_path / "utm.tif",
        [VALUES],
        crs="EPSG:32633",
        transform=rasterio.transform.from_origin(500000, 4001000, 50, 50),
    )
    gdf = gpd.GeoDataFrame(
        geometry=[box(500100, 4000100, 500500, 4000500)], crs="EPSG:32633"
    ).to_crs("EPSG:4326")
    expected = zonal_stats(gdf, path, stats=["mean", "count"])

    with rxr.open_rasterio(path) as da:
        assert zonal_stats(gdf, da, stats=["mean", "count"]) == expected


@pytest.mark.parametrize(
    "to_list",
    [
        lambda gdf: gdf.__geo_interface__["features"],
        lambda gdf: [mapping(geom) for geom in gdf.geometry],
        lambda gdf: list(gdf.geometry),
    ],
    ids=["features", "geometries", "shapely"],
)
def test_list_of_vectors(tmp_path, gdf, to_list):
    path = _write(tmp_path / "raster.tif", [VALUES])

    assert _means(zonal_stats(to_list(gdf), path, stats=["mean"])) == pytest.approx(
        MEANS
    )


def test_gdf_out_crs(tmp_path, gdf):
    path = _write(tmp_path / "raster.tif", [VALUES])
    features = gdf.__geo_interface__["features"]
    kwargs = {"stats": ["mean"], "gdf_out": True}

    # Vectors without a CRS are in the CRS of the raster
    assert zonal_stats(features, path, **kwargs).crs == "EPSG:4326"
    # An array has no CRS, so the vectors keep theirs
    out = zonal_stats(gdf, VALUES, affine=TRANSFORM, **kwargs)
    assert out.crs == gdf.crs
    assert out["name"].tolist() == ["a", "b"]
    assert out["mean"].tolist() == pytest.approx(MEANS)
    # Neither input has a CRS
    assert zonal_stats(features, VALUES, affine=TRANSFORM, **kwargs).crs is None


@pytest.mark.parametrize("source", ["path", "reader", "data_array"])
def test_nodata_overrides_metadata(tmp_path, gdf, source):
    values = VALUES.copy()
    values[:, :10] = -1
    path = _write(tmp_path / "raster.tif", [values], nodata=-9999)
    kwargs = {"nodata": -1, "stats": ["count", "min"]}

    if source == "path":
        stats = zonal_stats(gdf, path, **kwargs)
    elif source == "reader":
        with rasterio.open(path) as src:
            stats = zonal_stats(gdf, src, **kwargs)
    else:
        with rxr.open_rasterio(path) as da:
            stats = zonal_stats(gdf, da, **kwargs)

    assert stats == [{"count": 0, "min": None}, {"count": 24, "min": 130.0}]
