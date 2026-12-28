"""Regression tests for bugs fixed during a codebase review.

These tests run offline: they only exercise local logic, never the network.
"""

import math
import os
import tempfile
import unittest
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point, Polygon

from leafmap import colormaps, common


class TestCommonFixes(unittest.TestCase):
    """Tests for fixes in leafmap.common."""

    def test_zoom_level_resolution_uses_radians(self):
        """Resolution must use the cosine of the latitude in radians."""
        res = common.zoom_level_resolution(10, latitude=40)
        expected = 156543.04 * math.cos(math.radians(40)) / 2**10
        self.assertAlmostEqual(res, expected, places=6)

    def test_points_from_xy_with_z_column(self):
        """The z argument is a column name, not a value."""
        df = pd.DataFrame({"x": [0.0, 1.0], "y": [0.0, 1.0], "elev": [5.0, 6.0]})
        gdf = common.points_from_xy(df, x="x", y="y", z="elev")
        self.assertTrue(gdf.geometry.has_z.all())
        self.assertEqual(gdf.geometry.iloc[1].z, 6.0)

    def test_geojson_to_df_preserves_geometry_properties(self):
        data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"geometry_source": "survey"},
                    "geometry": {"type": "Point", "coordinates": [77, 28]},
                },
                {
                    "type": "Feature",
                    "properties": {"geometry_source": "unknown"},
                    "geometry": None,
                },
            ],
        }
        df = common.geojson_to_df(data)
        self.assertEqual(list(df.columns), ["type", "geometry_source"])
        self.assertEqual(df["geometry_source"].tolist(), ["survey", "unknown"])

        full = common.geojson_to_df(data, drop_geometry=False)
        self.assertEqual(full.loc[0, "geometry.coordinates"], [77, 28])

    def test_geojson_to_df_removes_only_leading_properties_prefix(self):
        key = "geometry_source.properties.name"
        data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {key: "survey", "geometry_source.name": "map"},
                    "geometry": None,
                }
            ],
        }
        df = common.geojson_to_df(data)
        self.assertEqual(df.loc[0, key], "survey")
        self.assertEqual(df.loc[0, "geometry_source.name"], "map")

    def test_geom_type_on_filtered_gdf(self):
        """Geometry type lookup must not depend on index label 0."""
        gdf = gpd.GeoDataFrame(
            {"a": [1, 2]}, geometry=[Point(0, 0), Point(1, 1)], crs="EPSG:4326"
        )
        filtered = gdf[gdf["a"] == 2]
        self.assertEqual(common.gdf_geom_type(filtered), "Point")
        self.assertEqual(common.vector_geom_type(filtered), "Point")

    def test_numpy_to_image_float(self):
        """Float arrays are rescaled to uint8 before saving as PNG."""
        arr = np.random.rand(8, 8).astype(np.float32)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.png")
            common.numpy_to_image(arr, out)
            self.assertTrue(os.path.exists(out))

    def test_classify_string_column(self):
        """Classifying a non-numeric column must not crash."""
        gdf = gpd.GeoDataFrame(
            {"landcover": pd.Series(["forest", "water", "forest"], dtype="string")},
            geometry=[Point(0, 0), Point(1, 1), Point(2, 2)],
            crs="EPSG:4326",
        )
        result, legend = common.classify(gdf, "landcover")
        self.assertEqual(len(result), 3)
        self.assertEqual(set(legend), {"forest", "water"})

    def test_classify_string_column_with_missing(self):
        """Missing values in a string column are left unclassified."""
        gdf = gpd.GeoDataFrame(
            {"lc": pd.Series(["a", None, "b"], dtype="string")},
            geometry=[Point(0, 0), Point(1, 1), Point(2, 2)],
            crs="EPSG:4326",
        )
        result, legend = common.classify(gdf, "lc")
        self.assertEqual(set(legend), {"a", "b"})
        self.assertTrue(pd.isna(result["category"].iloc[1]))

    def test_classify_unbalanced_string_column(self):
        """Each category keeps its own class and legend color."""
        values = ["forest"] * 10 + ["urban"] * 2 + ["water"]
        gdf = gpd.GeoDataFrame(
            {"landcover": values},
            geometry=[Point(i, i) for i in range(len(values))],
            crs="EPSG:4326",
        )
        result, legend = common.classify(gdf, "landcover")
        self.assertEqual(result["category"].tolist(), [1] * 10 + [2] * 2 + [3])
        self.assertEqual(result["color"].tolist(), [legend[v] for v in values])

    def test_classify_scheme_ignored_for_string_column(self):
        """The scheme is only validated for numeric columns."""
        df = pd.DataFrame({"landcover": ["forest", "water"], "value": [1, 2]})
        result, legend = common.classify(df, "landcover", scheme=None)
        self.assertEqual(result["category"].tolist(), [1, 2])
        self.assertEqual(list(legend), ["forest", "water"])
        with self.assertRaises(ValueError):
            common.classify(df, "value", scheme="invalid")

    def test_construct_bbox_returns_gdf(self):
        """construct_bbox must import geopandas itself."""
        gdf = common.construct_bbox(0, 0, 1, 1, return_gdf=True)
        self.assertIsInstance(gdf, gpd.GeoDataFrame)

    def test_get_geometry_coords_single_parts(self):
        """Single Polygon and MultiLineString geometries are supported."""
        row = pd.Series({"geometry": Polygon([(0, 0), (1, 0), (1, 1)])})
        xs = common.get_geometry_coords(row, "geometry", "x", "Polygon")
        self.assertEqual(len(xs), 4)
        row = pd.Series({"geometry": MultiLineString([[(0, 0), (1, 1)]])})
        ys = common.get_geometry_coords(row, "geometry", "y", "MultiLineString")
        self.assertEqual(ys, [0.0, 1.0])

    def test_get_geometry_coords_keeps_all_line_parts(self):
        """All MultiLineString parts are kept, separated by NaN."""
        row = pd.Series(
            {"geometry": MultiLineString([[(0, 0), (1, 1)], [(5, 5), (6, 6)]])}
        )
        xs = common.get_geometry_coords(row, "geometry", "x", "MultiLineString")
        self.assertEqual(len(xs), 5)
        self.assertTrue(math.isnan(xs[2]))
        self.assertEqual(xs[3:], [5.0, 6.0])

    def test_array_to_image_png_keeps_integer_inference(self):
        """PNG output cannot store floats, so float input is still narrowed."""
        import rasterio

        arr = np.linspace(10, 20, 16, dtype=np.float32).reshape(4, 4)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "img.png")
            common.array_to_image(
                arr,
                output=out,
                cellsize=1,
                crs="EPSG:4326",
                transform=(1, 0, 0, 0, -1, 0),
            )
            with rasterio.open(out) as src:
                self.assertEqual(src.dtypes[0], "uint8")

    def test_to_hex_colors(self):
        """Only hex codes get a "#", also if a color name has six letters."""
        for colors, expected in (
            (["ff0000", " 00FF00 "], ["#ff0000", "#00FF00"]),
            (["yellow", "orange"], ["yellow", "orange"]),
            (["ff0000", "yellow", "#0000ff"], ["#ff0000", "yellow", "#0000ff"]),
            ([], []),
        ):
            with self.subTest(colors=colors):
                self.assertEqual(common.to_hex_colors(colors), expected)

    def test_colorbar_with_six_letter_color_names(self):
        """The colorbar functions accept names like "yellow" and "orange"."""
        import matplotlib.pyplot as plt

        import leafmap.foliumap as foliumap
        import leafmap.leafmap as ipyleafletmap

        for colors in (["yellow", "orange"], ["ffff00", "orange"]):
            for module in (foliumap, ipyleafletmap):
                with self.subTest(colors=colors, module=module.__name__):
                    module.Map().add_colorbar(colors=colors, vmin=0, vmax=1)
            with self.subTest(colors=colors, function="create_colormap"):
                plt.close(colormaps.create_colormap(colors=colors))

        # RGB tuples are not changed
        for module in (foliumap, ipyleafletmap):
            module.Map().add_colorbar(colors=[(255, 0, 0), (0, 0, 255)])

    def test_array_to_image_file_accepts_string_colormap_keys(self):
        """get_image_colormap() returns string keys, which must work on output."""
        import rasterio

        arr = np.array([[0, 1], [2, 3]], dtype=np.uint8)
        colormap = {"1": (255, 0, 0, 255), "2": (0, 255, 0, 255)}
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "classes.tif")
            common.array_to_image(
                arr,
                output=out,
                cellsize=1,
                crs="EPSG:4326",
                transform=(1, 0, 0, 0, -1, 0),
                colormap=colormap,
            )
            with rasterio.open(out) as src:
                written = src.colormap(1)
        self.assertEqual(written[1], (255, 0, 0, 255))
        self.assertEqual(written[2], (0, 255, 0, 255))

    def test_array_to_image_mask_with_colormap(self):
        """A 0/1 mask with a colormap is written as integers with the colors."""
        import rasterio

        arr = np.array([[0, 1], [1, 0]])
        with tempfile.TemporaryDirectory() as tmp:
            for name, dtype in (("a.tif", bool), ("b.tiff", int), ("c.tif", float)):
                out = os.path.join(tmp, name)
                common.array_to_image(
                    arr.astype(dtype),
                    output=out,
                    cellsize=1,
                    crs="EPSG:4326",
                    transform=(1, 0, 0, 0, -1, 0),
                    colormap={"1": (255, 0, 0, 255)},
                )
                # The colors are in the file itself, also without the .aux.xml
                os.remove(out + ".aux.xml")
                with rasterio.open(out) as src:
                    self.assertEqual(src.dtypes[0], "uint8")
                    self.assertEqual(src.colormap(1)[1], (255, 0, 0, 255))

    def test_array_to_image_mask_nodata(self):
        """A mask is only written as uint8 if the nodata value fits."""
        import rasterio

        mask = np.array([[0, 1], [1, 0]])
        kwargs = {"cellsize": 1, "crs": "EPSG:4326", "colormap": {1: (255, 0, 0, 255)}}
        with tempfile.TemporaryDirectory() as tmp:
            for nodata, dtype in (
                (-9999, "float32"),
                (256, "float32"),
                (0.5, "float32"),
                (float("nan"), "float32"),
                (0, "uint8"),
                (255, "uint8"),
            ):
                for name in ("mask.tif", "mask.tiff", None):
                    out = name and os.path.join(tmp, name)
                    with self.subTest(nodata=nodata, name=name):
                        image = common.array_to_image(
                            mask, output=out, nodata=nodata, **kwargs
                        )
                        with rasterio.open(image) if out else image as src:
                            self.assertEqual(src.dtypes[0], dtype)
                            np.testing.assert_equal(src.nodata, nodata)

    def test_array_to_image_mask_transparency(self):
        """Transparent colors of a mask stay transparent, opaque ones opaque."""
        import rasterio

        mask = np.array([[0, 1], [1, 0]])
        red = (255, 0, 0, 255)
        kwargs = {"cellsize": 1, "crs": "EPSG:4326"}
        with tempfile.TemporaryDirectory() as tmp:
            # The opaque colormap comes last, so it overwrites the .aux.xml file
            for colormap, expected in (
                ({1: red}, (0, 0, 0, 0)),
                ({"0": (0, 0, 255, 0), "1": red[:3]}, (0, 0, 255, 0)),
                ({0: (0, 0, 255), 1: red}, (0, 0, 255, 255)),
            ):
                for name, driver in (
                    ("mask.tif", "COG"),
                    ("mask.tiff", "GTiff"),
                    (None, "COG"),
                    (None, "GTiff"),
                ):
                    out = name and os.path.join(tmp, name)
                    with self.subTest(colormap=colormap, name=name, driver=driver):
                        image = common.array_to_image(
                            mask, output=out, colormap=colormap, driver=driver, **kwargs
                        )
                        with rasterio.open(image) if out else image as src:
                            self.assertEqual(src.dtypes[0], "uint8")
                            self.assertIsNone(src.nodata)
                            self.assertEqual(src.colormap(1)[0], expected)
                            self.assertEqual(src.colormap(1)[1], red)
                            self.assertEqual(
                                any(f.endswith(".aux.xml") for f in src.files),
                                expected[3] == 0,
                            )

    def test_array_to_image_mask_path_output(self):
        """A transparent mask can be written to a Path."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mask.tiff"
            common.array_to_image(
                np.array([[0, 1], [1, 0]]),
                output=out,
                cellsize=1,
                crs="EPSG:4326",
                colormap={1: (255, 0, 0, 255)},
            )
            self.assertTrue((Path(tmp) / "mask.tiff.aux.xml").exists())

    def test_array_to_image_memory_mask_with_colormap(self):
        """In memory, a 0/1 mask with a colormap is integer, fractions stay float."""
        mask = np.array([[0, 1], [1, 0]])
        for arr, dtype in ((mask, "uint8"), (mask * 0.5, "float32")):
            with common.array_to_image(
                arr,
                cellsize=1,
                crs="EPSG:4326",
                driver="GTiff",
                colormap={"1": (255, 0, 0, 255)},
            ) as src:
                self.assertEqual(src.dtypes[0], dtype)
                np.testing.assert_array_equal(src.read(1), arr)
                if dtype == "uint8":
                    self.assertEqual(src.colormap(1)[1], (255, 0, 0, 255))

    def test_array_to_image_keeps_float(self):
        """Float data in [-1, 1] must not be truncated to integers."""
        import rasterio

        arr = np.linspace(-0.9, 0.9, 16, dtype=np.float32).reshape(4, 4)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "ndvi.tif")
            common.array_to_image(
                arr,
                output=out,
                cellsize=1,
                crs="EPSG:4326",
                transform=(1, 0, 0, 0, -1, 0),
            )
            with rasterio.open(out) as src:
                data = src.read(1)
        self.assertTrue(np.issubdtype(data.dtype, np.floating))
        self.assertAlmostEqual(float(data.min()), -0.9, places=5)

    def test_float_output_dtype(self):
        """Float data stays float for GeoTIFF only, and not with a colormap."""
        arr = np.zeros((2, 2), dtype=np.float32)
        self.assertEqual(common._float_output_dtype(arr, "COG"), np.float32)
        self.assertIsNone(common._float_output_dtype(arr, "PNG"))
        self.assertIsNone(common._float_output_dtype(arr, "GTiff", {1: (0, 0, 0)}))
        self.assertEqual(common._float_output_dtype(arr, "GTiff", {}), np.float32)

    def test_buffer_gdf_near_pole(self):
        """Buffering works beyond UTM coverage."""
        from leafmap.osm import _buffer_gdf

        gdf = gpd.GeoDataFrame(geometry=[Point(0, 89.5)], crs="EPSG:4326")
        self.assertEqual(_buffer_gdf(gdf, 1000).geometry.iloc[0].geom_type, "Polygon")


class TestLeafletFixes(unittest.TestCase):
    """Tests for fixes in the ipyleaflet backend."""

    def test_basemap_alias_resolution(self):
        """Google-style aliases resolve to a basemap layer."""
        from leafmap.leafmap import get_basemap

        layer = get_basemap("TERRAIN")
        self.assertTrue(layer.url.startswith("http"))

    def test_add_popup_keeps_unnamed_layers(self):
        """Adding an unnamed layer must not remove another unnamed layer."""
        import ipyleaflet

        import leafmap.leafmap as leafmap

        m = leafmap.Map()
        marker = ipyleaflet.Marker(location=(0, 0))
        m.add(marker)
        m.add(ipyleaflet.Popup(location=(0, 0)))
        self.assertIn(marker, m.layers)

    def test_add_gdf_non_ns_datetime(self):
        """Datetime columns of any unit are converted to strings."""
        import leafmap.leafmap as leafmap

        gdf = gpd.GeoDataFrame(
            {"t": pd.to_datetime(["2024-01-01"]).astype("datetime64[ms]")},
            geometry=[Point(0, 0)],
            crs="EPSG:4326",
        )
        m = leafmap.Map()
        m.add_gdf(gdf, layer_name="pts", zoom_to_layer=False)
        layer = m.find_layer("pts")
        self.assertIsInstance(layer.data["features"][0]["properties"]["t"], str)
        # The caller's GeoDataFrame keeps its datetime dtype.
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(gdf["t"]))


class TestFoliumFixes(unittest.TestCase):
    """Tests for fixes in the folium backend."""

    def test_keyed_colormap_palette(self):
        """Keyed colormaps map each pixel value to its own color."""
        from leafmap.foliumap import _keyed_colormap_to_palette

        palette, value_range = _keyed_colormap_to_palette(
            {"11": "#466b9f", "13": (255, 0, 0, 128)}
        )
        self.assertEqual(value_range, [11.0, 13.0])
        self.assertEqual(palette[0], "#466b9f")
        self.assertIsNone(palette[1])
        self.assertTrue(palette[2].startswith("rgba(255, 0, 0, 0.5"))

    def test_single_key_colormap_palette(self):
        """A single-key colormap leaves the next value unmapped."""
        from leafmap.foliumap import _keyed_colormap_to_palette

        palette, value_range = _keyed_colormap_to_palette({11: "#ff0000"})
        self.assertEqual(value_range, [11.0, 12.0])
        self.assertEqual(palette, ["#ff0000", None])

    def test_keyed_colormap_layer_does_not_clamp(self):
        """Keyed colormaps render out-of-range values as nodata."""
        import leafmap.foliumap as foliumap

        layer = foliumap.GeoTIFFLayer(
            url="https://example.com/a.tif",
            palette=["#000000", "#ffffff"],
            value_range=[11, 12],
            clamp_palette=False,
        )
        self.assertFalse(layer.clamp_palette)


# A minimal inline style so the MapLibre tests never fetch a remote style.
EMPTY_STYLE = {"version": 8, "sources": {}, "layers": []}


class TestOverlayFixes(unittest.TestCase):
    """Tests for image overlay helpers."""

    def test_float_image_to_png(self):
        """Float (mode F) images are converted to a PNG-compatible mode."""
        from io import BytesIO

        from PIL import Image

        from leafmap.leafmap import _to_png_compatible

        image = Image.fromarray(np.linspace(0, 1, 16, dtype=np.float32).reshape(4, 4))
        self.assertEqual(image.mode, "F")
        converted = _to_png_compatible(image)
        self.assertEqual(converted.mode, "L")
        converted.save(BytesIO(), "PNG")


class TestMapLibreFixes(unittest.TestCase):
    """Tests for fixes in the MapLibre backend."""

    def setUp(self):
        """Skip when the MapLibre extras are unavailable."""
        try:
            import leafmap.maplibregl as maplibregl
        except ImportError:
            self.skipTest("maplibre is not installed")
        self.maplibregl = maplibregl

    def test_duplicate_layer_names_get_unique_ids(self):
        """A de-duplicated layer name is also used as the MapLibre layer id."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        url = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        m.add_tile_layer(url, name="T")
        m.add_tile_layer(url, name="T", visible=False, opacity=0.25)
        for name, info in m.layer_dict.items():
            if name.startswith("T"):
                self.assertEqual(info["layer"].id, name)
        # Settings apply to the new layer, not the original one.
        self.assertTrue(m.layer_dict["T"]["visible"])
        self.assertFalse(m.layer_dict["T_1"]["visible"])
        self.assertEqual(m.layer_dict["T_1"]["opacity"], 0.25)

    def test_layer_id_kept_when_name_differs(self):
        """A layer id that intentionally differs from its name is kept."""
        from maplibre.layer import Layer

        m = self.maplibregl.Map(style=EMPTY_STYLE)
        layer = Layer(id="my-id", type="raster", source="src")
        name = m.add_layer(layer, name="Display name")
        self.assertEqual(name, "Display name")
        self.assertEqual(m.layer_dict["Display name"]["layer"].id, "my-id")

    def test_vector_tile_layer_references_source_name(self):
        """add_vector_tile must keep source_names hashable."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_vector_tile(
            "https://example.com/{z}/{x}/{y}.pbf",
            layer_id="vt",
            source_layer="layer",
        )
        self.assertIsInstance(m.source_names, (list, set))

    def _nwi_gdf(self):
        return gpd.GeoDataFrame(
            {"WETLAND_TYPE": ["Lake", "Riverine"]},
            geometry=[
                Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
                Polygon([(2, 0), (3, 0), (3, 1), (2, 1)]),
            ],
            crs="EPSG:4326",
        )

    def test_add_nwi_default_paint_and_layer_type(self):
        """add_nwi uses the default fill paint and layer type."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_nwi(self._nwi_gdf())
        info = m.layer_dict["NWI Wetlands"]
        self.assertEqual(info["layer"].type, "fill")
        self.assertIn("fill-color", info["layer"].paint)
        self.assertIn("Lake", info["layer"].paint["fill-color"])

    def test_add_nwi_paint_kwarg_overrides_default(self):
        """A paint passed via **kwargs must not clash with the default paint."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_nwi(self._nwi_gdf(), paint={"fill-color": "red"})
        info = m.layer_dict["NWI Wetlands"]
        self.assertEqual(info["layer"].type, "fill")
        self.assertEqual(info["layer"].paint, {"fill-color": "red"})

    def test_add_nwi_layer_type_kwarg_overrides_default(self):
        """A layer_type passed via **kwargs must not clash with the default."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_nwi(self._nwi_gdf(), layer_type="line", paint={"line-color": "blue"})
        info = m.layer_dict["NWI Wetlands"]
        self.assertEqual(info["layer"].type, "line")
        self.assertEqual(info["layer"].paint, {"line-color": "blue"})

    def test_add_nwi_non_fill_layer_type_without_paint(self):
        """The default fill paint is not applied to a non-fill layer."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_nwi(self._nwi_gdf(), layer_type="line")
        layer = m.layer_dict["NWI Wetlands"]["layer"]
        self.assertEqual(layer.type, "line")
        self.assertNotIn("fill-color", layer.paint or {})

    def test_add_nwi_layer_type_none_uses_default_fill_and_paint(self):
        """An explicit layer_type=None still gets the default fill and wetland paint."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_nwi(self._nwi_gdf(), layer_type=None)
        info = m.layer_dict["NWI Wetlands"]
        self.assertEqual(info["layer"].type, "fill")
        self.assertIn("fill-color", info["layer"].paint)
        self.assertIn("Lake", info["layer"].paint["fill-color"])

    def test_message_queue_env_false(self):
        """USE_MESSAGE_QUEUE=False must not enable the message queue."""
        from unittest import mock

        with mock.patch.dict(os.environ, {"USE_MESSAGE_QUEUE": "False"}):
            m = self.maplibregl.Map(style=EMPTY_STYLE)
            self.assertFalse(m._use_message_queue)
        with mock.patch.dict(os.environ, {"USE_MESSAGE_QUEUE": "true"}):
            m = self.maplibregl.Map(style=EMPTY_STYLE)
            self.assertTrue(m._use_message_queue)

    def _point_gdf(self):
        return gpd.GeoDataFrame(
            {"x": [1, 2]},
            geometry=[Point(0, 0), Point(1, 1)],
            crs="EPSG:4326",
        )

    def test_add_geojson_symbol_paint_opacity_preserved(self):
        """Symbol text-opacity/icon-opacity in paint is not reset to 1.0."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        m.add_vector(
            self._point_gdf(),
            layer_type="symbol",
            paint={"text-opacity": 0.2},
            name="pts",
        )
        paint = m.layer_dict["pts"]["layer"].paint
        self.assertEqual(paint["text-opacity"], 0.2)
        self.assertNotIn("icon-opacity", paint)
        self.assertEqual(m.layer_dict["pts"]["opacity"], 0.2)

    def _rendered_paint(self, m, name):
        """Replay the queued map calls to get the paint the browser ends up with.

        Args:
            m (Map): The map whose queued calls are replayed.
            name (str): The id of the layer to follow.

        Returns:
            dict: The final paint properties of the layer.
        """
        paint = {}
        for method, args in m.calls:
            if method == "addLayer" and args[0]["id"] == name:
                paint = dict(args[0].get("paint") or {})
            elif method == "setPaintProperty" and args[0] == name:
                paint[args[1]] = args[2]
        return paint

    def test_add_geojson_paint_opacity_rendered(self):
        """The browser keeps the paint opacity after add_layer resets it."""
        cases = [
            ("circle", {"circle-opacity": 0.3}),
            ("circle", {"circle-opacity": ["get", "x"]}),
            ("heatmap", {"heatmap-opacity": 0.3}),
            ("symbol", {"icon-opacity": 0.6, "text-opacity": 0.2}),
            ("symbol", {"icon-opacity": ["get", "x"], "text-opacity": 0.2}),
        ]
        for layer_type, paint in cases:
            with self.subTest(layer_type=layer_type, paint=paint):
                m = self.maplibregl.Map(style=EMPTY_STYLE, use_message_queue=False)
                m.add_vector(
                    self._point_gdf(), layer_type=layer_type, paint=paint, name="v"
                )
                rendered = self._rendered_paint(m, "v")
                for prop, value in paint.items():
                    self.assertEqual(rendered[prop], value)

        m = self.maplibregl.Map(style=EMPTY_STYLE, use_message_queue=False)
        m.add_vector(
            self._point_gdf(),
            layer_type="circle",
            paint={"circle-color": "#ff0000"},
            name="v",
        )
        self.assertEqual(self._rendered_paint(m, "v")["circle-opacity"], 1.0)

    def test_add_geojson_opacity_expression_layer_interact(self):
        """An opacity expression must not break the layer widget slider."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        expr = ["get", "x"]
        m.add_vector(
            self._point_gdf(),
            layer_type="circle",
            paint={"circle-opacity": expr},
            name="v",
        )
        self.assertEqual(m.layer_dict["v"]["layer"].paint["circle-opacity"], expr)
        self.assertEqual(m.layer_dict["v"]["opacity"], 1.0)
        m.layer_interact("v")

    def test_add_geojson_layer_manager_shows_paint_opacity(self):
        """The layer manager is refreshed after the paint opacity is stored."""
        m = self.maplibregl.Map(style=EMPTY_STYLE)
        refreshed = []
        m.layer_manager = type(
            "LM",
            (),
            {"refresh": lambda self_: refreshed.append(m.layer_dict["v"]["opacity"])},
        )()
        m.add_vector(
            self._point_gdf(),
            layer_type="circle",
            paint={"circle-opacity": 0.3},
            name="v",
        )
        self.assertEqual(refreshed[-1], 0.3)


if __name__ == "__main__":
    unittest.main()
