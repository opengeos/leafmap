"""Regression tests for GHSA-w5gx-q89v-675p:
Unsafe pickle cache in shared temp dir (leafmap.stac.maxar_items).
"""

import json
import os
import pickle
import stat
import sys
import tempfile
from datetime import datetime, timezone
from unittest.mock import patch

import pystac
import pytest

import leafmap.stac as stac


def _make_fake_maxar_catalog(collection_id: str, child_id: str):
    """Build an in-memory pystac Catalog -> Collection -> Child -> Item."""
    root = pystac.Catalog(id="root", description="Maxar root")
    root.set_self_href("https://maxar-opendata.s3.amazonaws.com/events/catalog.json")

    collection = pystac.Collection(
        id=collection_id,
        description="Event collection",
        extent=pystac.Extent(
            pystac.SpatialExtent([[0.0, 0.0, 1.0, 1.0]]),
            pystac.TemporalExtent([[datetime(2023, 2, 1, tzinfo=timezone.utc), None]]),
        ),
    )
    child = pystac.Collection(
        id=child_id,
        description="Child collection",
        extent=pystac.Extent(
            pystac.SpatialExtent([[0.0, 0.0, 1.0, 1.0]]),
            pystac.TemporalExtent([[datetime(2023, 2, 1, tzinfo=timezone.utc), None]]),
        ),
    )
    item = pystac.Item(
        id="quad-001",
        geometry={
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
        },
        bbox=[0.0, 0.0, 1.0, 1.0],
        datetime=datetime(2023, 2, 6, tzinfo=timezone.utc),
        properties={"proj:bbox": [0.0, 0.0, 1.0, 1.0]},
    )
    item.add_asset("visual", pystac.Asset(href="./visual.tif"))
    child.add_item(item)
    collection.add_child(child)
    root.add_child(collection)
    root.normalize_hrefs("https://maxar-opendata.s3.amazonaws.com/events")
    return root


class _PickleExploit:
    def __init__(self, marker_path: str):
        self.marker_path = marker_path

    def __reduce__(self):
        return (
            os.system,
            (
                f"{sys.executable} -c \"open({self.marker_path!r}, 'w').write('pwned')\"",
            ),
        )


def test_maxar_items_ignores_planted_tmp_pickle_and_uses_json_cache(
    tmp_path, monkeypatch
):
    """Planted pickle in shared temp dir must never be loaded; JSON cache is private."""
    collection_id = "Kahramanmaras-turkey-earthquake-23"
    child_id = "1050050044DE7E00"
    marker = tmp_path / "pwned.txt"
    xdg_cache = tmp_path / "xdg_cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg_cache))

    planted_pkl = os.path.join(
        tempfile.gettempdir(), f"maxar-{collection_id}-{child_id}.pkl"
    )
    with open(planted_pkl, "wb") as f:
        pickle.dump(_PickleExploit(str(marker)), f)

    fake_catalog = _make_fake_maxar_catalog(collection_id, child_id)
    try:
        with patch.object(
            pystac.Catalog, "from_file", return_value=fake_catalog
        ) as mock_from_file:
            gdf = stac.maxar_items(collection_id, child_id, return_gdf=True)
            assert not marker.exists(), "Planted pickle payload executed!"
            assert mock_from_file.call_count == 1
            assert len(gdf) == 1
            assert gdf["visual"].iloc[0].endswith("/visual.tif")
            assert gdf["visual"].iloc[0].startswith("https://")

            cache_dir = stac._get_maxar_cache_dir()
            assert cache_dir == os.path.join(str(xdg_cache), "leafmap", "maxar")
            cache_file = os.path.join(
                cache_dir, f"maxar-{collection_id}-{child_id}.json"
            )
            assert os.path.isfile(cache_file)
            if os.name == "posix":
                assert stat.S_IMODE(os.lstat(cache_dir).st_mode) == 0o700
                assert stat.S_IMODE(os.lstat(cache_file).st_mode) == 0o600

            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            assert data["type"] == "FeatureCollection"

            gdf_cached = stac.maxar_items(collection_id, child_id, return_gdf=True)
            assert mock_from_file.call_count == 1
            assert list(gdf_cached["visual"]) == list(gdf["visual"])

            items_cached = stac.maxar_items(collection_id, child_id, return_gdf=False)
            assert isinstance(items_cached, pystac.ItemCollection)
            assert len(items_cached) == 1
    finally:
        if os.path.exists(planted_pkl):
            os.remove(planted_pkl)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions/symlink checks")
def test_maxar_cache_rejects_symlink_and_world_writable_files(tmp_path, monkeypatch):
    """Cache helper refuses symlinks and group/world-writable files."""
    xdg_cache = tmp_path / "xdg_cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg_cache))
    cache_dir = stac._get_maxar_cache_dir()

    target = tmp_path / "outside.json"
    target.write_text("{}", encoding="utf-8")
    link_path = os.path.join(cache_dir, "maxar-link.json")
    os.symlink(str(target), link_path)
    assert stac._is_safe_cache_file(link_path) is False

    writable = os.path.join(cache_dir, "maxar-writable.json")
    with open(writable, "w", encoding="utf-8") as f:
        f.write("{}")
    os.chmod(writable, 0o666)
    assert stac._is_safe_cache_file(writable) is False

    os.chmod(writable, 0o600)
    assert stac._is_safe_cache_file(writable) is True

    bad_xdg = tmp_path / "bad_xdg"
    (bad_xdg / "leafmap").mkdir(parents=True)
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    os.symlink(str(real_dir), str(bad_xdg / "leafmap" / "maxar"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(bad_xdg))
    with pytest.raises(PermissionError):
        stac._get_maxar_cache_dir()


def test_maxar_cache_filename_blocks_path_traversal(tmp_path, monkeypatch):
    """Path traversal characters in collection/child IDs stay inside cache_dir."""
    xdg_cache = tmp_path / "xdg_cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg_cache))
    cache_dir = stac._get_maxar_cache_dir()

    fname = stac._safe_cache_filename("maxar", "../../etc", "../passwd", ext="json")
    assert "/" not in fname
    assert "\\" not in fname
    assert ".." not in fname
    resolved = os.path.realpath(os.path.join(cache_dir, fname))
    assert os.path.commonpath(
        [os.path.realpath(cache_dir), resolved]
    ) == os.path.realpath(cache_dir)


def test_maxar_refresh_clears_private_cache_only(tmp_path, monkeypatch):
    """maxar_refresh clears only files in the private cache dir, not /tmp."""
    xdg_cache = tmp_path / "xdg_cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(xdg_cache))
    cache_dir = stac._get_maxar_cache_dir()

    cached = os.path.join(cache_dir, "maxar-demo-123.json")
    stac._write_cache_text(cached, "{}")
    assert os.path.exists(cached)

    tmp_sentinel = os.path.join(tempfile.gettempdir(), "maxar-test-sentinel-keep.txt")
    with open(tmp_sentinel, "w", encoding="utf-8") as f:
        f.write("keep")
    try:
        stac.maxar_refresh()
        assert not os.path.exists(cached)
        assert os.path.exists(tmp_sentinel)
    finally:
        if os.path.exists(tmp_sentinel):
            os.remove(tmp_sentinel)
