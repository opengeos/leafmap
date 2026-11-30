"""Regression tests for GHSA-cv65-qqw8-mg9w:
Code injection via STAC_CATALOGS environment variable in leafmap.toolbar.stac_gui.
"""

import json
import sys
from unittest.mock import MagicMock, patch

import pytest

from leafmap import leafmap
import leafmap.toolbar as toolbar


def test_stac_catalogs_env_var_blocks_code_injection(tmp_path, monkeypatch):
    """STAC_CATALOGS env var must use safe literal parsing, not eval()."""
    marker = tmp_path / "stac_env_pwned.txt"
    payload = (
        f"os.system(\"{sys.executable} -c \\\"open({str(marker)!r}, 'w').write('pwned')\\\"\")"
    )
    monkeypatch.setenv("STAC_CATALOGS", payload)

    m = MagicMock(spec=leafmap.Map)
    with patch.object(
        toolbar, "download_data_catalogs", side_effect=RuntimeError("stop-after-env")
    ):
        with pytest.raises(RuntimeError, match="stop-after-env"):
            toolbar.stac_gui(m)

    assert not marker.exists(), "STAC_CATALOGS env var payload executed!"
    m.set_catalog_source.assert_not_called()


def test_stac_catalogs_env_var_accepts_valid_dict_literal(monkeypatch):
    """Valid dict literal in STAC_CATALOGS configures custom catalogs."""
    expected = {"Element84": "https://earth-search.aws.element84.com/v1"}
    monkeypatch.setenv("STAC_CATALOGS", repr(expected))

    m = leafmap.Map()
    with patch.object(toolbar, "stac_custom_gui") as mock_custom:
        toolbar.stac_gui(m)
        assert m._STAC_CATALOGS == expected
        mock_custom.assert_called_once()


def test_stac_catalogs_env_var_accepts_valid_json(monkeypatch):
    """Valid JSON object in STAC_CATALOGS configures custom catalogs."""
    expected = {"Element84": "https://earth-search.aws.element84.com/v1"}
    monkeypatch.setenv("STAC_CATALOGS", json.dumps(expected))

    m = leafmap.Map()
    with patch.object(toolbar, "stac_custom_gui") as mock_custom:
        toolbar.stac_gui(m)
        assert m._STAC_CATALOGS == expected
        mock_custom.assert_called_once()
