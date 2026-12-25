"""The web UI page is one offline file; keep it that way and keep server text out of innerHTML."""
import re

from copperway.ui.page import PAGE


def test_no_external_resources():
    assert "http://" not in PAGE.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in PAGE
    assert not re.search(r"""(src|href)\s*=\s*["']?//""", PAGE)
    assert "@import" not in PAGE


def test_token_placeholder_once():
    assert PAGE.count("__TOKEN__") == 1  # __main__.py does PAGE.replace("__TOKEN__", TOKEN)


def test_small():
    assert len(PAGE.encode()) < 80_000


def test_innerhtml_only_on_marked_static_lines():
    for line in PAGE.splitlines():
        if "innerHTML" in line:
            assert "// safe:" in line, line


def test_page_has_keep_tracks_choice():
    assert 'id="keepbox"' in PAGE and "keep_tracks" in PAGE and "Keep locked tracks only" in PAGE
