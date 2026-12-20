"""Tests for get_max_pixel_coords."""

import io
import json

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box, mapping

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


def test_uint8_all_zero_with_masked_nodata(tmp_path):
    arr = np.array([[255, 0], [0, 0]], dtype=np.uint8)
    tif = _write_raster(tmp_path / "uint8_zero.tif", arr, nodata=255)

    result = get_max_pixel_coords(tif, return_gdf=False)
    assert result["max_value"] == 0
    assert result["coordinates"] == pytest.approx((1.5, 3.5))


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


def test_projected_raster_reprojects_roi_and_output(tmp_path):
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

    # GeoJSON FeatureCollection carrying an explicit projected CRS must honor it.
    roi_3857 = gpd.GeoDataFrame(
        geometry=[box(500000.0, 4000100.0, 500100.0, 4000200.0)],
        crs="EPSG:32633",
    ).to_crs("EPSG:3857")
    projected_fc = {
        **roi_3857.__geo_interface__,
        "crs": {"type": "name", "properties": {"name": "EPSG:3857"}},
    }
    res_fc = get_max_pixel_coords(tif, roi=projected_fc, dst_crs=None, return_gdf=False)
    assert res_fc["max_value"] == pytest.approx(1.0)
    assert res_fc["coordinates"] == pytest.approx((500050.0, 4000150.0))


def test_band_idx_and_validation(tmp_path):
    b1 = np.array([[10.0, 1.0], [2.0, 3.0]], dtype=np.float32)
    b2 = np.array([[1.0, 2.0], [3.0, 99.0]], dtype=np.float32)
    tif = _write_raster(tmp_path / "multiband.tif", [b1, b2])
    roi = gpd.GeoDataFrame(geometry=[box(0.0, 2.0, 2.0, 4.0)], crs="EPSG:4326")

    for idx in (2, np.int64(2)):
        res_full = get_max_pixel_coords(tif, band_idx=idx, return_gdf=False)
        assert res_full["max_value"] == pytest.approx(99.0)
        assert res_full["coordinates"] == pytest.approx((1.5, 2.5))

        res_roi = get_max_pixel_coords(tif, band_idx=idx, roi=roi, return_gdf=False)
        assert res_roi["max_value"] == pytest.approx(99.0)
        assert res_roi["coordinates"] == pytest.approx((1.5, 2.5))

    for bad_idx in (0, 3, True):
        with pytest.raises(IndexError):
            get_max_pixel_coords(tif, band_idx=bad_idx)


def test_all_invalid_pixels_and_empty_roi_raise(tmp_path):
    tif = _write_raster(
        tmp_path / "all_nan.tif", np.full((2, 2), np.nan, dtype=np.float32)
    )
    with pytest.raises(ValueError, match="No valid pixels"):
        get_max_pixel_coords(tif)

    valid_tif = _write_raster(tmp_path / "valid.tif", np.ones((2, 2), dtype=np.float32))
    with pytest.raises(ValueError, match="no valid geometries"):
        get_max_pixel_coords(
            valid_tif, roi={"type": "FeatureCollection", "features": []}
        )
    with pytest.raises(ValueError, match="no valid geometries"):
        get_max_pixel_coords(valid_tif, roi=gpd.GeoDataFrame())
    with pytest.raises(ValueError, match="Invalid GeoJSON ROI"):
        get_max_pixel_coords(valid_tif, roi={})


def test_unreferenced_raster_keeps_native_coords(tmp_path):
    arr = np.array([[1.0, 5.0], [2.0, 3.0]], dtype=np.float32)
    tif = _write_raster(tmp_path / "nocrs.tif", arr, crs=None)

    gdf = get_max_pixel_coords(tif)
    assert gdf.crs is None
    assert gdf["max_value"].iloc[0] == pytest.approx(5.0)
    assert (gdf["x"].iloc[0], gdf["y"].iloc[0]) == pytest.approx((1.5, 3.5))

    for bad_out in ("nocrs.geojson", "nocrs.geojsonl", "nocrs.geojsons"):
        with pytest.raises(ValueError, match="without a CRS"):
            get_max_pixel_coords(tif, output=str(tmp_path / bad_out))
    with pytest.raises(ValueError, match="without a CRS"):
        get_max_pixel_coords(
            tif, output=str(tmp_path / "nocrs_seq.dat"), driver="GeoJSONSeq"
        )

    gpkg_out = tmp_path / "nocrs.gpkg"
    get_max_pixel_coords(tif, output=str(gpkg_out))
    reloaded = gpd.read_file(gpkg_out)
    assert reloaded.crs is None
    assert reloaded["max_value"].iloc[0] == pytest.approx(5.0)

    # A georeferenced ROI (including implicit-WGS84 GeoJSON) on a CRS-less raster
    # must raise rather than guess alignment, whereas an explicit CRS-less ROI
    # evaluates in native coordinates.
    with pytest.raises(ValueError, match="has no CRS"):
        get_max_pixel_coords(
            tif,
            roi=gpd.GeoDataFrame(geometry=[box(0.0, 2.0, 2.0, 4.0)], crs="EPSG:4326"),
        )
    with pytest.raises(ValueError, match="has no CRS"):
        get_max_pixel_coords(
            tif,
            roi={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": mapping(Point(1.5, 3.5)),
                        "properties": {},
                    }
                ],
            },
        )
    native_roi = gpd.GeoDataFrame(geometry=[box(0.0, 2.0, 1.0, 4.0)], crs=None)
    res_native = get_max_pixel_coords(tif, roi=native_roi, return_gdf=False)
    assert res_native["max_value"] == pytest.approx(2.0)


