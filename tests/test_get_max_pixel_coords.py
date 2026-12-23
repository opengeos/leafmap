"""Tests for get_max_pixel_coords."""

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import LineString, Point, Polygon, box, mapping

from leafmap.common import get_max_pixel_coords

rasterio = pytest.importorskip("rasterio")

TRANSFORM = rasterio.transform.from_origin(0.0, 4.0, 1.0, 1.0)


def _write_raster(path, bands, crs="EPSG:4326", transform=TRANSFORM, nodata=None):
    bands = np.asarray(bands)
    if bands.ndim == 2:
        bands = bands[np.newaxis, :, :]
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


def test_return_gdf_default_and_output(tmp_path):
    arr = np.array(
        [
            [1.0, 2.0, 3.0, 4.0],
            [5.0, 42.0, 6.0, 7.0],
            [8.0, 9.0, 10.0, 11.0],
            [12.0, 13.0, 14.0, 15.0],
        ],
        dtype=np.float32,
    )
    tif = _write_raster(tmp_path / "sample.tif", arr)
    out_file = tmp_path / "max_point.geojson"

    gdf = get_max_pixel_coords(tif, output=str(out_file))

    assert isinstance(gdf, gpd.GeoDataFrame)
    assert len(gdf) == 1
    assert gdf.crs == "EPSG:4326"
    assert gdf["x"].iloc[0] == pytest.approx(1.5)
    assert gdf["y"].iloc[0] == pytest.approx(2.5)
    assert gdf["max_value"].iloc[0] == pytest.approx(42.0)
    assert (gdf.geometry.iloc[0].x, gdf.geometry.iloc[0].y) == pytest.approx((1.5, 2.5))
    assert out_file.exists()

    reloaded = gpd.read_file(out_file)
    assert reloaded["max_value"].iloc[0] == pytest.approx(42.0)


def test_ignores_nodata_and_nan(tmp_path):
    arr = np.array(
        [
            [9999.0, 1.0, 2.0, 3.0],
            [4.0, 10.0, 5.0, 6.0],
            [7.0, 8.0, 9.0, np.nan],
            [-2.0, -5.0, -1.0, -3.0],
        ],
        dtype=np.float32,
    )
    tif = _write_raster(tmp_path / "nodata_nan.tif", arr, nodata=9999.0)

    result = get_max_pixel_coords(tif, return_gdf=False)
    assert result["max_value"] == pytest.approx(10.0)
    assert result["coordinates"] == pytest.approx((1.5, 2.5))
    assert result["crs"] == "EPSG:4326"

    all_nan = _write_raster(
        tmp_path / "all_nan.tif", np.full((2, 2), np.nan, dtype=np.float32)
    )
    with pytest.raises(ValueError, match="No valid pixels"):
        get_max_pixel_coords(all_nan)


@pytest.mark.parametrize(
    "roi_kind",
    ["gdf", "geoseries", "feature_collection", "feature", "geometry", "path"],
)
def test_roi_input_types(tmp_path, roi_kind):
    arr = np.array(
        [
            [100.0, 1.0, 2.0, 3.0],
            [4.0, 5.0, 6.0, 7.0],
            [8.0, 9.0, 25.0, 11.0],
            [12.0, 13.0, 14.0, 15.0],
        ],
        dtype=np.float32,
    )
    tif = _write_raster(tmp_path / "roi_types.tif", arr)
    poly = box(2.0, 0.0, 4.0, 2.0)
    roi_gdf = gpd.GeoDataFrame(geometry=[poly], crs="EPSG:4326")

    if roi_kind == "gdf":
        roi = roi_gdf
    elif roi_kind == "geoseries":
        roi = roi_gdf.geometry
    elif roi_kind == "feature_collection":
        roi = roi_gdf.__geo_interface__
    elif roi_kind == "feature":
        roi = roi_gdf.__geo_interface__["features"][0]
    elif roi_kind == "geometry":
        roi = mapping(poly)
    else:
        roi_path = tmp_path / "roi.geojson"
        roi_gdf.to_file(roi_path, driver="GeoJSON")
        roi = roi_path

    gdf = get_max_pixel_coords(tif, roi=roi)
    assert isinstance(gdf, gpd.GeoDataFrame)
    assert gdf["max_value"].iloc[0] == pytest.approx(25.0)
    assert (gdf["x"].iloc[0], gdf["y"].iloc[0]) == pytest.approx((2.5, 1.5))


