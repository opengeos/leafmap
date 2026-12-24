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


def test_black_output_from_files(images, tmp_path):
    black = str(tmp_path / "black.tif")
    common.array_to_image(
        np.zeros((3, 20, 30), "uint8"), black, dtype="uint8", source=images[0]
    )
    output = str(tmp_path / "blended.png")

    common.blend_images(black, black, output=output, show=False)

    with rasterio.open(output) as dst:
        assert dst.dtypes[0] == "uint8"
        assert (dst.read() == 0).all()


def test_output_keeps_the_alpha_channel(tmp_path):
    array = np.full((20, 30, 4), [10, 20, 30, 40], "uint8")
    output = str(tmp_path / "blended.png")

    common.blend_images(array, array, output=output, show=False)

    with rasterio.open(output) as dst:
        assert dst.read()[:, 0, 0].tolist() == [10, 20, 30, 40]


@pytest.mark.parametrize("scale", [1, 255])
def test_output_keeps_the_scale_of_floats(scale, tmp_path):
    array = np.full((20, 30, 3), [0.2, 0.4, 0.6], "float64") * scale
    output = str(tmp_path / "blended.png")

    common.blend_images(array, array, output=output, show=False)

    with rasterio.open(output) as dst:
        assert dst.read()[:, 0, 0].tolist() == [51, 102, 153]


def test_unreadable_file(images, tmp_path):
    path = tmp_path / "text.tif"
    path.write_text("not an image")

    with pytest.raises(ValueError, match="could not read"):
        common.blend_images(str(path), images[0], show=False)
