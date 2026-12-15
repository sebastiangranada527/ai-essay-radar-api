from datetime import datetime, timezone

from text import (
    bogota_day, canonicalize_http_url, essay_fingerprint, parse_datetime, sanitize_feed_text, slugify,
    strip_feed_boilerplate, to_iso,
)


def test_canonicalize_removes_tracking_fragment_and_trailing_slash():
    url = "HTTPS://WWW.Example.COM/a/b/?utm_source=x&id=7&fbclid=z&UTM_medium=m#frag"
    assert canonicalize_http_url(url) == "https://www.example.com/a/b?id=7"


def test_canonicalize_rejects_non_http_and_garbage():
    assert canonicalize_http_url("ftp://example.com/x") is None
    assert canonicalize_http_url("javascript:alert(1)") is None
    assert canonicalize_http_url("no es una url") is None
    assert canonicalize_http_url("http://") is None


def test_canonicalize_keeps_root_slash_and_drops_default_port():
    assert canonicalize_http_url("https://example.com") == "https://example.com/"
    assert canonicalize_http_url("https://example.com:443/x/") == "https://example.com/x"
    assert canonicalize_http_url("http://example.com:8080/x") == "http://example.com:8080/x"


def test_sanitize_strips_markup_and_resolves_entities():
    raw = "<p>Hola&nbsp;<b>mundo</b> &amp; &quot;todos&quot;</p><script>alert(1)</script> &#233;&#x41;"
    assert sanitize_feed_text(raw) == 'Hola mundo & "todos" éA'


def test_sanitize_keeps_escaped_markup_as_text_and_survives_impossible_code_points():
    assert sanitize_feed_text("&lt;script&gt;") == "<script>"
    assert sanitize_feed_text("x &#99999999; y &#xD800; z") == "x &#99999999; y &#xD800; z"


def test_sanitize_empty_and_truncation():
    assert sanitize_feed_text(None) is None
    assert sanitize_feed_text("   <br/>  ") is None
    assert len(sanitize_feed_text("a" * 5000)) == 2000


def test_strip_boilerplate_only_when_it_closes_the_summary():
    assert strip_feed_boilerplate("Texto real. The post Sprinting vs. Jogging appeared first on Revista X.") == "Texto real."
    assert strip_feed_boilerplate("The post T appeared first on Revista.") is None
    assert strip_feed_boilerplate("Hablamos de the post mucho antes. Y seguimos con más texto.") == (
        "Hablamos de the post mucho antes. Y seguimos con más texto.")


def test_fingerprint_ignores_case_accents_punctuation_and_time_of_day():
    a = essay_fingerprint("Memorias del Algoritmo", "Camilo Restrepo", "2026-12-03T19:45:00.000Z")
    b = essay_fingerprint("memorias   del algoritmo!", "CAMILO RÉSTREPO", "2026-12-03T01:00:00.000Z")
    assert a == b
    assert a != essay_fingerprint("Memorias del algoritmo", "Camilo Restrepo", "2026-12-04T00:00:00.000Z")
    assert len(a) == 64


def test_dates_are_iso_utc_and_bogota_day_is_utc_minus_five():
    moment = datetime(2026, 12, 14, 3, 0, tzinfo=timezone.utc)
    assert to_iso(moment) == "2026-12-14T03:00:00.000Z"
    assert bogota_day(moment) == "2026-12-13"
    assert parse_datetime("Sun, 06 Dec 2026 12:00:00 -0300") == datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
    assert parse_datetime("2026-12-06") == datetime(2026, 12, 6, tzinfo=timezone.utc)
    assert parse_datetime("ayer") is None and parse_datetime(None) is None


def test_slugify_drops_diacritics_and_limits_length():
    assert slugify("Ñandú: ¡Árbol y Mar!") == "nandu-arbol-y-mar"
    assert len(slugify("x" * 200)) == 90