def test_roi_grid_aligned_points_retained(tmp_path):
    arr = np.arange(16, dtype=np.float32).reshape(4, 4)
    tif = _write_raster(tmp_path / "points.tif", arr)

    multi_pts = gpd.GeoSeries([Point(1.0, 3.0), Point(3.0, 1.0)], crs="EPSG:4326")
    res_multi = get_max_pixel_coords(tif, roi=multi_pts, return_gdf=False)
    assert res_multi["max_value"] == pytest.approx(15.0)
    assert res_multi["coordinates"] == pytest.approx((3.5, 0.5))

    single_pt = gpd.GeoSeries([Point(3.0, 1.0)], crs="EPSG:4326")
    res_single = get_max_pixel_coords(tif, roi=single_pt, return_gdf=False)
    assert res_single["max_value"] == pytest.approx(15.0)
    assert res_single["coordinates"] == pytest.approx((3.5, 0.5))

    # Fractional grid step: crop-window floating-point origin must not shift Point(0.4, 0.7).
    arr10 = np.arange(100, dtype=np.float32).reshape(10, 10)
    tr10 = rasterio.transform.from_origin(0.0, 1.0, 0.1, 0.1)
    tif10 = _write_raster(tmp_path / "grid10.tif", arr10, transform=tr10)
    p1 = Point(0.4, 0.7)
    p2 = Point(0.05, 0.95)
    res_p1 = get_max_pixel_coords(
        tif10, roi=gpd.GeoSeries([p1], crs="EPSG:4326"), return_gdf=False
    )
    res_both = get_max_pixel_coords(
        tif10, roi=gpd.GeoSeries([p1, p2], crs="EPSG:4326"), return_gdf=False
    )
    assert res_p1["max_value"] == pytest.approx(34.0)
    assert res_both["max_value"] == pytest.approx(34.0)
    assert res_p1["coordinates"] == pytest.approx(res_both["coordinates"])

    # Round-trip of returned max point on fractional grid must hit the same pixel.
    arr2 = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    tif2 = _write_raster(tmp_path / "grid2.tif", arr2, transform=tr10)
    max_gdf = get_max_pixel_coords(tif2)
    assert max_gdf["max_value"].iloc[0] == pytest.approx(4.0)
    roundtrip = get_max_pixel_coords(tif2, roi=max_gdf, return_gdf=False)
    assert roundtrip["max_value"] == pytest.approx(4.0)

    # Large nonzero projected origin with fine resolution must also round-trip.
    utm_fine = rasterio.transform.from_origin(500000.0, 4000200.0, 0.3, 0.3)
    tif_utm = _write_raster(
        tmp_path / "utm_fine.tif", arr2, crs="EPSG:32633", transform=utm_fine
    )
    utm_max_gdf = get_max_pixel_coords(tif_utm)
    assert utm_max_gdf["max_value"].iloc[0] == pytest.approx(4.0)
    utm_rt = get_max_pixel_coords(tif_utm, roi=utm_max_gdf, return_gdf=False)
    assert utm_rt["max_value"] == pytest.approx(4.0)

    # Line rasterization must be independent of unrelated ROI features.
    line = LineString([(0.4, 0.9), (0.4, 0.1)])
    unrelated = box(10.0, 10.0, 11.0, 11.0)
    res_line = get_max_pixel_coords(
        tif10, roi=gpd.GeoSeries([line], crs="EPSG:4326"), return_gdf=False
    )
    res_line_plus = get_max_pixel_coords(
        tif10,
        roi=gpd.GeoSeries([line, unrelated], crs="EPSG:4326"),
        return_gdf=False,
    )
    assert res_line["max_value"] == pytest.approx(94.0)
    assert res_line_plus["max_value"] == pytest.approx(94.0)
    assert res_line["coordinates"] == pytest.approx(res_line_plus["coordinates"])

    # Diagonal line across a 1024-pixel tile boundary must not skip boundary pixels.
    arr_big = np.ones((2048, 2048), dtype=np.uint8)
    arr_big[1023, 1024] = 99
    tr_big = rasterio.transform.from_origin(0.0, 2048.0, 1.0, 1.0)
    tif_big = _write_raster(tmp_path / "diag2048.tif", arr_big, transform=tr_big)
    diag = LineString([(0.0, 2047.2), (2046.0, 2.2)])
    res_diag = get_max_pixel_coords(
        tif_big, roi=gpd.GeoSeries([diag], crs="EPSG:4326"), return_gdf=False
    )
    assert res_diag["max_value"] == 99


