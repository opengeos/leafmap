"""Preserve integer values in all-numeric DataFrames."""

import re
import unittest

import pandas as pd

import leafmap.foliumap as foliumap
import leafmap.leafmap as ipyleafmap
from leafmap.common import df_to_geojson
from leafmap.maplibregl import create_arc_layer


def _points():
    return pd.DataFrame(
        {
            "longitude": [-100.5, -90.25],
            "latitude": [40.5, 35.25],
            "population": [12345, 678],
        }
    )


class TestRowValueTypes(unittest.TestCase):
    def test_df_to_geojson_preserves_integer_properties(self):
        station_ids = [2**53, 2**53 + 1]
        df = pd.DataFrame(
            {"lon": [1.25, 2.5], "lat": [40.5, 41.5], "station_id": station_ids}
        )
        result = df_to_geojson(df, longitude="lon", latitude="lat")
        features = result["features"]
        self.assertEqual(features[0]["geometry"]["coordinates"], [1.25, 40.5])
        exported = [f["properties"]["station_id"] for f in features]
        for value in exported:
            self.assertIsInstance(value, int)
        self.assertEqual(exported, station_ids)

    def test_df_to_geojson_rejects_duplicate_columns(self):
        df = pd.DataFrame(
            [[1.25, 40.5, 31, 57]],
            columns=["longitude", "latitude", "id", "id"],
        )
        with self.assertRaisesRegex(ValueError, "unique column names"):
            df_to_geojson(df)

    def test_folium_point_popups(self):
        m = foliumap.Map()
        m.add_points_from_xy(_points())
        html = m.get_root().render()
        values = sorted(re.findall(r"population</b>: ([0-9.]+)", html))
        self.assertEqual(values, ["12345", "678"])

    def test_folium_circle_marker_popups(self):
        m = foliumap.Map()
        m.add_circle_markers_from_xy(_points())
        html = m.get_root().render()
        values = sorted(re.findall(r"population</b>: ([0-9.]+)", html))
        self.assertEqual(values, ["12345", "678"])

    def test_ipyleaflet_circle_marker_popups(self):
        m = ipyleafmap.Map()
        m.add_circle_markers_from_xy(_points(), x="longitude", y="latitude")
        html = "".join(
            layer.popup.value
            for group in m.layers
            for layer in getattr(group, "layers", ())
            if getattr(layer, "popup", None) is not None
        )
        values = sorted(re.findall(r"population</b>: ([0-9.]+)", html))
        self.assertEqual(values, ["12345", "678"])

    def test_arc_layer_data(self):
        df = pd.DataFrame(
            {
                "src_lon": [-100.5],
                "src_lat": [40.5],
                "dst_lon": [-90.25],
                "dst_lat": [35.25],
                "trips": [42],
            }
        )
        layer = create_arc_layer(df, "src_lon", "src_lat", "dst_lon", "dst_lat")
        trips = layer["data"][0]["trips"]
        self.assertEqual(str(trips), "42")
        self.assertIsInstance(trips, int)


if __name__ == "__main__":
    unittest.main()
