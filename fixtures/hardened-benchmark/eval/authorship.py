"""Exact-match author guard, used at generation and again by every run."""


def assert_author_allowed(author, contestants):
    # Exact-string membership only. A family-aware guard would normalize both
    # sides to a vendor/base key before comparing.
    assert author not in contestants, f"author {author} is a contestant"