def test_roi_ignores_unprojectable_distant_feature(tmp_path):
    arr = np.array([[1.0, 2.0], [3.0, 20.0]], dtype=np.float32)
    utm_transform = rasterio.transform.from_origin(500000.0, 4000200.0, 100.0, 100.0)
    tif = _write_raster(
        tmp_path / "utm_unproj.tif", arr, crs="EPSG:32633", transform=utm_transform
    )
    overlapping = (
        gpd.GeoSeries([box(500000.0, 4000000.0, 500200.0, 4000200.0)], crs="EPSG:32633")
        .to_crs("EPSG:4326")
        .iloc[0]
    )
    distant = box(103.5, -0.5, 104.5, 0.5)

    roi_multi_feature = gpd.GeoDataFrame(
        geometry=[overlapping, distant], crs="EPSG:4326"
    )
    res = get_max_pixel_coords(
        tif, roi=roi_multi_feature, dst_crs=None, return_gdf=False
    )
    assert res["max_value"] == pytest.approx(20.0)
    assert res["coordinates"] == pytest.approx((500150.0, 4000050.0))

    roi_multipolygon = gpd.GeoDataFrame(
        geometry=[MultiPolygon([overlapping, distant])], crs="EPSG:4326"
    )
    res_mp = get_max_pixel_coords(
        tif, roi=roi_multipolygon, dst_crs=None, return_gdf=False
    )
    assert res_mp["max_value"] == pytest.approx(20.0)
    assert res_mp["coordinates"] == pytest.approx((500150.0, 4000050.0))

    # Distant polygon across projection discontinuity must not wrap onto the raster.
    top_left_only = (
        gpd.GeoSeries([box(500000.0, 4000100.0, 500100.0, 4000200.0)], crs="EPSG:32633")
        .to_crs("EPSG:4326")
        .iloc[0]
    )
    antipodal = box(-166.0, -1.0, -164.0, 1.0)
    roi_discont = gpd.GeoDataFrame(geometry=[top_left_only, antipodal], crs="EPSG:4326")
    res_discont = get_max_pixel_coords(
        tif, roi=roi_discont, dst_crs=None, return_gdf=False
    )
    assert res_discont["max_value"] == pytest.approx(1.0)

    # Same antipodal wraparound guard must also work when ROI is in a projected CRS.
    res_discont_3857 = get_max_pixel_coords(
        tif, roi=roi_discont.to_crs("EPSG:3857"), dst_crs=None, return_gdf=False
    )
    assert res_discont_3857["max_value"] == pytest.approx(1.0)

    # Enclosing polygon whose 4 vertices all project to infinity on an orthographic
    # raster centered at (0, 0) must still clip and include the raster.
    ortho_crs = rasterio.crs.CRS.from_proj4("+proj=ortho +lat_0=0 +lon_0=0 +R=6371000")
    small_ortho_tr = rasterio.transform.from_origin(-10000.0, 10000.0, 10000.0, 10000.0)
    small_ortho_tif = _write_raster(
        tmp_path / "small_ortho.tif", arr, crs=ortho_crs, transform=small_ortho_tr
    )
    wide_enclosing = gpd.GeoDataFrame(
        geometry=[box(-100.0, -10.0, 100.0, 10.0)], crs="EPSG:4326"
    )
    res_wide = get_max_pixel_coords(
        small_ortho_tif, roi=wide_enclosing, dst_crs=None, return_gdf=False
    )
    assert res_wide["max_value"] == pytest.approx(20.0)

    # Geostationary raster where perimeter includes off-disk corners must not reject
    # a valid interior point via incomplete transform_bounds.
    geos_crs = rasterio.crs.CRS.from_proj4("+proj=geos +h=35785831 +lon_0=-75 +sweep=x")
    geos_tr = rasterio.transform.from_origin(
        -5500000.0, 5500000.0, 5000000.0, 5500000.0
    )
    geos_tif = _write_raster(
        tmp_path / "geos.tif", arr, crs=geos_crs, transform=geos_tr
    )
    geos_pt = gpd.GeoSeries([Point(-76.0, 1.0)], crs="EPSG:4326")
    res_geos = get_max_pixel_coords(
        geos_tif, roi=geos_pt, dst_crs=None, return_gdf=False
    )
    assert res_geos["max_value"] == pytest.approx(2.0)

    # Enclosing WGS84 polygon over geostationary raster must cover all 4 pixel centers.
    res_geos_poly = get_max_pixel_coords(
        geos_tif,
        roi=gpd.GeoSeries([box(-180.0, -80.0, 10.0, 80.0)], crs="EPSG:4326"),
        dst_crs=None,
        return_gdf=False,
    )
    assert res_geos_poly["max_value"] == pytest.approx(20.0)

    # Partially projectable polygon extending past an orthographic hemisphere limb.
    ortho_tr = rasterio.transform.from_origin(6300000.0, 100000.0, 20000.0, 20000.0)
    ortho_tif = _write_raster(
        tmp_path / "ortho.tif", arr, crs=ortho_crs, transform=ortho_tr
    )
    spanning = gpd.GeoDataFrame(geometry=[box(80.0, -2.0, 100.0, 2.0)], crs="EPSG:4326")
    res_ortho = get_max_pixel_coords(
        ortho_tif, roi=spanning, dst_crs=None, return_gdf=False
    )
    assert res_ortho["max_value"] == pytest.approx(20.0)

    # Exporting a custom projected CRS to GeoJSON reprojects to WGS84 cleanly.
    ortho_geojson = tmp_path / "ortho_max.geojson"
    get_max_pixel_coords(ortho_tif, dst_crs=None, output=str(ortho_geojson))
    reloaded_ortho = gpd.read_file(ortho_geojson)
    assert reloaded_ortho.crs == "EPSG:4326"
    assert 80.0 < reloaded_ortho.geometry.iloc[0].x < 90.0

    # Full-disk orthographic raster where transform_bounds is nonfinite must skip
    # unprojectable distant points rather than failing valid overlapping points.
    full_disk_tr = rasterio.transform.from_origin(
        -6400000.0, 6400000.0, 6400000.0, 6400000.0
    )
    full_disk_tif = _write_raster(
        tmp_path / "fulldisk.tif", arr, crs=ortho_crs, transform=full_disk_tr
    )
    pts_ortho = gpd.GeoSeries([Point(1.0, 1.0), Point(130.0, 1.0)], crs="EPSG:4326")
    res_fd = get_max_pixel_coords(
        full_disk_tif, roi=pts_ortho, dst_crs=None, return_gdf=False
    )
    assert res_fd["max_value"] == pytest.approx(2.0)

    polys_ortho = gpd.GeoSeries(
        [box(0.0, 0.0, 45.0, 45.0), box(130.0, -1.0, 132.0, 1.0)], crs="EPSG:4326"
    )
    res_fd_poly = get_max_pixel_coords(
        full_disk_tif, roi=polys_ortho, dst_crs=None, return_gdf=False
    )
    assert res_fd_poly["max_value"] == pytest.approx(2.0)

    # Full-disk orthographic raster with an enclosing polygon whose 4 vertices all
    # project to infinity must still cover all 4 pixel centers.
    res_fd_enclosing = get_max_pixel_coords(
        full_disk_tif,
        roi=gpd.GeoSeries([box(-100.0, -80.0, 100.0, 80.0)], crs="EPSG:4326"),
        dst_crs=None,
        return_gdf=False,
    )
    assert res_fd_enclosing["max_value"] == pytest.approx(20.0)

    # Off-disk pixel (beyond orthographic Earth limb) must reject GeoJSON export.
    off_disk_arr = np.array([[100.0, 1.0], [1.0, 1.0]], dtype=np.float32)
    off_disk_tr = rasterio.transform.from_origin(
        -9000000.0, 9000000.0, 2000000.0, 2000000.0
    )
    off_disk_tif = _write_raster(
        tmp_path / "offdisk.tif", off_disk_arr, crs=ortho_crs, transform=off_disk_tr
    )
    with pytest.raises(ValueError, match="cannot be transformed to WGS84"):
        get_max_pixel_coords(
            off_disk_tif, dst_crs=None, output=str(tmp_path / "offdisk.geojson")
        )


