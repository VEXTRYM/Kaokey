import pytest

from kaokey.platforms.share_protocol import ShareLink


@pytest.mark.parametrize("path", ["", "/"])
def test_accepts_share_link_as_passed_by_browser_or_windows(path: str) -> None:
    token = "A" * 43
    link = ShareLink.parse(
        f"kaokey://share{path}?origin=http%3A%2F%2Flocalhost%3A5173&token={token}"
    )
    assert link == ShareLink("http://localhost:5173", token)


def test_does_not_accept_other_paths_on_share_link() -> None:
    token = "A" * 43
    with pytest.raises(ValueError):
        ShareLink.parse(
            f"kaokey://share/other?origin=http%3A%2F%2Flocalhost%3A5173&token={token}"
        )
