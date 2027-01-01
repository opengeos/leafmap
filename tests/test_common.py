#!/usr/bin/env python

"""Tests for `leafmap` package."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import geopandas
import numpy as np
import pandas
import requests
from pmtiles.tile import MagicNumberNotFound

from leafmap.common import *
from leafmap.common import _read_kml, delete_shp


class TestCommon(unittest.TestCase):
    """Tests for `common` module."""

    def setUp(self):
        """Set up test fixtures, if any."""

        self.in_csv = os.path.abspath("examples/data/world_cities.csv")
        self.in_geojson = os.path.abspath("examples/data/cable_geo.geojson")
        self.in_shp = os.path.abspath("examples/data/countries.shp")
        self.in_kml = os.path.abspath("examples/data/us_states.kml")
        self.in_kmz = os.path.abspath("examples/data/us_states.kmz")
        self.in_cog = "https://github.com/opengeos/data/releases/download/raster/Libya-2023-07-01.tif"

    def tearDown(self):
        """Tear down test fixtures, if any."""

    def test_basemap_xyz_tiles(self):
        self.assertIsInstance(basemap_xyz_tiles(), dict)

    def test_csv_to_gdf(self):
        self.assertIsInstance(csv_to_gdf(self.in_csv), geopandas.GeoDataFrame)

    def test_csv_to_gdf_crs(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_csv = os.path.join(tmp_dir, "points.csv")
            with open(in_csv, "w", encoding="utf-8") as f:
                f.write("name,northing,easting\na,4500000,500000\n")
            gdf = csv_to_gdf(
                in_csv, latitude="northing", longitude="easting", crs="EPSG:3857"
            )
        self.assertEqual(gdf.crs.to_epsg(), 3857)
        self.assertEqual((gdf.geometry.x[0], gdf.geometry.y[0]), (500000, 4500000))

    def test_csv_to_geojson(self):
        self.assertIsInstance(csv_to_geojson(self.in_csv), dict)

    def test_csv_to_geojson_encoding(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_csv = os.path.join(tmp_dir, "points.csv")
            with open(in_csv, "w", encoding="latin-1") as f:
                f.write("name,latitude,longitude\nMálaga,36.72,-4.42\n")
            geojson = csv_to_geojson(in_csv, encoding="latin-1")
            gdf = csv_to_gdf(in_csv, encoding="latin-1")
        self.assertEqual(geojson["features"][0]["properties"]["name"], "Málaga")
        self.assertEqual(gdf["name"][0], "Málaga")

    def test_csv_to_gdf_utf16(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_csv = os.path.join(tmp_dir, "points.csv")
            with open(in_csv, "w", encoding="utf-16") as f:
                f.write("name,latitude,longitude\nMálaga,36.72,-4.42\n")
            gdf = csv_to_gdf(in_csv, encoding="utf-16")
        self.assertEqual(gdf["name"][0], "Málaga")

    def test_csv_to_gdf_keeps_existing_files(self):
        """A failed conversion must not delete files in the working directory."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_csv = os.path.join(tmp_dir, "points.csv")
            with open(in_csv, "w", encoding="utf-8") as f:
                f.write("name,y,x\nA,36.72,-4.42\n")
            existing = os.path.join(tmp_dir, "abc.geojson")
            with open(existing, "w", encoding="utf-8") as f:
                f.write("{}")
            with (
                patch("leafmap.common.random_string", return_value="abc"),
                patch("leafmap.common.os.getcwd", return_value=tmp_dir),
                self.assertRaises(KeyError),
            ):
                csv_to_gdf(in_csv)
            self.assertTrue(os.path.exists(existing))

    def test_csv_to_df(self):
        self.assertIsInstance(csv_to_df(self.in_csv), pandas.DataFrame)

    def test_gdf_to_geojson(self):
        self.assertIsInstance(gdf_to_geojson(csv_to_gdf(self.in_csv)), dict)

    def test_gdf_bounds_and_centroid_keep_crs(self):
        for crs in ["EPSG:4326", "EPSG:32633", None]:
            with self.subTest(crs=crs):
                gdf = geopandas.GeoDataFrame(
                    geometry=geopandas.points_from_xy([10, 30], [40, 60]), crs=crs
                )

                bounds = gdf_bounds(gdf, return_geom=True)
                self.assertEqual(bounds.crs, gdf.crs)
                self.assertEqual(bounds.total_bounds.tolist(), [10, 40, 30, 60])

                centroid = gdf_centroid(gdf, return_geom=True)
                self.assertEqual(centroid.crs, gdf.crs)
                self.assertEqual((centroid.x[0], centroid.y[0]), (20, 50))
                self.assertEqual(gdf_centroid(gdf), (20, 50))

    def test_kml_to_geojson(self):
        self.assertIsInstance(kml_to_geojson(self.in_kml), dict)

    def test_kml_reads_all_folders(self):
        square = (
            "<Polygon><outerBoundaryIs><LinearRing>"
            "<coordinates>0,0 0,1 1,1 0,0</coordinates>"
            "</LinearRing></outerBoundaryIs></Polygon>"
        )
        folders = "".join(
            f"<Folder><name>{name}</name>"
            f"<Placemark><name>{name} field</name>{square}</Placemark></Folder>"
            for name in ("North", "South")
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_kml = os.path.join(tmp_dir, "farm.kml")
            with open(in_kml, "w", encoding="utf-8") as f:
                f.write(
                    '<kml xmlns="http://www.opengis.net/kml/2.2">'
                    f"<Document>{folders}</Document></kml>"
                )
            expected = ["North field", "South field"]
            for converter in (kml_to_geojson, vector_to_geojson):
                features = converter(in_kml)["features"]
                self.assertEqual(
                    [feature["properties"]["Name"] for feature in features], expected
                )
            rows = vector_to_geojson(in_kml, rows=1)["features"]
            self.assertEqual(
                [feature["properties"]["Name"] for feature in rows], expected[:1]
            )
            sliced = _read_kml(in_kml, rows=slice(1, 2))
            self.assertEqual(list(sliced.index), [0])
            self.assertEqual(list(sliced["Name"]), expected[1:])

    def test_add_kml_reads_all_folders(self):
        from leafmap import foliumap, leafmap

        square = (
            "<Polygon><outerBoundaryIs><LinearRing>"
            "<coordinates>0,0 0,1 1,1 0,0</coordinates>"
            "</LinearRing></outerBoundaryIs></Polygon>"
        )
        folders = "".join(
            f"<Folder><name>{name}</name>"
            f"<Placemark><name>{name} field</name>{square}</Placemark></Folder>"
            for name in ("North", "South")
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_kml = os.path.join(tmp_dir, "farm.kml")
            with open(in_kml, "w", encoding="utf-8") as f:
                f.write(
                    '<kml xmlns="http://www.opengis.net/kml/2.2">'
                    f"<Document>{folders}</Document></kml>"
                )
            for module in (leafmap, foliumap):
                added = []
                with patch.object(
                    module.Map,
                    "add_gdf",
                    lambda self, gdf, *args, **kwargs: added.append(gdf),
                ):
                    module.Map().add_kml(in_kml)
                self.assertEqual(list(added[0]["Name"]), ["North field", "South field"])

    def test_kml_to_shp_rejects_mixed_geometry_types(self):
        square = (
            "<Polygon><outerBoundaryIs><LinearRing>"
            "<coordinates>0,0 0,1 1,1 0,0</coordinates>"
            "</LinearRing></outerBoundaryIs></Polygon>"
        )
        body = (
            "<Folder><name>Area</name><Placemark><name>a</name>"
            f"{square}</Placemark></Folder>"
            "<Folder><name>Spot</name><Placemark><name>p</name>"
            "<Point><coordinates>0,0</coordinates></Point>"
            "</Placemark></Folder>"
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            in_kml = os.path.join(tmp_dir, "mixed.kml")
            out_shp = os.path.join(tmp_dir, "mixed.shp")
            with open(in_kml, "w", encoding="utf-8") as f:
                f.write(
                    '<kml xmlns="http://www.opengis.net/kml/2.2">'
                    f"<Document>{body}</Document></kml>"
                )
            with self.assertRaises(ValueError):
                kml_to_shp(in_kml, out_shp)
            self.assertFalse(os.path.exists(out_shp))

    def test_shp_to_gdf(self):
        self.assertIsInstance(shp_to_gdf(self.in_shp), geopandas.GeoDataFrame)

    def test_delete_shp_keeps_other_files(self):
        keep = ["roads.csv", "roads.gpkg", "roads.old.shp", "roads2.shp"]
        for name in ("roads.shp", "roads.dbf"):
            keep.append(os.path.join("backup", name))
        with tempfile.TemporaryDirectory() as tmp_dir:
            os.mkdir(os.path.join(tmp_dir, "backup"))
            gdf = geopandas.GeoDataFrame(
                geometry=geopandas.points_from_xy([0], [0]), crs=4326
            )
            gdf.to_file(os.path.join(tmp_dir, "roads.shp"))
            for name in keep + ["roads.shp.xml", "roads.sbn"]:
                open(os.path.join(tmp_dir, name), "w").close()

            delete_shp(os.path.join(tmp_dir, "roads.shp"))
            left = [
                os.path.relpath(os.path.join(root, name), tmp_dir)
                for root, _, names in os.walk(tmp_dir)
                for name in names
            ]
        self.assertEqual(sorted(left), sorted(keep))

    def test_delete_shp_can_be_repeated_after_an_error(self):
        unlink = Path.unlink
        iterdir = Path.iterdir

        def shp_first(path):
            return iter(sorted(iterdir(path), key=lambda f: f.suffix != ".shp"))

        def locked(path, *args, **kwargs):
            if path.suffix == ".dbf":
                raise PermissionError(path)
            unlink(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp_dir:
            for ext in ("shp", "dbf", "shx"):
                open(os.path.join(tmp_dir, f"roads.{ext}"), "w").close()
            in_shp = os.path.join(tmp_dir, "roads.shp")

            with (
                patch.object(Path, "iterdir", shp_first),
                patch.object(Path, "unlink", locked),
            ):
                self.assertRaises(PermissionError, delete_shp, in_shp)
            self.assertTrue(os.path.exists(in_shp))

            delete_shp(in_shp)
            self.assertEqual(os.listdir(tmp_dir), [])

    def test_delete_shp_name_with_other_case(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            for ext in ("shp", "dbf"):
                open(os.path.join(tmp_dir, f"roads.{ext}"), "w").close()
            in_shp = os.path.join(tmp_dir, "ROADS.shp")
            left = [] if os.path.exists(in_shp) else ["roads.dbf", "roads.shp"]

            delete_shp(in_shp)
            self.assertEqual(sorted(os.listdir(tmp_dir)), left)

    def test_delete_shp_keeps_shp_with_other_case(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            for name in ("roads.SHP", "roads.shp"):
                open(os.path.join(tmp_dir, name), "w").close()
            if len(os.listdir(tmp_dir)) == 1:
                self.skipTest("The file system is not case-sensitive")

            delete_shp(os.path.join(tmp_dir, "roads.SHP"))
            self.assertEqual(os.listdir(tmp_dir), ["roads.shp"])

    def test_delete_shp_uses_the_last_extension(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            names = ("roads.shp.old.shp", "roads.shp.old.DBF", "roads.old.shp")
            for name in names:
                open(os.path.join(tmp_dir, name), "w").close()

            delete_shp(os.path.join(tmp_dir, "roads.shp.old.shp"))

            self.assertEqual(os.listdir(tmp_dir), ["roads.old.shp"])

    def test_shp_to_geojson(self):
        self.assertIsInstance(shp_to_geojson(self.in_shp), dict)

    def test_vector_to_geojson(self):
        self.assertIsInstance(vector_to_geojson(self.in_shp), dict)

    # def test_cog_bounds(self):
    #     self.assertIsInstance(cog_bounds(self.in_cog), list)
    #     self.assertEqual(len(cog_bounds(self.in_cog)), 4)

    # def test_cog_center(self):
    #     self.assertIsInstance(cog_center(self.in_cog), tuple)
    #     self.assertEqual(len(cog_center(self.in_cog)), 2)

    @patch("os.environ", {})
    @patch("requests.get")
    def test_set_proxy_successful_request(self, mock_get):
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response
        set_proxy(port=8080, ip="192.168.0.1")
        self.assertEqual(os.environ["HTTP_PROXY"], "http://192.168.0.1:8080")
        self.assertEqual(os.environ["HTTPS_PROXY"], "http://192.168.0.1:8080")
        mock_get.assert_called_once_with("https://google.com")

    def _mock_localtileserver(self):
        """Return a fake ``localtileserver`` module with a mocked TileClient."""
        fake_client = MagicMock()
        fake_client.get_tile_url.return_value = (
            "http://127.0.0.1:0/api/tiles/{z}/{x}/{y}.png"
        )
        fake_module = MagicMock()
        fake_module.TileClient.return_value = fake_client
        return fake_module, fake_client

    @patch.dict(os.environ, {}, clear=True)
    def test_get_local_tile_url_enables_jupyter_loopback(self):
        """enable_jupyter_loopback is invoked when the client supports it."""
        fake_module, fake_client = self._mock_localtileserver()
        with patch.dict("sys.modules", {"localtileserver": fake_module}):
            url = get_local_tile_url("test.tif")
        fake_client.enable_jupyter_loopback.assert_called_once()
        self.assertEqual(url, "http://127.0.0.1:0/api/tiles/{z}/{x}/{y}.png")

    @patch.dict(os.environ, {}, clear=True)
    def test_get_local_tile_url_without_loopback_support(self):
        """A client lacking enable_jupyter_loopback must not raise."""
        fake_client = MagicMock(spec=["get_tile_url"])
        fake_client.get_tile_url.return_value = "http://tile"
        fake_module = MagicMock()
        fake_module.TileClient.return_value = fake_client
        with patch.dict("sys.modules", {"localtileserver": fake_module}):
            url = get_local_tile_url("test.tif")
        self.assertFalse(hasattr(fake_client, "enable_jupyter_loopback"))
        self.assertEqual(url, "http://tile")

    @patch.dict(os.environ, {}, clear=True)
    def test_get_local_tile_url_prefix_precedence(self):
        """The prefix kwarg takes final precedence over the env var."""
        fake_module, _ = self._mock_localtileserver()
        with patch.dict("sys.modules", {"localtileserver": fake_module}):
            get_local_tile_url("test.tif", prefix="proxy/{port}")
        self.assertEqual(os.environ["LOCALTILESERVER_CLIENT_PREFIX"], "proxy/{port}")

    @patch.dict(
        os.environ, {"LOCALTILESERVER_CLIENT_PREFIX": "keep/{port}"}, clear=True
    )
    def test_get_local_tile_url_prefix_none_ignored(self):
        """prefix=None is ignored and does not overwrite an existing env var."""
        fake_module, _ = self._mock_localtileserver()
        with patch.dict("sys.modules", {"localtileserver": fake_module}):
            get_local_tile_url("test.tif", prefix=None)
        self.assertEqual(os.environ["LOCALTILESERVER_CLIENT_PREFIX"], "keep/{port}")

    # def test_pmtile_metadata_validates_pmtiles_suffix(self):
    #     with self.assertRaises(ValueError) as cm:
    #         pmtiles_metadata("/some/path/to/pmtiles.pmtiles")
    #         assert cm.exception.message != "Input file must be a .pmtiles file."
    #     with self.assertRaises(MagicNumberNotFound):
    #         pmtiles_metadata("https://mywebsite.com/some/path/to/pmtiles.pmtiles")
    #         assert cm.exception.message != "Input file must be a .pmtiles file."
    #     with self.assertRaises(MagicNumberNotFound):
    #         pmtiles_metadata(
    #             "https://mywebsite.com/some/path/to/pmtiles.pmtiles?query=param"
    #         )
    #         assert cm.exception.message != "Input file must be a .pmtiles file."

    def test_add_text_to_gif_fonts(self):
        """Tests that add_text_to_gif works with the bundled font and its fallbacks."""
        import tempfile

        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp_dir:
            in_gif = os.path.join(tmp_dir, "in.gif")
            frames = [Image.new("RGB", (50, 50), color) for color in ("red", "blue")]
            frames[0].save(in_gif, save_all=True, append_images=frames[1:])

            fonts = [{}, {"font_type": "arial.ttf"}, {"font_type": "alibaba.otf"}]
            for index, kwargs in enumerate(fonts):
                out_gif = os.path.join(tmp_dir, f"out_{index}.gif")
                add_text_to_gif(in_gif, out_gif, **kwargs)
                self.assertTrue(os.path.exists(out_gif))

    def test_color_code_dataframe_float_and_negative_ranges(self):
        """Numeric range legends support negative, floating-point, and scientific bounds."""
        df = pandas.DataFrame({"val": [-10.5, -2.5, 0.0, 5.25, 10.5, 50.0, None]})
        legend = {
            "[-10.5, 0.0]": "#0000ff",
            "(0.0, 10.5)": "#00ff00",
            " [10.5, 1e2] ": "#ff0000",
            "Nodata": "#cccccc",
        }
        result = color_code_dataframe(df, legend)
        self.assertEqual(
            result["val"].tolist(),
            [
                "#0000ff",
                "#0000ff",
                "#0000ff",
                "#00ff00",
                "#ff0000",
                "#ff0000",
                "#cccccc",
            ],
        )

    def test_color_code_dataframe_preserves_large_integer_range_bounds(self):
        df = pandas.DataFrame(
            {
                "val": [
                    9007199254740992,
                    9007199254740993,
                    9007199254740995,
                    9007199254740996,
                ]
            },
            dtype="int64",
        )
        for range_key in (
            "[9007199254740993,9007199254740995]",
            "[9007199254740993.0,9007199254740995.0]",
            "[9.007199254740993e15,9.007199254740995e15]",
        ):
            with self.subTest(range_key=range_key):
                result = color_code_dataframe(df, {range_key: "#0000ff"})
                self.assertEqual(
                    result["val"].dropna().to_dict(), {1: "#0000ff", 2: "#0000ff"}
                )

    def test_color_code_dataframe_preserves_extended_precision(self):
        if np.finfo(np.longdouble).nmant <= np.finfo(float).nmant:
            self.skipTest("NumPy longdouble has no extra precision on this platform")

        column = "2026-01-01"
        df = pandas.DataFrame(
            {
                column: [
                    np.longdouble("9007199254740993"),
                    np.longdouble("0.10000000000000001"),
                ]
            },
            dtype=object,
        )
        legend = {
            "[9007199254740992,9007199254740992]": "#0000ff",
            "[9007199254740993,9007199254740993]": "#ff0000",
            "[0.10000000000000001,0.10000000000000001]": "#00ff00",
        }
        result = color_code_dataframe(df, legend)
        self.assertEqual(result[column].tolist(), ["#ff0000", "#00ff00"])

    def test_color_code_dataframe_numpy_float_endpoints(self):
        for dtype in ("float16", "float32", "Float32", object):
            with self.subTest(dtype=dtype):
                column = "2026-01-01"
                df = pandas.DataFrame(
                    {column: pandas.Series([np.float32("0.1"), None], dtype=dtype)}
                )
                legend = {"[0.1,0.1]": "#0000ff", "Nodata": "#cccccc"}
                result = color_code_dataframe(df, legend)
                self.assertEqual(result[column].tolist(), ["#0000ff", "#cccccc"])

    def test_color_code_dataframe_integral_float_scientific_endpoint(self):
        df = pandas.DataFrame({"val": [1e23]})
        legend = {"[0,1e23)": "#0000ff", "[1e23,2e23]": "#ff0000"}
        result = color_code_dataframe(df, legend)
        self.assertEqual(result["val"].tolist(), ["#ff0000"])

    def test_color_code_dataframe_decimal_float_endpoints(self):
        """Non-dyadic float values match inclusive and exclusive decimal bounds."""
        df = pandas.DataFrame({"val": [0.1, 0.15, 0.2, 0.8]})
        legend = {
            "[0.1, 0.15]": "#0000ff",
            "(0.15, 0.2]": "#00ff00",
            "(0.2, 0.80]": "#ff0000",
        }
        result = color_code_dataframe(df, legend)
        self.assertEqual(
            result["val"].tolist(),
            ["#0000ff", "#0000ff", "#00ff00", "#ff0000"],
        )

    def test_color_code_dataframe_with_classify_legend(self):
        """Range legends returned by classify() map float/negative values to colors."""
        df = pandas.DataFrame({"ndvi": [-0.5, 0.0, 0.25, 0.8]})
        _, legend = classify(df, "ndvi", scheme="EqualInterval", k=2)
        result = color_code_dataframe(df, legend)
        expected_colors = list(legend.values())
        self.assertEqual(
            result["ndvi"].tolist(),
            [
                expected_colors[0],
                expected_colors[0],
                expected_colors[1],
                expected_colors[1],
            ],
        )

    def test_connect_points_as_line_reprojects(self):
        """Points in another CRS are converted, not just labeled with the new one."""
        points = geopandas.GeoDataFrame(
            geometry=geopandas.points_from_xy([10, 11, 12], [50, 51, 52]),
            crs="EPSG:4326",
        )
        for single_line in (True, False):
            expected = connect_points_as_line(points, single_line=single_line)
            result = connect_points_as_line(
                points.to_crs("EPSG:3857"), single_line=single_line
            )
            self.assertEqual(result.crs, "EPSG:4326")
            self.assertTrue(result.geom_equals_exact(expected, tolerance=1e-6).all())

        # Without a CRS there is nothing to convert from.
        no_crs = points.set_crs(None, allow_override=True)
        self.assertEqual(
            list(connect_points_as_line(no_crs).geometry[0].coords),
            [(10, 50), (11, 51), (12, 52)],
        )

        # Neither is there with crs=None or a plain DataFrame, even if it has a
        # column named crs.
        frame = pandas.DataFrame({"geometry": list(points.geometry), "crs": "x"})
        for result in (
            connect_points_as_line(points, crs=None),
            connect_points_as_line(frame),
        ):
            self.assertEqual(
                list(result.geometry[0].coords), [(10, 50), (11, 51), (12, 52)]
            )


if __name__ == "__main__":
    unittest.main()