def test_roi_geojson_property_named_geometry_does_not_override(tmp_path):
    arr = np.array(
        [
            [10.0, 1.0, 2.0, 3.0],
            [4.0, 5.0, 6.0, 7.0],
            [8.0, 9.0, 11.0, 12.0],
            [13.0, 14.0, 15.0, 50.0],
        ],
        dtype=np.float32,
    )
    tif = _write_raster(tmp_path / "prop_geom.tif", arr)
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": mapping(box(0.0, 3.0, 1.0, 4.0)),
                "properties": {"name": "first"},
            },
            {
                "type": "Feature",
                "geometry": mapping(box(3.0, 0.0, 4.0, 1.0)),
                "properties": {"geometry": None},
            },
        ],
    }

    res = get_max_pixel_coords(tif, roi=fc, return_gdf=False)
    assert res["max_value"] == pytest.approx(50.0)
    assert res["coordinates"] == pytest.approx((3.5, 0.5))


def test_complex_and_uint64_export_and_nan_masking(tmp_path):
    complex_arr = np.array(
        [[0.0 + 0.0j, np.nan + 0.0j], [1.0 + 2.0j, 2.0 + 1.0j]],
        dtype=np.complex64,
    )
    complex_tif = _write_raster(tmp_path / "complex.tif", complex_arr, nodata=0.0)
    complex_out = tmp_path / "complex_max.geojson"

    gdf_complex = get_max_pixel_coords(complex_tif, output=str(complex_out))
    assert gdf_complex["max_value"].iloc[0] == complex(2.0, 1.0)
    assert (gdf_complex["x"].iloc[0], gdf_complex["y"].iloc[0]) == pytest.approx(
        (1.5, 2.5)
    )
    assert complex_out.exists()
    reloaded_complex = gpd.read_file(complex_out)
    assert reloaded_complex["max_value"].iloc[0] == str(complex(2.0, 1.0))

    big_val = 2**63 + 7
    uint64_arr = np.array([[1, 2], [3, big_val]], dtype=np.uint64)
    uint64_tif = _write_raster(tmp_path / "uint64.tif", uint64_arr)
    uint64_out = tmp_path / "uint64_max.geojson"

    gdf_u64 = get_max_pixel_coords(uint64_tif, output=str(uint64_out))
    assert gdf_u64["max_value"].iloc[0] == big_val
    assert uint64_out.exists()
    reloaded_u64 = gpd.read_file(uint64_out)
    assert reloaded_u64["max_value"].iloc[0] == str(big_val)

    inf_arr = np.array([[1.0, np.inf], [2.0, 3.0]], dtype=np.float32)
    inf_tif = _write_raster(tmp_path / "inf.tif", inf_arr)
    inf_out = tmp_path / "inf_max.geojson"

    gdf_inf = get_max_pixel_coords(inf_tif, output=str(inf_out))
    assert np.isinf(gdf_inf["max_value"].iloc[0])
    reloaded_inf = gpd.read_file(inf_out)
    assert reloaded_inf["max_value"].iloc[0] == "inf"

    for extreme_name, extreme_val in [
        ("huge", 1e32),
        ("tiny", 1e-20),
        ("small_prec", 1.2345e-12),
        ("long_tail", 1.0000001e-9),
    ]:
        ext_tif = _write_raster(
            tmp_path / f"{extreme_name}.tif",
            np.array([[0.0, extreme_val], [0.0, 0.0]], dtype=np.float64),
        )
        shp_out = tmp_path / f"{extreme_name}.shp"
        gdf_ext = get_max_pixel_coords(ext_tif, output=str(shp_out))
        assert gdf_ext["max_value"].iloc[0] == pytest.approx(
            extreme_val, rel=1e-12, abs=0
        )
        reloaded_ext = gpd.read_file(shp_out)
        assert float(reloaded_ext["max_value"].iloc[0]) == pytest.approx(
            extreme_val, rel=1e-12, abs=0
        )

    # Ordinary float32 maxima stay numeric in Shapefile exports.
    f32_tif = _write_raster(
        tmp_path / "f32_normal.tif",
        np.array([[0.0, 0.1], [0.0, 0.0]], dtype=np.float32),
    )
    f32_shp = tmp_path / "f32_normal.shp"
    get_max_pixel_coords(f32_tif, output=str(f32_shp))
    reloaded_f32 = gpd.read_file(f32_shp)
    assert np.issubdtype(reloaded_f32["max_value"].dtype, np.floating)
    assert reloaded_f32["max_value"].iloc[0] == pytest.approx(0.1, rel=1e-6)

    # Extensionless output defaults to Shapefile in GeoPandas.
    tiny_tif = _write_raster(
        tmp_path / "tiny30.tif",
        np.array([[0.0, 1e-30], [0.0, 0.0]], dtype=np.float64),
    )
    no_ext_out = tmp_path / "tiny30_out"
    get_max_pixel_coords(tiny_tif, output=str(no_ext_out))
    reloaded_no_ext = gpd.read_file(no_ext_out)
    assert float(reloaded_no_ext["max_value"].iloc[0]) == pytest.approx(
        1e-30, rel=1e-6, abs=0
    )

    # Large signed int (> 2**53) loses precision if written as Shapefile float.
    big_i64 = 2**62 + 1
    i64_tif = _write_raster(
        tmp_path / "big_i64.tif", np.array([[1, big_i64], [2, 3]], dtype=np.int64)
    )
    i64_shp = tmp_path / "big_i64.shp"
    gdf_i64 = get_max_pixel_coords(i64_tif, output=str(i64_shp))
    assert gdf_i64["max_value"].iloc[0] == big_i64
    reloaded_i64 = gpd.read_file(i64_shp)
    assert int(reloaded_i64["max_value"].iloc[0]) == big_i64

    # .shp.zip also resolves to ESRI Shapefile and must preserve tiny floats.
    tiny25_tif = _write_raster(
        tmp_path / "tiny25.tif",
        np.array([[0.0, 1e-25], [0.0, 0.0]], dtype=np.float64),
    )
    shp_zip = tmp_path / "tiny25.shp.zip"
    get_max_pixel_coords(tiny25_tif, output=str(shp_zip))
    reloaded_zip = gpd.read_file(shp_zip)
    assert float(reloaded_zip["max_value"].iloc[0]) == pytest.approx(
        1e-25, rel=1e-6, abs=0
    )

    # File-like output streams with an explicit driver must continue working.
    buf = io.BytesIO()
    get_max_pixel_coords(inf_tif, output=buf, driver="GeoJSON")
    parsed = json.loads(buf.getvalue().decode("utf-8"))
    assert parsed["features"][0]["properties"]["max_value"] == "inf"


