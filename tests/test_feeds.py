import pytest
from feeds import FixtureFeedClient, HttpFeedClient, parse_feed

RSS = """<?xml version="1.0"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel>
  <item><title>Uno</title><link>https://a.com/uno/?utm_source=x</link><dc:creator>Ana</dc:creator>
    <pubDate>Tue, 08 Dec 2026 14:00:00 GMT</pubDate><guid>g1</guid>
    <content:encoded><![CDATA[<p>Texto del uno.</p>]]></content:encoded></item>
  <item><title>Uno otra vez</title><link>https://a.com/uno</link></item>
  <item><title></title><link>https://a.com/sin-titulo</link></item>
  <item><title>Sin enlace válido</title><link>mailto:x@y.com</link></item>
</channel></rss>"""

ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><title>F</title>
<entry><title>Atom uno</title><link href="https://b.com/self" rel="self"/><link href="https://b.com/atom-uno" rel="alternate"/>
  <id>urn:1</id><updated>2026-12-01T10:00:00Z</updated><author><name>Beto</name></author><summary>&lt;b&gt;Resumen&lt;/b&gt;</summary></entry>
</feed>"""

RDF = """<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item><title>RDF uno</title><link>https://c.com/rdf-uno</link><dc:date>2026-11-30T00:00:00Z</dc:date></item></rdf:RDF>"""


def test_parse_rss_ignores_namespaces_and_tracking_and_dedups_by_canonical_url():
    items = parse_feed(RSS, "en")
    assert [i["canonical_url"] for i in items] == ["https://a.com/uno"]
    item = items[0]
    assert item["author"] == "Ana" and item["guid"] == "g1" and item["summary"] == "Texto del uno."
    assert item["published_at"] == "2026-12-08T14:00:00.000Z" and item["language"] == "en"
    assert len(item["fingerprint"]) == 64


def test_parse_atom_prefers_alternate_link_and_reads_author_name():
    [item] = parse_feed(ATOM, "es")
    assert item["canonical_url"] == "https://b.com/atom-uno"
    assert item["author"] == "Beto" and item["summary"] == "Resumen"
    assert item["published_at"] == "2026-12-01T10:00:00.000Z" and item["guid"] == "urn:1"


def test_parse_rdf():
    [item] = parse_feed(RDF, "en")
    assert item["title"] == "RDF uno" and item["published_at"] == "2026-11-30T00:00:00.000Z"


def test_invalid_xml_and_unknown_documents_raise_spanish_errors():
    with pytest.raises(ValueError, match="El feed no contiene XML válido."):
        parse_feed("<rss><channel>", "en")
    with pytest.raises(ValueError, match="El documento no es un feed RSS o Atom reconocido."):
        parse_feed("<html><body/></html>", "en")


def test_entity_declarations_are_rejected_as_invalid():
    bomb = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss version="2.0"><channel/></rss>'
    with pytest.raises(ValueError, match="XML válido"):
        parse_feed(bomb, "en")


def test_fixture_client_returns_candidates_and_rejects_unknown_urls():
    client = FixtureFeedClient({"https://a.com/feed": RSS})
    result = client.fetch({"feed_url": "https://a.com/feed", "language": "en"})
    assert result["status"] == "ok" and result["http_status"] == 200 and len(result["candidates"]) == 1
    with pytest.raises(RuntimeError):
        client.fetch({"feed_url": "https://otra.com/feed", "language": "en"})


def test_http_client_refuses_private_hosts_and_non_http_schemes():
    client = HttpFeedClient()
    with pytest.raises(RuntimeError, match="no pública"):
        client.fetch({"feed_url": "http://127.0.0.1:9/feed", "language": "en"})
    with pytest.raises(RuntimeError, match="no es válida"):
        client.fetch({"feed_url": "file:///etc/passwd", "language": "en"})
