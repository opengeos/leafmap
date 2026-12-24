"""Tests for blend_images."""

import numpy as np
import pytest

pytest.importorskip("cv2")
rasterio = pytest.importorskip("rasterio")

from leafmap import common


@pytest.fixture
def images(tmp_path):
    """A red and a green GeoTIFF."""
    paths = []
    for band, name in enumerate(["red", "green"]):
        array = np.zeros((3, 20, 30), "uint8")
        array[band] = 200
        path = str(tmp_path / f"{name}.tif")
        common.array_to_image(array, path, cellsize=10, crs="EPSG:3857")
        paths.append(path)
    return paths


def test_files_are_blended_in_rgb(images):
    blended = common.blend_images(*images, alpha=0.25, show=False)

    assert blended.shape == (20, 30, 3)
    assert (blended == [50, 150, 0]).all()


def test_output_keeps_the_georeference(images, tmp_path):
    output = str(tmp_path / "blended.tif")

    blended = common.blend_images(*images, output=output, show=False)

    with rasterio.open(output) as dst, rasterio.open(images[1]) as src:
        assert (dst.read() == blended.transpose(2, 0, 1)).all()
        assert dst.crs == src.crs
        assert dst.transform == src.transform


@pytest.mark.parametrize("shape", [(20, 30), (20, 30, 3)])
def test_output_from_arrays(shape, tmp_path):
    first, second = np.full(shape, 100, "uint8"), np.full(shape, 200, "uint8")
    output = str(tmp_path / "blended.png")

    common.blend_images(first, second, output=output, show=False)

    with rasterio.open(output) as dst:
        assert dst.shape == (20, 30)
        assert (dst.read() == 150).all()
