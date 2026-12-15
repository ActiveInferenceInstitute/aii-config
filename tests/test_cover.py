"""Cover metadata reflects one declared image, before any rendering."""

import json

import pytest

from aii_config.audit import metadata


@pytest.mark.parametrize(
    ("source", "location"),
    [
        ({"book": {"cover": {"image": "a.png", "alt": "A"}}}, "book.cover"),
        ({"paper": {"cover": {"image": "a.png", "alt": "A"}}}, "paper.cover"),
        ({"cover": {"image": "a.png", "alt": "A"}}, "cover"),
        ({"paper": {"frontmatter": [{"image": "a.png", "alt": "A"}]}}, "paper.frontmatter[0]"),
        ({"front_matter": [{"image": "a.png", "alt": "A"}]}, "front_matter[0]"),
        ({"frontmatter": [{"image": "a.png", "alt": "A"}]}, "frontmatter[0]"),
    ],
)
def test_supported_declarations(source, location):
    result = metadata(json.dumps(source).encode())
    assert result["cover"] is True and result["cover_alt"] is True
    assert result["cover_source"] == location


def test_book_cover_is_independent_of_paper_title_and_later_images():
    result = metadata(b"""
paper:
  title: The long title
  cover: {image: paper.png, alt: Other artwork}
book:
  title: Short title
  cover: {image: book.png}
front_matter:
  - {image: atlas.png, alt: Map}
""")
    assert result["title"] == "The long title"
    assert result["cover"] is True
    assert result["cover_alt"] is False
    assert result["cover_source"] == "book.cover"


def test_only_the_selected_block_can_supply_text():
    result = metadata(b"""
book:
  cover: {alt: Text without an image}
paper:
  cover: {image: paper.png, description: Artwork credits}
front_matter:
  - {image: graph.png, alt: Another page}
""")
    assert result["cover"] is True and result["cover_alt"] is False
    assert result["cover_source"] == "paper.cover"


@pytest.mark.parametrize("bad", [None, "  \t ", False, True, 1, ["a"], {"key": "a"}])
def test_image_and_alt_must_be_nonblank_strings(bad):
    no_image = metadata(json.dumps({"cover": {"image": bad, "alt": "Orphan"}}).encode())
    assert no_image["cover"] is False and no_image["cover_alt"] is False
    assert no_image["cover_source"] is None
    no_alt = metadata(json.dumps({"paper": {"cover": {"image": "a.png", "alt": bad}}}).encode())
    assert no_alt["cover"] is True and no_alt["cover_alt"] is False
    assert no_alt["cover_source"] == "paper.cover"


@pytest.mark.parametrize(
    "source",
    [
        b"front_matter: [{role: abstract, image: other, alt: Abstract}]",
        b"front_matter: [{heading: Start}, {image: map, alt: Atlas}]",
        b"front_matter: {page_two_visual: {image: map, alt: Atlas}}",
        b"paper: {frontmatter: [front_steps.md]}",
        b"document: {cover: generated-by-template}",
        b"paper: {cover: {alt: Orphan}}",
    ],
)
def test_no_inference_from_unrelated_pages_or_generators(source):
    result = metadata(source)
    assert result["status"] == "read"
    assert result["cover"] is False and result["cover_alt"] is False
    assert result["cover_source"] is None


def test_blank_book_image_allows_paper_selection():
    result = metadata(b"book: {cover: {image: '   ', alt: Blank}}\npaper: {cover: {image: P}}")
    assert result["cover_source"] == "paper.cover"
    assert result["cover"] is True and result["cover_alt"] is False


def test_absent_and_unreadable_have_no_cover_verdict():
    assert metadata(None) == {"status": "absent"}
    assert metadata(b"paper: [") == {"status": "needs-adapter"}
    assert metadata(b"paper: malformed") == {"status": "needs-adapter"}
    assert metadata(b"paper: {cover: front.svg}") == {"status": "needs-adapter"}


@pytest.mark.parametrize(
    "raw",
    [
        b"paper: {cover: {image: a, alt: A, image: b}}",
        b'{"paper":{"cover":{"image":"a","alt":"A","alt":"B"}}}',
        b"book: {cover: {image: a}}\nbook: {cover: {image: b, alt: B}}",
        b"paper: {cover: &x {image: a, image: b}, another: *x}",
        b"paper: {cover: {<<: {image: a, image: b}}}",
        b"paper: {title: 2026-12-15}",
        b"paper: {subtitle: [Version, two]}",
        b"paper: {title: &x [*x]}",
    ],
)
def test_ambiguous_or_nontext_declarations_need_an_adapter(raw):
    assert metadata(raw) == {"status": "needs-adapter"}


def test_explicit_yaml_override_keeps_valid_aliases():
    result = metadata(b"""
defaults: &defaults {image: a.png, alt: A}
paper:
  title: "2026-12-15"
  cover: {<<: *defaults, alt: Updated}
""")
    assert result["title"] == "2026-12-15"
    assert result["cover_source"] == "paper.cover" and result["cover_alt"]