def test_roi_uses_all_features(tmp_path):
    arr = np.array(
        [
            [10.0, 1.0, 2.0, 3.0],
            [4.0, 5.0, 6.0, 7.0],
            [8.0, 9.0, 11.0, 12.0],
            [13.0, 14.0, 15.0, 50.0],
        ],
        dtype=np.float32,
    )
    tif = _write_raster(tmp_path / "multi_roi.tif", arr)
    roi_gdf = gpd.GeoDataFrame(
        geometry=[box(0.0, 3.0, 1.0, 4.0), box(3.0, 0.0, 4.0, 1.0)],
        crs="EPSG:4326",
    )

    result = get_max_pixel_coords(tif, roi=roi_gdf, return_gdf=False)
    assert result["max_value"] == pytest.approx(50.0)
    assert result["coordinates"] == pytest.approx((3.5, 0.5))


def test_negative_values_inside_non_rectangular_roi(tmp_path):
    arr = np.full((4, 4), -10.0, dtype=np.float32)
    arr[2, 1] = -2.0
    tif = _write_raster(tmp_path / "negative.tif", arr, nodata=None)
    triangle = Polygon([(0.5, 0.5), (3.5, 0.5), (0.5, 3.5), (0.5, 0.5)])
    roi = gpd.GeoDataFrame(geometry=[triangle], crs="EPSG:4326")

    result = get_max_pixel_coords(tif, roi=roi, return_gdf=False)
    assert result["max_value"] == pytest.approx(-2.0)
    assert result["coordinates"] == pytest.approx((1.5, 1.5))


@pytest.mark.parametrize(
    "geom, expected",
    [(Point(1.0, 3.0), 5.0), (LineString([(0.0, 2.0), (4.0, 2.0)]), 11.0)],
)
def test_roi_on_pixel_edge(tmp_path, geom, expected):
    arr = np.arange(16, dtype=np.float32).reshape(4, 4)
    tif = _write_raster(tmp_path / "edge.tif", arr)

    result = get_max_pixel_coords(tif, roi=mapping(geom), return_gdf=False)
    assert result["max_value"] == pytest.approx(expected)


def test_cross_crs_roi_and_output(tmp_path):
    arr = np.array([[1.0, 2.0], [3.0, 20.0]], dtype=np.float32)
    utm_transform = rasterio.transform.from_origin(500000.0, 4000200.0, 100.0, 100.0)
    tif = _write_raster(
        tmp_path / "utm.tif", arr, crs="EPSG:32633", transform=utm_transform
    )
    roi_wgs84 = gpd.GeoDataFrame(
        geometry=[box(500000.0, 4000000.0, 500200.0, 4000200.0)],
        crs="EPSG:32633",
    ).to_crs("EPSG:4326")

    in_utm = get_max_pixel_coords(tif, roi=roi_wgs84, dst_crs=None, return_gdf=False)
    assert in_utm["max_value"] == pytest.approx(20.0)
    assert in_utm["coordinates"] == pytest.approx((500150.0, 4000050.0))
    assert in_utm["crs"] == rasterio.crs.CRS.from_epsg(32633)

    in_wgs84 = get_max_pixel_coords(
        tif, roi=roi_wgs84, dst_crs="EPSG:4326", return_gdf=False
    )
    assert in_wgs84["max_value"] == pytest.approx(20.0)
    assert in_wgs84["crs"] == "EPSG:4326"
    assert 14.0 < in_wgs84["coordinates"][0] < 16.0
    assert 35.0 < in_wgs84["coordinates"][1] < 37.0


def test_band_idx_and_invalid_roi_validation(tmp_path):
    b1 = np.array([[10.0, 1.0], [2.0, 3.0]], dtype=np.float32)
    b2 = np.array([[1.0, 2.0], [3.0, 99.0]], dtype=np.float32)
    tif = _write_raster(tmp_path / "multiband.tif", [b1, b2])
    roi = gpd.GeoDataFrame(geometry=[box(0.0, 2.0, 2.0, 4.0)], crs="EPSG:4326")

    res = get_max_pixel_coords(tif, band_idx=np.int64(2), roi=roi, return_gdf=False)
    assert res["max_value"] == pytest.approx(99.0)
    assert res["coordinates"] == pytest.approx((1.5, 2.5))

    for bad_idx in (0, 3, True):
        with pytest.raises(IndexError):
            get_max_pixel_coords(tif, band_idx=bad_idx)

    with pytest.raises(ValueError, match="no valid geometries"):
        get_max_pixel_coords(tif, roi={"type": "FeatureCollection", "features": []})
    with pytest.raises(ValueError, match="Invalid GeoJSON ROI"):
        get_max_pixel_coords(tif, roi={})

    # An ROI that falls between pixel centers selects no pixels.
    with pytest.raises(ValueError, match="No valid pixels found in the ROI"):
        get_max_pixel_coords(tif, roi=mapping(box(0.1, 3.7, 0.2, 3.8)))