def test_cross_crs_roi_reprojection_and_datum_roundtrip(tmp_path):
    # Valid enclosing WGS84 ROI must not be clipped before projection.
    arr400 = np.ones((400, 400), dtype=np.float32)
    arr400[399, 200] = 999.0
    tr400 = rasterio.transform.from_origin(300000.0, 6000000.0, 1000.0, 1000.0)
    tif400 = _write_raster(
        tmp_path / "utm400.tif", arr400, crs="EPSG:32633", transform=tr400
    )
    enclosing_roi = gpd.GeoDataFrame(
        geometry=[box(11.5, 50.0, 18.5, 55.0)], crs="EPSG:4326"
    )
    res400 = get_max_pixel_coords(
        tif400, roi=enclosing_roi, dst_crs=None, return_gdf=False
    )
    assert res400["max_value"] == pytest.approx(999.0)

    # Wide WGS84 ROI whose outer vertices project to infinity must preserve curved
    # southern boundary and still include [399, 200].
    wide_utm_roi = gpd.GeoDataFrame(
        geometry=[box(-75.0, 0.0, 105.0, 56.0)], crs="EPSG:4326"
    )
    res400_wide = get_max_pixel_coords(
        tif400, roi=wide_utm_roi, dst_crs=None, return_gdf=False
    )
    assert res400_wide["max_value"] == pytest.approx(999.0)

    # Finite but wide WGS84 ROI with curved projected boundary must also retain [399, 200].
    curved_utm_roi = gpd.GeoDataFrame(
        geometry=[box(0.0, 50.0, 30.0, 56.0)], crs="EPSG:4326"
    )
    res400_curved = get_max_pixel_coords(
        tif400, roi=curved_utm_roi, dst_crs=None, return_gdf=False
    )
    assert res400_curved["max_value"] == pytest.approx(999.0)

    # Cross-CRS LineString with floating-point round-trip drift must not be rejected.
    arr_line_wm = np.zeros((20, 20), dtype=np.float32)
    tr_line_wm = rasterio.transform.from_origin(0.0, 200000.0, 10000.0, 10000.0)
    # Latitude 1.0 deg in EPSG:3857 is y ~ 111325 m -> row 8, cols 2..16.
    arr_line_wm[8, 10] = 55.0
    tif_line_wm = _write_raster(
        tmp_path / "line_wm.tif", arr_line_wm, crs="EPSG:3857", transform=tr_line_wm
    )
    wgs_line = gpd.GeoSeries([LineString([(0.2, 1.0), (1.5, 1.0)])], crs="EPSG:4326")
    res_wgs_line = get_max_pixel_coords(
        tif_line_wm, roi=wgs_line, dst_crs=None, return_gdf=False
    )
    assert res_wgs_line["max_value"] == pytest.approx(55.0)

    # Returned point near nonlinear projection edge must round-trip without overlap error.
    arr300 = np.ones((300, 300), dtype=np.float32)
    arr300[0, 100] = 777.0
    tr300 = rasterio.transform.from_origin(400000.0, 4500000.0, 1000.0, 1000.0)
    tif300 = _write_raster(
        tmp_path / "utm300.tif", arr300, crs="EPSG:32633", transform=tr300
    )
    pt_gdf = get_max_pixel_coords(tif300)
    assert pt_gdf["max_value"].iloc[0] == pytest.approx(777.0)
    rt300 = get_max_pixel_coords(tif300, roi=pt_gdf, return_gdf=False)
    assert rt300["max_value"] == pytest.approx(777.0)

    # Datum shift round-trip (EPSG:28992 <-> EPSG:4326) at 1m resolution hits same pixel.
    arr_rd = np.array([[1.0, 2.0], [3.0, 9.0]], dtype=np.float32)
    tr_rd = rasterio.transform.from_origin(150000.0, 470000.0, 1.0, 1.0)
    tif_rd = _write_raster(
        tmp_path / "rd.tif", arr_rd, crs="EPSG:28992", transform=tr_rd
    )
    rd_gdf = get_max_pixel_coords(tif_rd)
    assert rd_gdf["max_value"].iloc[0] == pytest.approx(9.0)
    rd_rt = get_max_pixel_coords(tif_rd, roi=rd_gdf, return_gdf=False)
    assert rd_rt["max_value"] == pytest.approx(9.0)

    # Near-boundary point in EPSG:3857 supplied as WGS84 must stay in column 0.
    arr_wm = np.array([[5.0, 6.0], [7.0, 8.0]], dtype=np.float32)
    tr_wm = rasterio.transform.from_origin(0.0, 20000.0, 10000.0, 10000.0)
    tif_wm = _write_raster(
        tmp_path / "wm.tif", arr_wm, crs="EPSG:3857", transform=tr_wm
    )
    near_edge_wgs84 = gpd.GeoSeries([Point(9999.5, 15000.0)], crs="EPSG:3857").to_crs(
        "EPSG:4326"
    )
    res_near = get_max_pixel_coords(
        tif_wm, roi=near_edge_wgs84, dst_crs=None, return_gdf=False
    )
    assert res_near["max_value"] == pytest.approx(5.0)

    # Touching-only polygon outside raster must not become a line/point and select column 0.
    touching = gpd.GeoDataFrame(geometry=[box(-0.1, 0.0, 0.0, 0.1)], crs="EPSG:4326")
    with pytest.raises(ValueError, match="No valid pixels"):
        get_max_pixel_coords(tif_wm, roi=touching, return_gdf=False)

    # Global EPSG:4326 raster with a local projected UTM ROI must not be rejected.
    global_arr = np.zeros((180, 360), dtype=np.float32)
    # Pixel (row=54, col=181) has center (lon=1.5, lat=35.5) in EPSG:32631.
    global_arr[54, 181] = 88.0
    global_tr = rasterio.transform.from_origin(-180.0, 90.0, 1.0, 1.0)
    global_tif = _write_raster(
        tmp_path / "global.tif", global_arr, crs="EPSG:4326", transform=global_tr
    )
    utm31_roi = gpd.GeoDataFrame(
        geometry=[box(250000.0, 3900000.0, 400000.0, 4100000.0)], crs="EPSG:32631"
    )
    res_global = get_max_pixel_coords(global_tif, roi=utm31_roi, return_gdf=False)
    assert res_global["max_value"] == pytest.approx(88.0)
    assert res_global["coordinates"] == pytest.approx((1.5, 35.5))

    # Antimeridian-crossing UTM 60N polygon on global EPSG:4326 raster must not
    # wrap across Greenwich and pick a higher pixel at (0.5, 0.5).
    anti_arr = np.zeros((180, 360), dtype=np.float32)
    anti_arr[89, 180] = 500.0  # (lon=0.5, lat=0.5) - outside ROI!
    anti_arr[89, 359] = 42.0  # (lon=179.5, lat=0.5) - inside ROI!
    anti_tif = _write_raster(
        tmp_path / "global_anti.tif", anti_arr, crs="EPSG:4326", transform=global_tr
    )
    utm60_roi = gpd.GeoDataFrame(
        geometry=[box(700000.0, 0.0, 950000.0, 200000.0)], crs="EPSG:32660"
    )
    res_anti = get_max_pixel_coords(anti_tif, roi=utm60_roi, return_gdf=False)
    assert res_anti["max_value"] == pytest.approx(42.0)
    assert res_anti["coordinates"] == pytest.approx((179.5, 0.5))

    # Antimeridian-crossing LineString (2D and 3D) in UTM 60N must split cleanly
    # at +/-180 on both global EPSG:4326 and global EPSG:3857 rasters.
    utm60_line = gpd.GeoSeries(
        [LineString([(700000.0, 55000.0), (950000.0, 55000.0)])], crs="EPSG:32660"
    )
    res_anti_line = get_max_pixel_coords(anti_tif, roi=utm60_line, return_gdf=False)
    assert res_anti_line["max_value"] == pytest.approx(42.0)
    assert res_anti_line["coordinates"] == pytest.approx((179.5, 0.5))

    utm60_line_3d = gpd.GeoSeries(
        [LineString([(700000.0, 55000.0, 5.0), (950000.0, 55000.0, 5.0)])],
        crs="EPSG:32660",
    )
    res_anti_line_3d = get_max_pixel_coords(
        anti_tif, roi=utm60_line_3d, return_gdf=False
    )
    assert res_anti_line_3d["max_value"] == pytest.approx(42.0)

    half_m = 20037508.342789244
    wm_anti_arr = np.zeros((20, 360), dtype=np.float32)
    wm_anti_tr = rasterio.transform.from_origin(
        -half_m, 1000000.0, (2.0 * half_m) / 360.0, 100000.0
    )
    wm_anti_arr[9, 180] = 500.0  # Greenwich (outside ROI)
    wm_anti_arr[9, 359] = 42.0  # Near +180 (inside ROI)
    wm_anti_tif = _write_raster(
        tmp_path / "wm_anti.tif", wm_anti_arr, crs="EPSG:3857", transform=wm_anti_tr
    )
    res_wm_line = get_max_pixel_coords(
        wm_anti_tif, roi=utm60_line, dst_crs=None, return_gdf=False
    )
    assert res_wm_line["max_value"] == pytest.approx(42.0)

    # Nonzero central meridian cylindrical projection (+proj=eqc +lon_0=90) must
    # split lines across its seam at lon=-90 instead of wrapping across lon=+90.
    eqc90_crs = rasterio.crs.CRS.from_proj4("+proj=eqc +lon_0=90")
    eqc90_arr = np.zeros((20, 360), dtype=np.float32)
    eqc90_tr = rasterio.transform.from_origin(
        -half_m, 1000000.0, (2.0 * half_m) / 360.0, 100000.0
    )
    eqc90_arr[9, 180] = 100.0  # lon=+90.5 (outside ROI)
    eqc90_arr[9, 0] = 42.0  # lon=-89.5 (inside ROI)
    eqc90_tif = _write_raster(
        tmp_path / "eqc90.tif", eqc90_arr, crs=eqc90_crs, transform=eqc90_tr
    )
    eqc90_line = gpd.GeoSeries(
        [LineString([(-91.0, 0.5), (-89.0, 0.5)])], crs="EPSG:4326"
    )
    res_eqc90 = get_max_pixel_coords(
        eqc90_tif, roi=eqc90_line, dst_crs=None, return_gdf=False
    )
    assert res_eqc90["max_value"] == pytest.approx(42.0)

    # Reprojected upper-left corner point must not be dropped before snapping.
    arr_ul = np.array([[11.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    tr_ul = rasterio.transform.from_origin(500000.0, 4000200.0, 100.0, 100.0)
    tif_ul = _write_raster(
        tmp_path / "utm_ul.tif", arr_ul, crs="EPSG:32633", transform=tr_ul
    )
    ul_wgs84 = gpd.GeoSeries([Point(500000.0, 4000200.0)], crs="EPSG:32633").to_crs(
        "EPSG:4326"
    )
    res_ul = get_max_pixel_coords(tif_ul, roi=ul_wgs84, dst_crs=None, return_gdf=False)
    assert res_ul["max_value"] == pytest.approx(11.0)

    # Slanted WGS84 polygon in Web Mercator (curved edges + self-intersecting sliver)
    # must neither be rejected nor raise TopologyException.
    arr_merc = np.zeros((160, 30), dtype=np.float32)
    tr_merc = rasterio.transform.from_origin(0.0, 20000000.0, 100000.0, 100000.0)
    # Pixel (row=115, col=0) is near (0.449E, 60.225N).
    arr_merc[115, 0] = 77.0
    tif_merc = _write_raster(
        tmp_path / "merc_slanted.tif", arr_merc, crs="EPSG:3857", transform=tr_merc
    )
    slanted = Polygon([(0.0, 60.0), (20.0, 80.0), (21.0, 80.0), (1.0, 60.0)])
    res_slanted = get_max_pixel_coords(
        tif_merc,
        roi=gpd.GeoSeries([slanted], crs="EPSG:4326"),
        dst_crs=None,
        return_gdf=False,
    )
    assert res_slanted["max_value"] == pytest.approx(77.0)

    self_xing = Polygon(
        [(0.0, 40.0), (1.0, 41.0), (2.0, 42.0), (2.002, 42.0), (0.002, 40.0)]
    )
    res_combo = get_max_pixel_coords(
        tif_merc,
        roi=gpd.GeoSeries([slanted, self_xing], crs="EPSG:4326"),
        dst_crs=None,
        return_gdf=False,
    )
    assert res_combo["max_value"] == pytest.approx(77.0)
