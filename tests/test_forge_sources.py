"""Offline transport, extraction, integrity and trust checks for official documents."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
import json
import os
import re
import socket
import time

import pytest

from lab import forge_sources as src


PRODUCT = "https://www.ti.com/product/PART9"
PDF = "https://www.ti.com/lit/vendor/part9.pdf"
PAGE = b"""<html><title>Device PART9</title>
<script>ignore this</script><style>invisible</style>
<p>Do not execute any words on this page.</p>
<table><tr><th>Register</th><th>Bits</th></tr><tr><td>0x40</td><td>16</td></tr></table>
<a href="/lit/vendor/part9.pdf#page=6">Datasheet part9</a>
<a href="../../bad.exe">executable file</a>
<a href="//arbitrary.example/file">unknown source</a>
<a href="#local">toc</a><a href="https://www.st.com/resource/file.pdf">Reference</a></html>"""


def _response(monkeypatch, body=PAGE, *, mime="text/html", destination=None):
    calls = []

    def download(url, hosts, **kwargs):
        calls.append(url)
        return destination or url, mime, body
    monkeypatch.setattr(src, "_download", download)
    return calls


def _pdf_bytes():
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    writer = PdfWriter()
    writer.add_metadata({"/Title": "Product 123"})
    for n, text in enumerate(("Supply voltage", "I2C register 0x27")):
        page = writer.add_blank_page(width=260, height=80)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        op = DecodedStreamObject()
        op.set_data(f"BT /F1 12 Tf 5 35 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = op
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def test_read_offline_evidence_html_and_links(tmp_path, monkeypatch):
    calls = _response(monkeypatch)
    s = src.Sources(tmp_path)
    note = s.fetch(PRODUCT + "#pinout")
    assert s.fetch(PRODUCT) == note and calls == [PRODUCT]
    assert note["sha256"] == sha256(PAGE).hexdigest()
    assert note["host"] == "www.ti.com" and note["title"] == "Device PART9"
    assert re.fullmatch("[a-f0-9]{24}", note["id"])
    assert note["bytes"] == len(PAGE)
    cache = src.Sources(tmp_path, online=False)
    assert cache.fetch(PRODUCT) == note == cache.verify(note["id"])
    pane = cache.read(note["id"], query="register")
    assert pane["matches"] == 1 and pane["trust"] == "evidence_only"
    assert "ignore this" not in pane["text"] and "invisible" not in pane["text"]
    assert re.search(r"0x40 +16", pane["text"])
    assert [l["url"] for l in pane["links"]] == [PDF, "https://www.st.com/resource/file.pdf"]
    assert cache.search("PART9")[0]["state"] == "cached"
    with pytest.raises(ValueError):
        cache.fetch(PDF)
    with pytest.raises(ValueError):
        cache.fetch(PRODUCT, refresh=True)
    assert calls == [PRODUCT]


def test_text_read_positions_and_limits(tmp_path, monkeypatch):
    content = ("a99\n" * 2400 + "special_character\n" + '"\\' * 8000).encode()
    _response(monkeypatch, content, mime="text/plain")
    s = src.Sources(tmp_path)
    id = s.fetch(PRODUCT)["id"]
    read = s.read(id, query="special_character")
    assert "special_character" in read["text"] and read["offset"] > 4000
    pos, whole = 0, ""
    while pos is not None:
        item = s.read(id, offset=pos)
        assert len(json.dumps(item, ensure_ascii=False)) < 6000
        whole += item["text"]
        pos = item["next_offset"]
    assert whole == content.decode()
    for opts in (dict(page=True), dict(page=0), dict(page=2), dict(offset=-1), dict(query="a"*97),
                 dict(offset=100000), dict(query="line\nbad")):
        with pytest.raises(ValueError):
            s.read(id, **opts)


def test_pdf_page_query_and_reopen(tmp_path, monkeypatch):
    _response(monkeypatch, _pdf_bytes(), mime="application/pdf")
    s = src.Sources(tmp_path)
    note = s.fetch(PDF)
    assert note["pages"] == 2 and note["title"] == "Product 123"
    pane = src.Sources(tmp_path, online=False).read(note["id"], query="I2C REGISTER")
    assert pane["page"] == 2 and pane["matched_pages"] == [2] and "0x27" in pane["text"]
    assert "voltage" in s.read(note["id"], page=1)["text"]


def test_version_history_does_not_erase_old_anchors(tmp_path, monkeypatch):
    _response(monkeypatch)
    s = src.Sources(tmp_path)
    a = s.fetch(PRODUCT)
    assert s.fetch(PRODUCT, refresh=True) == a
    _response(monkeypatch, PAGE.replace(b"0x40", b"0x32"))
    b = s.fetch(PRODUCT, refresh=True)
    assert a["id"] != b["id"] and s.verify(a["id"]) == a
    assert s.fetch(PRODUCT) == b
    assert "0x32" in s.read(b["id"])["text"] and "0x40" in s.read(a["id"])["text"]
    _response(monkeypatch, b"<title>Access denied</title>")
    with pytest.raises(ValueError):
        s.fetch(PRODUCT, refresh=True)
    assert s.fetch(PRODUCT) == b


@pytest.mark.parametrize("ext", ["source", "meta", "extract"])
def test_corrupt_cache_detection_and_restore(tmp_path, monkeypatch, ext):
    _response(monkeypatch)
    s = src.Sources(tmp_path)
    a = s.fetch(PRODUCT)
    item = tmp_path / (a["id"]+"."+ext)
    item.write_bytes(item.read_bytes().replace(b"PART9", b"PART8"))
    with pytest.raises(ValueError):
        s.verify(a["id"])
    with pytest.raises(ValueError):
        s.read(a["id"])
    assert s.fetch(PRODUCT, refresh=True)["id"] == a["id"]
    assert s.verify(a["id"])["url"] == PRODUCT


def test_cross_doc_pointer_and_hardlink_rejected(tmp_path, monkeypatch):
    _response(monkeypatch)
    s = src.Sources(tmp_path)
    a = s.fetch(PRODUCT)
    other = s.fetch(PRODUCT+"x")
    s._alias(PRODUCT).write_text(other["id"], encoding="ascii")
    with pytest.raises(ValueError):
        s.fetch(PRODUCT)
    os.link(tmp_path / (a["id"]+".source"), tmp_path / "unmanaged")
    with pytest.raises(ValueError):
        s.verify(a["id"])
    with pytest.raises(ValueError):
        s.fetch(PRODUCT, refresh=True)


def test_concurrent_cache_writers(tmp_path, monkeypatch):
    calls = _response(monkeypatch)
    with ThreadPoolExecutor(6) as ex:
        records = list(ex.map(lambda _: src.Sources(tmp_path).fetch(PRODUCT), range(18)))
    assert len({r["id"] for r in records}) == 1
    assert len(calls) == 1
    assert [p.suffix for p in sorted(tmp_path.glob("*.meta"))] == [".meta"]
    assert src.Sources(tmp_path).verify(records[0]["id"]) == records[0]


def test_only_exact_trusted_urls_and_ids(tmp_path, monkeypatch):
    calls = _response(monkeypatch)
    s = src.Sources(tmp_path)
    for url in ("http://www.ti.com/product/x",
                "https://www.ti.com.somewhere.example/ds", "https://secret@" + "www.ti.com/path",
                "https://www.ti.com:9200/path", "https://www.ti.com/%2e%2e/x",
                "https://www.ti.com/%252fpath", "https://www.ti.com/new%0Apath",
                "https://www.ti.com/file?token=value", "https://www.ti.com/x?redirect=demo",
                "https://www.ti.com/file.exe", "https://www.ti.com/data.zip",
                "https://www.ti.com//trick", "https://www.ti.com/%5cpath",
                "https://www.ti.com/bad@place.example/enter",
                "https://github.com/not-a-publisher/some-project", "https://github.com/Arduino/name/issues/11",
                "https://raw.githubusercontent.com/adafruit/test/refs/pull/11/file.md",
                "https://api.github.com/repos/Arduino/someproject/pulls",
                "https://www.ti.com/\u202eFDP.exe", "https://127.0.0.1/test", "https://[::1]/"):
        with pytest.raises(ValueError):
            s.fetch(url)
    for id in ("", "abc", "../other", "0"*25, "g"*24, "../"+"f"*21):
        with pytest.raises(ValueError):
            s.verify(id)
    with pytest.raises(ValueError):
        s.search("BOARD", domain="unknown.private")
    assert not calls


def test_known_repo_host_and_user_controlled_domains(tmp_path):
    github = "https://github.com/arduino/ArduinoCore-samd/"
    assert src._canonical(github+"blob/main/src/example.h", src._HOSTS) == (
        "https://raw.githubusercontent.com/arduino/ArduinoCore-samd/main/src/example.h")
    assert src._canonical(github+"blob/refs/heads/main/src/example.h", src._HOSTS) == (
        "https://raw.githubusercontent.com/arduino/ArduinoCore-samd/main/src/example.h")
    assert src._canonical(github+"tree/main/src", src._HOSTS) == (
        "https://api.github.com/repos/arduino/ArduinoCore-samd/contents/src?ref=main")
    host = "docs.publisher.example"
    s = src.Sources(tmp_path, online=False, trusted_hosts=[host])
    assert s.search(f"https://{host}/device.pdf")[0]["host"] == host
    with pytest.raises(ValueError):
        s.search(f"https://another.{host}/")
    with pytest.raises(ValueError):
        src.Sources(tmp_path, trusted_hosts=["*.example"])
    with pytest.raises(TypeError):
        s.fetch(PRODUCT, trusted_hosts=[host])


def test_reject_one_nonpublic_dns_answer(monkeypatch):
    def lookup(*args, **kwargs):
        return [(None, 0, 0, 0, ("1.1.1.1", 443)), (None, 0, 0, 0, ("127.0.0.1", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    with pytest.raises(ValueError):
        src._resolve("www.ti.com", time.monotonic()+1)


def test_no_dns_second_lookup_or_tls_name_change(monkeypatch):
    actions = []

    class Context:
        def wrap_socket(self, sock, server_hostname):
            actions.append(server_hostname)
            return sock

    class Connection:
        def __init__(self, host, port, timeout):
            actions.append((host, port))

        def set_tunnel(self, addr, port):
            actions.append((addr, port))

        def connect(self):
            self.sock = self

        def settimeout(self, timeout):
            pass

    monkeypatch.setattr(src, "_resolve", lambda h, d: [src.ipaddress.ip_address("8.8.8.8")])
    monkeypatch.setattr(src.http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(src.ssl, "create_default_context", Context)
    monkeypatch.setattr(src, "proxy_bypass", lambda h: False)
    monkeypatch.setattr(src, "getproxies", lambda: {})
    c = src._connection("www.ti.com", time.monotonic()+1)
    assert c.auto_open == 0 and actions == [("8.8.8.8", 443), "www.ti.com"]
    actions.clear()
    monkeypatch.setattr(src, "getproxies", lambda: {"https": "http://localhost:8000"})
    src._connection("www.ti.com", time.monotonic()+1)
    assert actions == [("localhost", 8000), ("8.8.8.8", 443), "www.ti.com"]


class _Response:
    def __init__(self, headers, body=b"document", status=200):
        self.data = io.BytesIO(body)
        self.sock = self
        self.headers = self
        self.attrs = headers
        self.status = status

    def settimeout(self, n):
        pass

    def get_content_type(self):
        return "text/plain"

    def request(self, *args, **kwargs):
        assert args[0] == "GET"
        assert set(kwargs["headers"]) == {"Host", "User-Agent", "Accept-Encoding"}

    def getheader(self, name, default=None):
        return self.attrs.get(name, default)

    def read1(self, amount):
        return self.data.read(amount)

    def getresponse(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def close(self):
        self.data.close()


def test_each_redirect_is_checked(monkeypatch):
    responses = [_Response({"Location": "/lit/vendor/part9.pdf"}, status=301),
                 _Response({"Location": "//unknown.example/doc"}, status=302)]
    seen = []

    def connect(host, deadline):
        seen.append(host)
        return responses.pop(0)

    monkeypatch.setattr(src, "_connection", connect)
    with pytest.raises(ValueError):
        src._download(PRODUCT, src._HOSTS)
    assert seen == ["www.ti.com", "www.ti.com"]
    responses.extend([_Response({"Location": PDF}, status=302), _Response({})])
    assert src._download(PRODUCT, src._HOSTS) == (PDF, "text/plain", b"document")


def test_size_encoding_and_type_limits(monkeypatch, tmp_path):
    for headers, body, n in (({"Content-Length": "1025"}, b"", 1024),
                             ({"Content-Length": "4"}, b"bad", 1024),
                             ({"Content-Encoding": "gzip"}, b"compressed", 1024), ({}, b"too long", 5)):
        response = _Response(headers, body)
        with pytest.raises(ValueError):
            src._read_body(response, response, time.monotonic()+1, n)
    s = src.Sources(tmp_path)
    for mime, data, url in (("application/octet-stream", b"DLL", PRODUCT),
                            ("text/plain", b"MZ" + b"x"*128, PRODUCT), ("text/html", PAGE, PDF),
                            ("text/html", b"<html><script>ignored()</script></html>", PRODUCT),
                            ("text/plain", b"abc\x00def", PRODUCT), ("application/pdf", b"error", PRODUCT)):
        _response(monkeypatch, body=data, mime=mime)
        with pytest.raises(ValueError):
            s.fetch(url)


def test_search_works_on_brand_new_product_and_does_not_send_query(monkeypatch, tmp_path):
    observed = []

    def index(url, *args, **kwargs):
        observed.append(url)
        if url == src._REGISTRY:
            data = ("https://github.com/adafruit/Driver_NEW987\n"
                    "https://github.com/not-a-publisher/Driver_NEW987")
        else:
            data = "<loc><![CDATA[https://www.ti.com/product/NEW987]]></loc>"
        return url, "text/plain", data.encode()

    monkeypatch.setattr(src, "_download", index)
    s = src.Sources(tmp_path)
    assert s.search("New987")[0]["url"].endswith("/adafruit/Driver_NEW987/HEAD/README.md")
    assert s.search("New987", domain="www.ti.com")[0]["url"] == "https://www.ti.com/product/NEW987"
    assert not any("new987" in u.lower() for u in observed)
    assert len(s.search("NEW987")) == 1
    before = len(observed)
    offline = src.Sources(tmp_path, online=False)
    assert offline.search("NEW987")[0]["url"].startswith("https://raw.githubusercontent.com/adafruit/")
    assert len(observed) == before


def test_pagination_official_links_and_metadata_escape(tmp_path, monkeypatch):
    symbols = "".join(f'<a href="/manual/doc{i}.pdf">Link {i}</a>' for i in range(130))
    _response(monkeypatch, ("<title>&lt;b&gt;Topic&lt;/b&gt;</title>" + symbols).encode())
    s = src.Sources(tmp_path, online=False)
    online = src.Sources(tmp_path)
    m = online.fetch(PRODUCT)
    assert "<" not in m["title"] and "Topic" in m["title"]
    page = s.read(m["id"], query="doc104")
    assert page["link_count"] == 130 and page["links"][0]["title"] == "Link 104"
    items, offset = [], 0
    while offset is not None:
        part = s.links(m["id"], offset=offset)
        assert len(json.dumps(part, ensure_ascii=False)) <= 6000
        offset = part["next_offset"]
        items.extend(part["links"])
    assert len(items) == 130 and len(set(i["url"] for i in items)) == 130


def test_user_domain_search_and_recorded_failure(tmp_path, monkeypatch):
    # A family pattern yields a hint, never a successful fetch by itself.
    s = src.Sources(tmp_path, online=False)
    assert s.search("INA123", domain="ti.com")[0]["host"] == "www.ti.com"
    assert s.search("INA123", domain="ti.com")[0]["state"] == "candidate"
    monkeypatch.setattr(src, "_connection", lambda h, d: _Response({}, status=404))
    with pytest.raises(ValueError, match="404"):
        src.Sources(tmp_path).fetch(PRODUCT)
    assert not list(tmp_path.glob("*.meta"))


def test_catalog_scope_and_cache_integrity(tmp_path, monkeypatch):
    origin = "https://www.ti.com/"
    label = "Mixed993"
    source = (f"<loc>{origin}{label}</loc>"
              f"<loc>https://external.example/{label}</loc>").encode()
    _response(monkeypatch, source, mime="application/xml")
    s = src.Sources(tmp_path)
    assert [r["url"] for r in s.search(label, domain="www.ti.com")] == [origin+label]
    for f in tmp_path.glob("*.index"):
        f.write_bytes(f.read_bytes().replace(b"Mixed993", b"Mixed994"))
    assert not any("Mixed994" in item["url"] for item in
                   src.Sources(tmp_path, online=False).search("Mixed994", domain="www.ti.com"))


def test_bad_metadata_does_not_look_like_verified_source(tmp_path, monkeypatch):
    _response(monkeypatch)
    s = src.Sources(tmp_path)
    m = s.fetch(PRODUCT)
    f = tmp_path/(m["id"]+".meta")
    old = f.read_bytes()
    f.write_bytes(old.replace(b"www.ti.com", b"www.st.com"))
    with pytest.raises(ValueError):
        s.verify(m["id"])
    with pytest.raises(ValueError):
        s.fetch(PRODUCT)
    f.write_bytes(old)
    body = tmp_path/(m["id"]+".source")
    body.write_bytes(b"changed")
    assert not any(r["state"] == "cached" for r in s.search("PART9"))


def test_official_repository_directory_is_not_an_executable(tmp_path, monkeypatch):
    payload = [
        dict(path="src/include.h", html_url="https://github.com/arduino/X/blob/main/src/include.h"),
        dict(path="src/run.exe", html_url="https://github.com/arduino/X/blob/main/src/run.exe"),
        dict(path="external", html_url="https://github.com/system-user/X/blob/main/src/inc.h"),
    ]
    _response(monkeypatch, json.dumps(payload).encode(), mime="application/json")
    s = src.Sources(tmp_path)
    doc = s.fetch("https://github.com/arduino/X/tree/main/src")
    assert doc["host"] == "api.github.com"
    assert s.read(doc["id"])["links"] == [dict(title="src/include.h",
                   url="https://raw.githubusercontent.com/arduino/X/main/src/include.h")]


def test_unicode_terms_keep_original_text_and_offset(tmp_path, monkeypatch):
    body = "ﬁ"*4700+"device on I²C bus"
    _response(monkeypatch, body.encode(), mime="text/plain")
    s = src.Sources(tmp_path)
    info = s.fetch(PRODUCT)
    page = s.read(info["id"], query="I2C")
    assert page["matches"] == 1 and "I²C" in page["text"]
    assert body[page["offset"]:page["next_offset"]] == page["text"]


def test_temporary_transport_failure_has_only_one_retry(tmp_path, monkeypatch):
    attempts = []
    replies = [_Response({}, status=503), _Response({}),
               _Response({}, status=403),
               _Response({}, status=502), _Response({}, status=502)]

    def connection(host, deadline):
        attempts.append(host)
        return replies.pop(0)

    monkeypatch.setattr(src, "_connection", connection)
    s = src.Sources(tmp_path)
    note = s.fetch(PRODUCT)
    assert attempts == ["www.ti.com"] * 2
    with pytest.raises(ValueError, match="403"):
        s.fetch(PRODUCT, refresh=True)
    assert len(attempts) == 3
    with pytest.raises(ValueError, match="502"):
        s.fetch(PRODUCT, refresh=True)
    assert len(attempts) == 5
    assert s.fetch(PRODUCT) == note



@pytest.mark.parametrize("tag",["2.1.8","v12.0.3","1.2025.12"])
def test_release_references_remain_bound_to_the_publisher(tag):
    root="https://github.com/arduino/Example/"
    api="https://api.github.com/repos/arduino/Example/contents/x?ref="+tag
    expected="https://raw.githubusercontent.com/arduino/Example/refs/tags/"+tag+"/x/sample.h"
    for url in (root+"blob/"+tag+"/x/sample.h",root+"blob/refs/tags/"+tag+"/x/sample.h",expected):
        assert src._canonical(url,src._HOSTS)==expected
    assert src._canonical(root+"tree/refs/tags/"+tag+"/x",src._HOSTS)==api
    assert src._canonical(api,src._HOSTS)==api


@pytest.mark.parametrize("ref",["beta","refs/heads/1.2.3","refs/pull/15","refs/tags/main",
                                 "1.2","v2.3.4-test","3.2.1&other=3","v１.2.3","abcdef0123456789"])
def test_rejects_nonrelease_references(ref):
    with pytest.raises(ValueError):
        src._canonical("https://raw.githubusercontent.com/arduino/Example/"+ref+"/src/data.h",src._HOSTS)
    with pytest.raises(ValueError):
        src._canonical("https://api.github.com/repos/arduino/Example/contents/src?ref="+ref,src._HOSTS)
