"""Read-only manufacturer documents for the local hardware library.

The model can request public part numbers or HTTPS documents, never a program,
file path or trust policy. The evidence ID binds the origin, original bytes
and extracted text. Documents stay private and are never run.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import http.client
import io
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import getproxies, proxy_bypass
from unicodedata import normalize

_MAX_FILE = 22 * 1024 * 1024
_MAX_TEXT = 12 * 1024 * 1024
_MAX_PAGES = 620
_MAX_LINKS = 750
_ID = re.compile("[0-9a-f]{24}")
_HOST = re.compile(r"(?=.{4,200}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_SECRET = re.compile(r"(?i)(?:\b(?:bearer|token|api[-_]?key|password|secret|authorization|private[-_]?key)\b|"
                     r"(?:gh[pousr]_|github_pat_|sk-|sess-)[a-z\d_-]{16,}|[a-z\d._+-]+@[a-z\d.-]+\.[a-z]{2,})")
_DOC_SUFFIX = {"md", "rst", "adoc", "txt", "yaml", "yml", "h", "hh", "hpp", "c", "cc", "cpp", "ino",
               "rs", "py", "properties", "csv", "tsv", "json", "toml", "xml", "pdf"}
# Exact, reviewed hosts. No wildcard for shared hosting or forums.
_HOSTS = frozenset("""
arduino.cc www.arduino.cc docs.arduino.cc content.arduino.cc downloads.arduino.cc store.arduino.cc
www.microchip.com microchip.com ww1.microchip.com onlinedocs.microchip.com developerhelp.microchip.com
www.renesas.com renesas.com
www.bosch-sensortec.com bosch-sensortec.com www.bosch-semiconductors.com
sensirion.com www.sensirion.com developer.sensirion.com
www.st.com st.com wiki.st.com
www.ti.com ti.com www.ti.com.cn software-dl.ti.com
www.analog.com analog.com docs.analog.com wiki.analog.com pdfserv.maximintegrated.com
datasheets.maximintegrated.com www.maximintegrated.com
www.nxp.com nxp.com mcuxpresso.nxp.com docs.nxp.com
www.rohm.com rohm.com fscdn.rohm.com www.rohm.co.jp
www.vishay.com vishay.com origin-www.vishay.com wwwlegacy.vishay.com
www.u-blox.com u-blox.com content.u-blox.com
www.tdk.com tdk.com product.tdk.com invensense.tdk.com www.invensense.com www.te.com
invensense.com www.invensense.tdk.com
omnipresense.com www.omnipresense.com
www.sparkfun.com sparkfun.com cdn.sparkfun.com cdn-shop.adafruit.com
learn.sparkfun.com docs.sparkfun.com
www.adafruit.com adafruit.com learn.adafruit.com cdn-learn.adafruit.com cdn.adafruit.com
www.seeedstudio.com seeedstudio.com wiki.seeedstudio.com files.seeedstudio.com
files.seeedstudio.cn download.seeedstudio.com
www.waveshare.com waveshare.com files.waveshare.com www.waveshare.net
www.raspberrypi.com raspberrypi.com datasheets.raspberrypi.com www.raspberrypi.org
docs.espressif.com www.espressif.com espressif.com documentation.espressif.com
www.nordicsemi.com docs.nordicsemi.com infocenter.nordicsemi.com
www.silabs.com docs.silabs.com www.infineon.com www.onsemi.com www.diodes.com
www.amphenol-sensors.com www.ams.com ams.com ams-osram.com look.ams-osram.com
www.allegromicro.com www.murata.com www.honeywell.com prod-edam.honeywell.com
www.melexis.com www.kionix.com www.simcom.com en.simcom.com www.quectel.com
www.dfrobot.com wiki.dfrobot.com image.dfrobot.com www.pololu.com support.pololu.com
docs.m5stack.com static-cdn.m5stack.com www.m5stack.com m5stack.com www.winsen-sensor.com
www.hi-link.com hlktech.net
www.osram.com www.sensata.com product.torexsemi.com www.wch.cn www.wch-ic.com
www.pjrc.com www.robotis.us emanual.robotis.com www.optosupply.com
docs.zephyrproject.org docs.platformio.org docs.circuitpython.org
docs.micropython.org www.arm.com developer.arm.com arm-software.github.io
github.com raw.githubusercontent.com api.github.com
""".split())
_ORGS = frozenset("""
arduino arduino-libraries arduino-firmware m5stack
microchip-mplab-harmony microchip-pic-avr-examples microchiptech
renesas renesas-arduino boschsensortec sensirion stm32duino stmicroelectronics
texasinstruments analogdevicesinc maxim-integrated-products nxp-mcuxpresso nxp
rohmsemiconductor u-blox tdkinvensense omnipresense sparkfun
adafruit seeed-studio seeeddocument waveshareteam raspberrypi espressif
nordicsemiconductor siliconlabs infineon dfrobot pololu paulstoffregen
zephyrproject-rtos arm-software platformio micropython
""".split())
_GITHUB = "raw.githubusercontent.com"
_API = "api.github.com"
_PATH_REF = {"master", "main", "HEAD", "develop", "gh-pages"}
_RELEASE_REF = re.compile(r"v?[0-9]{1,5}(?:\.[0-9]{1,5}){2}", re.ASCII)
_ALLOWED_QUERY = {"lang", "language", "locale", "v", "ver", "version", "rev", "id", "docid",
                  "page", "file", "product", "format", "partnumber", "dl", "download"}


def _digest(b: bytes) -> str:
    return sha256(b).hexdigest()


def _encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _short(value, limit=150):
    return _CONTROL.sub("", " ".join(str(value).split())).replace("<", "‹").replace(">", "›")[:limit]


def _hosts(extra):
    accepted = set(_HOSTS)
    for value in extra:
        value = value.strip().lower()
        if not value:
            continue
        if (not _HOST.fullmatch(value) or value.endswith((".localhost", ".local", ".internal", ".test"))
                or value.startswith("xn--") or ".xn--" in value):
            raise ValueError("附加资料域必须是完整的公开官网域名，不能含路径、端口或通配符。")
        accepted.add(value)
    return frozenset(accepted)


def _public_ref(ref):
    return ref in _PATH_REF or bool(_RELEASE_REF.fullmatch(ref))


def _repo(host, path, query):
    """Only publisher-owned repo files, never uploads, reviews, forks or PRs."""
    pieces = path.strip("/").split("/")
    if host == _API:
        if len(pieces) < 4 or pieces[0] != "repos":
            raise ValueError("只读官方仓库目录。")
        owner, repo = pieces[1:3]
        rest = pieces[3:]
        if rest[0] == "contents":
            if query and not (query.startswith("ref=") and _public_ref(query[4:])):
                raise ValueError("只支持官方仓库的公开分支或三段式发行版本。")
        elif not (len(rest) == 3 and rest[:2] == ["git", "trees"] and _public_ref(rest[2])
                  and query in {"", "recursive=1"}):
            raise ValueError("只支持官方仓库的目录和文件树。")
    else:
        if len(pieces) < 2:
            raise ValueError("需要完整仓库名称。")
        owner, repo = pieces[:2]
        if query and query not in ("raw=true", "raw=1"):
            raise ValueError("只读公开原始文件，不能传递凭据或额外参数。")
        if host == "github.com":
            if len(pieces) == 2:
                pieces += ["HEAD", "README.md"]
            elif len(pieces) > 3 and pieces[2] in ("raw", "blob", "tree"):
                if pieces[3:5] == ["refs", "tags"] and len(pieces) >= 6 and _RELEASE_REF.fullmatch(pieces[5]):
                    del pieces[3:5]
                if pieces[2] == "tree":
                    new = "/repos/" + owner + "/" + repo + "/contents"
                    if pieces[4:]:
                        new += "/" + "/".join(pieces[4:])
                    return _repo(_API, new, "ref=" + pieces[3])
                pieces.pop(2)
            else:
                raise ValueError("只读 GitHub 官方项目、目录或原始文档。")
        if pieces[2:4] == ["refs", "heads"] and len(pieces) >= 5 and pieces[4] in _PATH_REF:
            del pieces[2:4]
        elif pieces[2:4] == ["refs", "tags"] and len(pieces) >= 5 and _RELEASE_REF.fullmatch(pieces[4]):
            del pieces[2:4]
        if len(pieces) < 4 or not _public_ref(pieces[2]):
            raise ValueError("请使用官方仓库公开分支、三段式发行版本或厂商原始文档。")
        if _RELEASE_REF.fullmatch(pieces[2]):
            # Resolve explicitly as a tag, not a possibly identically named branch.
            pieces[2:2] = ["refs", "tags"]
        if pieces[-1].lower().rsplit(".", 1)[-1] not in _DOC_SUFFIX:
            raise ValueError("仓库只读文档、PDF 或源文本。")
        host, path, query = _GITHUB, "/" + "/".join(pieces), ""
    if (owner.casefold() not in _ORGS or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repo)
            or repo.lower().endswith(".git")):
        raise ValueError("仓库的发布组织不在官方来源名单中，请使用厂商官网。")
    return host, path, query


def _canonical(url, hosts):
    if (not isinstance(url, str) or not 8 < len(url) <= 1000 or _CONTROL.search(url)
            or "\\" in url or not url.lower().startswith("https://")):
        raise ValueError("仅接收完整的公开 HTTPS 资料链接。")
    try:
        u = urlsplit(url)
        host = u.hostname
        if not host or not host.isascii() or u.netloc.lower() not in {host, host+":443"}:
            raise ValueError
        path = unquote(u.path or "/", errors="strict")
    except (ValueError, UnicodeError) as exc:
        raise ValueError("资料域名格式不正确，不能携带用户信息或指定端口。") from exc
    if host not in hosts:
        raise ValueError("非受信资料域，请使用厂家官网或由本机用户核对并仅授权准确域名。")
    if ("//" in path or "\\" in path or re.search(r"[%?:#@<>|{}]", path) or _CONTROL.search(path)
            or set(path.split("/")) & {".", ".."} or _SECRET.search(path)
            or any(len(x) > 180 for x in path.split("/"))):
        raise ValueError("拒绝模糊的资料路径或含敏感信息的请求。")
    q = u.query
    if host in {"github.com", _GITHUB, _API}:
        host, path, q = _repo(host, path, q)
    elif q:
        if len(q) > 128 or _SECRET.search(q):
            raise ValueError("只支持公开文档参数。")
        for pair in q.split("&"):
            key, _, value = pair.partition("=")
            if key.lower() not in _ALLOWED_QUERY or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", value):
                raise ValueError("移除账户、跟踪及其他非资料参数后重试。")
    if re.search(r"(?i)\.(?:exe|dll|sys|com|wm[az]|ps1|sh|zip|tgz|gz|rar|7z|msi|bin|elf|"
                 r"hex|uf2|js|mjs|vbs|cmd|bat|docx?|xlsx?|pptx?|png|jpe?g|gif|svg|webp|mp[34])$", path):
        raise ValueError("仅可读取文档、PDF 和源文本。")
    value = "https://" + host + quote(path, safe="/-._~!$'()*+,;=") + ("?" + q if q else "")
    if len(value) > 1000:
        raise ValueError("资料地址过长。")
    return value


class _Transient(ValueError):
    """Idempotent GET only. Never retry rejected credentials or trust checks."""


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(left, 14)


def _resolve(host, deadline):
    # DNS may outlive the socket timeout on some platforms.
    ips, done = [], threading.Event()

    def lookup():
        try:
            ips.extend(ipaddress.ip_address(r[4][0]) for r in
                       socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except (OSError, ValueError):
            pass
        finally:
            done.set()

    threading.Thread(target=lookup, daemon=True, name="BenchLab-DNS").start()
    if not done.wait(_remaining(deadline)):
        raise TimeoutError
    if not ips:
        raise ValueError(f"未能解析 {host}，请检查 DNS 或改用其他官方资料。")
    if any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
           or getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
           or getattr(ip, "teredo", None) for ip in ips):
        raise ValueError("资料域名解析到非公共地址，连接已停止。")
    return sorted(set(ips), key=lambda x: x.version)


def _connection(host, deadline):
    """Pin a checked IP, including for CONNECT. TLS still verifies the real host."""
    addresses = _resolve(host, deadline)
    proxy = getproxies().get("https")
    endpoint = None
    if proxy and not proxy_bypass(host):
        try:
            p = urlsplit(proxy)
            if (p.scheme != "http" or p.username is not None or p.password is not None
                    or p.path not in ("", "/") or not p.hostname or p.query or p.fragment):
                raise ValueError
            endpoint = p.hostname, p.port or 80
        except ValueError:
            raise ValueError("仅支持未携带凭据的本机 HTTP CONNECT 代理或直接访问。") from None
    context = ssl.create_default_context()
    for ip in addresses[:2]:
        target = str(ip)
        con = http.client.HTTPConnection(*(endpoint or (target, 443)), timeout=_remaining(deadline))
        try:
            if endpoint:
                con.set_tunnel(target if ip.version == 4 else f"[{target}]", 443)
            con.connect()
            con.sock.settimeout(_remaining(deadline))
            con.sock = context.wrap_socket(con.sock, server_hostname=host)
            con.auto_open = 0
            return con
        except ssl.SSLCertVerificationError:
            con.close()
            raise ValueError(f"{host} 的 TLS 证书校验失败。请核对系统时间和网络证书，未关闭验证。") from None
        except (OSError, http.client.HTTPException):
            con.close()
    raise _Transient(f"无法安全访问 {host}，请检查网络或代理设置，或更换厂商官方链接。")


def _read_body(response, sock, deadline, limit):
    length = response.getheader("Content-Length")
    if length is not None and (not length.isdigit() or len(length) > 10 or int(length) > limit):
        raise ValueError("文件长度异常或已超限。请改用较小的原厂资料。")
    if response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("不接受压缩传输。请选择厂商直接提供的文本或 PDF。")
    data = bytearray()
    while True:
        sock.settimeout(_remaining(deadline))
        buf = response.read1(min(65536, limit - len(data) + 1))
        if not buf:
            break
        data.extend(buf)
        if len(data) > limit:
            raise ValueError("资料超过下载上限。")
        if length and len(data) == int(length):
            break
    if not data or (length and len(data) != int(length)):
        raise ValueError("文件为空或下载不完整，未加入资料库。")
    return bytes(data)


def _download(url, hosts, timeout=48, limit=_MAX_FILE):
    deadline = time.monotonic() + timeout
    try:
        return _request(url, hosts, deadline, limit)
    except _Transient:
        if deadline - time.monotonic() < 6:
            raise
        time.sleep(.18)
        return _request(url, hosts, deadline, limit)


def _request(url, hosts, deadline, limit):
    seen = set()
    for _ in range(5):
        url = _canonical(url, hosts)
        if url in seen:
            raise ValueError("官网重定向形成循环，请改用最终的官方资料地址。")
        seen.add(url)
        u = urlsplit(url)
        target = u.path + ("?" + u.query if u.query else "")
        con = None
        try:
            con = _connection(u.hostname, deadline)
            sock = con.sock
            sock.settimeout(_remaining(deadline))
            con.request("GET", target, headers={"Host": u.hostname,
                        "User-Agent": "BenchLab-Sources/1.0", "Accept-Encoding": "identity"})
            with con.getresponse() as r:
                if r.status in (301, 302, 303, 307, 308):
                    redirect = r.getheader("Location") or ""
                    if not redirect or _CONTROL.search(redirect):
                        raise ValueError("重定向地址不完整。")
                    url = urljoin(url, redirect)
                    continue
                if r.status != 200:
                    reason = {401: "请改用无需登录的公开文档。", 403: "访问受限，尝试厂商其他官方站点。",
                              404: "地址已失效，请先查看产品页的 PDF 或仓库链接。",
                              429: "官方站点请求过多，稍后重试或复用离线资料。"}
                    error = _Transient if r.status in (408, 502, 503, 504) else ValueError
                    raise error(f"{u.hostname} 返回 HTTP {r.status}。"
                                + reason.get(r.status, "请检查官方站点可用性或换用其他官方资料。"))
                return url, r.headers.get_content_type(), _read_body(r, sock, deadline, limit)
        except (OSError, http.client.HTTPException):
            raise _Transient(f"读取 {u.hostname} 超时或中断，请稍后重试。") from None
        finally:
            if con:
                con.close()
    raise ValueError("网页重定向次数过多，请选择直接的官方文档。")


class _Page(HTMLParser):
    """Extract visible text, table boundaries and links, never render or run HTML."""
    skip = {"script", "style", "noscript", "template", "svg", "iframe", "object", "canvas"}
    breaks = {"br", "hr", "h1", "h2", "h3", "h4", "h5", "p", "div", "li", "section", "tr", "pre"}

    def __init__(self):
        super().__init__()
        self.title, self.hidden, self.text, self.links = [], [], [], []
        self.in_title = False
        self.anchor = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in self.breaks:
            self.text.append("\n")
        if tag == "title":
            self.in_title = True
        if tag == "a":
            self.anchor = dict(attrs).get("href")
            self.label = [dict(attrs).get("title") or ""]
        if tag in {"td", "th"}:
            self.text.append("\t")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in self.breaks:
            self.text.append("\n")
        if tag == "title":
            self.in_title = False
        if tag == "a" and self.anchor:
            self.links.append((self.anchor, " ".join(self.label)))
            self.anchor = None

    def handle_data(self, data):
        if self.hidden:
            return
        value = " ".join(data.split())
        if value:
            self.text.append(value + " ")
            if self.in_title:
                self.title.append(value)
            if self.anchor:
                self.label.append(value)


def _clean_text(text):
    return "\n".join(_CONTROL.sub("", line.replace("\t", "   ")).rstrip() for line in text.splitlines())


def _repodir(url, body):
    """Reduce a GitHub directory response to filenames and canonically checked links."""
    try:
        data = json.loads(body)
        parts = urlsplit(url).path.split("/")
        links = []
        if isinstance(data, dict) and "tree" in data:
            base = f"https://{_GITHUB}/{parts[2]}/{parts[3]}/{parts[-1]}/"
            for row in data["tree"]:
                if row["type"] == "blob" and row["path"].lower().rsplit(".", 1)[-1] in _DOC_SUFFIX:
                    links.append((base + row["path"], row["path"]))
        else:
            for row in (data if isinstance(data, list) else [data]):
                links.append((row.get("download_url") or row.get("html_url"), row["path"]))
        return "\n".join(s for _, s in links), links
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError):
        raise ValueError("官方目录格式已更改，请改用具体文档地址。") from None


def _document(b, url, mime):
    if urlsplit(url).hostname == _API:
        body, links = _repodir(url, b)
        return "", [body], links
    if b"\x00" in b[:8192] or b.startswith((b"MZ", b"PK\x03\x04", b"\x7fELF")):
        raise ValueError("响应是二进制文件，不能作为资料。")
    if mime not in ("text/plain", "text/html", "text/markdown", "text/x-markdown", "text/csv",
                    "application/json", "application/xml", "text/xml", "application/xhtml+xml",
                    "text/x-c", "text/x-c++", "text/x-python", "text/x-csrc", "text/x-c++src"):
        raise ValueError("该响应既不是 PDF，也不是受支持的文本格式。")
    try:
        text = b.decode("utf-8-sig")
    except UnicodeError:
        if b"charset=gb" in b[:2048].lower():
            text = b.decode("gb18030", "replace")
        elif b"charset=iso-8859-1" in b[:2048].lower():
            text = b.decode("iso-8859-1")
        else:
            raise ValueError("原文编码无法确定，请改用 UTF-8 文本或数据手册 PDF。") from None
    if mime in ("text/html", "application/xhtml+xml"):
        page = _Page()
        page.feed(text)
        page.close()
        title = " ".join(page.title)
        if re.search(r"(?i)access denied|attention required|just a moment|robot check|captcha|"
                     r"404 (?:page |file )?not found|error 404|page not found|访问受限", title):
            raise ValueError("官方网站仅返回拦截页或错误页，不能作为资料。")
        visible = "\n".join(s.strip() for s in "".join(page.text).splitlines() if s.strip())
        return title, [_clean_text(visible)], page.links
    links = []
    if mime in ("application/xml", "text/xml"):
        links.extend((u, "") for u in _locations(text))
    for label, link in re.findall(r"\[([^\]\n]{1,130})\]\(([^)\s]{1,700})\)", text):
        links.append((link, label))
    for link in re.findall(r"""https://[^\s<>()[\]"']{1,700}""", text):
        links.append((link.rstrip(",."), ""))
    return "", [_clean_text(text)], links


def _pdf_records(raw):
    # pypdf is part of the core profile. Avoid external viewers and optional rendering tools.
    from pypdf import PdfReader
    logging.disable(logging.WARNING)
    pdf = PdfReader(io.BytesIO(raw), strict=False)
    if pdf.is_encrypted:
        from pypdf.constants import UserAccessPermissions
        if not pdf.user_access_permissions or UserAccessPermissions.EXTRACT not in pdf.user_access_permissions:
            raise PermissionError
    if not 0 < len(pdf.pages) <= _MAX_PAGES:
        raise ValueError("PDF 页数超限。")
    result, links, total = [], [], 0
    for page in pdf.pages:
        try:
            text = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False,
                                     layout_mode_strip_rotated=False)
        except Exception:
            text = ""
        if not text.strip():
            text = page.extract_text() or ""
        text = re.sub(r"[ \t]{3,}", "  ", _clean_text(text))
        total += len(text.encode())
        if total > _MAX_TEXT:
            raise ValueError("PDF 可提取文字过多。")
        result.append(text)
        if len(links) < _MAX_LINKS:
            try:
                for annotation in (page.get("/Annots") or [])[:200]:
                    action = annotation.get_object().get("/A")
                    if action and action.get_object().get("/S") == "/URI":
                        links.append((str(action.get_object()["/URI"])[:900], ""))
            except Exception:
                pass
    return [_short(pdf.metadata.title if pdf.metadata and pdf.metadata.title else ""), result, links]


def _pdf(b):
    """Parse outside the application process with no GUI or external document handler."""
    from .config import PYTHON
    # No inherited model/service credentials are needed for a local PDF reader.
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL"}}
    try:
        proc = subprocess.run([str(PYTHON), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), "--pdf"],
                              input=b, timeout=80, capture_output=True, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("数据手册解析超时，请换用更短的原厂文档。") from None
    if proc.returncode == 3:
        raise ValueError("原文限制文字提取。请换用官网公开网页版、厂商平台无关驱动或寄存器头文件。")
    if proc.returncode == 4:
        raise ValueError("未能限制文档解析进程的资源。请检查本机进程策略，或使用官方网页。")
    if proc.returncode or len(proc.stdout) > _MAX_TEXT * 2:
        raise ValueError("PDF 解析失败。请检查 pypdf 是否安装、文档是否完整且未加密，"
                         f"最多 {_MAX_PAGES} 页。")
    return json.loads(proc.stdout)


def _rank(title):
    text = title.lower()
    return (10 * bool(re.search(r"data[-_ ]?sheet|\bds\b|[-_]ds[-_]|specification|数据手册", text))
            + 7 * bool(re.search(r"pinout|schematic|register|manual|protocol|接口|引脚", text))
            + 3 * (".pdf" in text) - 4 * bool(re.search(r"certifi|rohs|reach|compliance", text)))


def _links(url, links, hosts):
    valid = {}
    for target, label in links[:12000]:
        if not target or target.startswith("#"):
            continue
        try:
            address = _canonical(urljoin(url, target), hosts)
        except (TypeError, ValueError):
            continue
        if address != url:
            title = _short(label or unquote(urlsplit(address).path).strip("/").rsplit("/", 1)[-1], 112)
            if address not in valid or len(title) > len(valid[address]):
                valid[address] = title
    order = sorted(valid, key=lambda k: -_rank(valid[k] + " " + k))
    return [{"url": u, "title": valid[u]} for u in order[:_MAX_LINKS]]


def _check_file(path, directory=False):
    info = path.lstat()
    right_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not right_type or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not directory and info.st_nlink > 1)):
        raise ValueError("资料目录含非普通文件或链接，已拒绝读写。")


def _load(path, cap):
    _check_file(path)
    with path.open("rb") as stream:
        blob = stream.read(cap + 1)
    if len(blob) > cap:
        raise ValueError("缓存文件大小超限。")
    return blob


def _write(path, content):
    from .fsops import replace_file
    try:
        _check_file(path)
    except FileNotFoundError:
        pass
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as f:
        f.write(content)
    try:
        replace_file(Path(f.name), path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def _identity(info):
    # Reading the same URL and bytes again need not invalidate old citations.
    fields = {k: v for k, v in info.items() if k not in ("id", "accessed")}
    return _digest(_encode(fields))[:24]


_WRITE_LOCK = threading.RLock()
_READ_LOCKS = tuple(threading.Lock() for _ in range(128))


def _request_lock(url):
    # Coalesce requests for a datasheet shared by several model roles.
    return _READ_LOCKS[int(_digest(url.encode())[:4], 16) % len(_READ_LOCKS)]


class Sources:
    """Local, versioned documents. Only the trusted application supplies root and hosts."""
    def __init__(self, root: Path, *, online=True, trusted_hosts=()):
        self.root = Path(root).absolute()
        self.online = online
        self.hosts = _hosts((*trusted_hosts, *os.getenv("BENCHLAB_VENDOR_HOSTS", "").split(",")))
        self._check_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self._check_root()

    def _check_root(self):
        if self.root.resolve() != self.root:
            raise ValueError("请使用独立、无跳转的资料缓存目录。")
        if self.root.exists():
            _check_file(self.root, True)

    def _alias(self, url):
        return self.root / (_digest(url.encode()) + ".latest")

    def _metadata(self, id):
        if not isinstance(id, str) or not _ID.fullmatch(id):
            raise ValueError("资料编号格式不正确，请使用 fetch 返回的编号。")
        self._check_root()
        try:
            info = json.loads(_load(self.root / (id+".meta"), 10000))
            if (set(info) != {"id", "sha256", "original_url", "url", "host", "pages", "mime", "bytes",
                              "accessed", "title", "text_sha256"} or _identity(info) != id or info["id"] != id
                    or _canonical(info["url"], self.hosts) != info["url"]
                    or _canonical(info["original_url"], self.hosts) != info["original_url"]
                    or urlsplit(info["url"]).hostname != info["host"]
                    or not isinstance(info["pages"], int) or not 0 < info["pages"] <= _MAX_PAGES
                    or not datetime.fromisoformat(info["accessed"]).tzinfo):
                raise ValueError
            return info
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            raise ValueError("找不到完整可信的资料记录，请核对编号、官方域和缓存目录。") from None

    def _verified(self, id):
        info = self._metadata(id)
        try:
            raw = _load(self.root / (id+".source"), _MAX_FILE)
            blob = _load(self.root / (id+".extract"), 2*_MAX_TEXT)
            if (_digest(raw) != info["sha256"] or len(raw) != info["bytes"]
                    or _digest(blob) != info["text_sha256"]):
                raise ValueError
            data = json.loads(blob)
            if (type(data["pages"]) is not list or len(data["pages"]) != info["pages"]
                    or any(not isinstance(v, str) for v in data["pages"])
                    or type(data["links"]) is not list or len(data["links"]) > _MAX_LINKS
                    or any(not isinstance(row.get("title"), str) or not isinstance(row.get("url"), str)
                           for row in data["links"])):
                raise ValueError
            return info, data
        except (OSError, AttributeError, KeyError, TypeError, ValueError, RecursionError):
            raise ValueError("原文或摘录校验失败。保留原记录，请联网显式刷新官方资料。") from None

    def verify(self, id: str) -> dict:
        """Revalidate both artifacts without fetching anything, even when online."""
        return self._verified(id)[0]

    def fetch(self, url: str, *, refresh=False) -> dict:
        original = _canonical(url, self.hosts)
        with _request_lock(original):
            return self._fetch(original, refresh)

    def _fetch(self, original, refresh):
        self._check_root()
        pointer = self._alias(original)
        if not refresh:
            try:
                info = self.verify(_load(pointer, 24).decode("ascii"))
            except FileNotFoundError:
                pass
            else:
                if info["original_url"] != original:
                    raise ValueError("资料索引与原链接不一致，请联网显式刷新。")
                return info
        if not self.online:
            raise ValueError("当前处于离线模式，不能下载或刷新该资料。可先校验已有资料。")
        final, mime, raw = _download(original, self.hosts)
        path = urlsplit(final).path
        if raw.startswith(b"%PDF-") and mime in {"application/pdf", "application/octet-stream",
                                                "binary/octet-stream", "application/x-pdf"}:
            title, pages, links = _pdf(raw)
            mime = "application/pdf"
        elif path.lower().endswith(".pdf") or mime == "application/pdf":
            raise ValueError("官方链接未返回有效 PDF，请核对实际文档地址。")
        else:
            title, pages, links = _document(raw, final, mime)
        title = _short(title or unquote(path.strip("/").rsplit("/", 1)[-1]) or urlsplit(final).hostname)
        if not pages or not any(p.strip() for p in pages):
            raise ValueError("没有提取到可读文字，扫描件或动态页面不能作为可校验摘录。")
        blob = _encode({"pages": pages, "links": _links(final, links, self.hosts)})
        if len(blob) > 2*_MAX_TEXT or sum(len(p.encode()) for p in pages) > _MAX_TEXT:
            raise ValueError("文字超限，请选取更小的原厂资料。")
        info = dict(title=title, original_url=original, url=final, host=urlsplit(final).hostname,
                    mime=mime, pages=len(pages), bytes=len(raw), accessed=_utc(),
                    sha256=_digest(raw), text_sha256=_digest(blob))
        id = info["id"] = _identity(info)
        with _WRITE_LOCK:
            self._check_root()
            try:
                info = self.verify(id)
            except ValueError:
                _write(self.root / (id+".source"), raw)
                _write(self.root / (id+".extract"), blob)
                _write(self.root / (id+".meta"), _encode(info))
                info = self.verify(id)
            _write(pointer, id.encode())
        return info

    def read(self, id: str, page: int = 1, query: str = "", offset: int = 0) -> dict:
        """PDF pages start at 1. For text the line numbers refer to the extracted file."""
        info, data = self._verified(id)
        if (type(page) is not int or not 1 <= page <= info["pages"] or type(offset) is not int or offset < 0
                or not isinstance(query, str) or len(query) > 96 or _CONTROL.search(query)):
            raise ValueError(f"合法页为 1–{info['pages']}，偏移从 0 起，关键词不超过 96 字符。")
        query = query.strip()
        pages = data["pages"]
        hits = {}
        if query:
            normalized = normalize("NFKC", query)
            pat = re.compile(r"\s+".join(map(re.escape, normalized.split())), re.I)
            for num, line in enumerate(pages, 1):
                found = pat.search(line)
                if found:
                    hits[num] = found.start()
                elif not line.isascii():
                    # Map a search hit such as I2C in I²C to the original text.
                    normalized_line = normalize("NFKC", line)
                    found = pat.search(normalized_line)
                    if found:
                        low, high = 0, len(line)
                        if len(normalized_line) == high:
                            low = found.start()
                        else:
                            while low < high:
                                mid = (low + high) // 2
                                if len(normalize("NFKC", line[:mid])) < found.start():
                                    low = mid + 1
                                else:
                                    high = mid
                        hits[num] = low
            if hits and page not in hits and not offset:
                page = next(iter(hits))
            if not offset and page in hits:
                offset = max(0, hits[page] - 380)
        body = pages[page-1]
        if offset > len(body):
            raise ValueError(f"本页只有 {len(body)} 个字符，请缩小偏移。")
        links = data["links"]
        if query:
            links.sort(key=lambda l: not pat.search(l["url"]+" "+l["title"]))
        pane = dict(id=id, url=info["url"], title=info["title"], sha256=info["sha256"],
                    page=page, pages=len(pages), offset=offset, matched_pages=list(hits)[:36],
                    matches=len(hits), line_start=1+body.count("\n", 0, offset),
                    page_length=len(body), link_count=len(links), links=[], trust="evidence_only")
        spare = 5620 - len(json.dumps(pane, ensure_ascii=False))
        for item in links[:18]:
            n = len(json.dumps(item, ensure_ascii=False)) + 2
            if spare - n < 2100:
                continue
            pane["links"].append(item)
            spare -= n
        end = min(len(body), offset+spare)
        while len(json.dumps(body[offset:end], ensure_ascii=False)) > spare:
            end -= max(1, (end-offset)//10)
        pane.update(text=body[offset:end], line_end=pane["line_start"]+body.count("\n", offset, end),
                    next_offset=end if end < len(body) else None)
        return pane

    def links(self, id: str, query: str = "", offset: int = 0) -> dict:
        """Continue beyond the high-priority links returned with an excerpt."""
        _, data = self._verified(id)
        if type(offset) is not int or offset < 0 or not isinstance(query, str) or len(query) > 96:
            raise ValueError("链接偏移从 0 起，关键词不超过 96 字符。")
        links = [l for l in data["links"] if query.lower() in (l["url"]+" "+l["title"]).lower()]
        chunk = []
        for item in links[offset:]:
            if len(json.dumps(chunk+[item], ensure_ascii=False)) >= 5700:
                break
            chunk.append(item)
        end = offset+len(chunk)
        return dict(id=id, offset=offset, count=len(links), links=chunk,
                    next_offset=end if end < len(links) else None)

    def search(self, query: str, *, domain: str = "") -> list[dict]:
        return _search(self, query, domain)


def _locations(text):
    for loc in re.findall(r"(?i)<loc>\s*(?:<!\[CDATA\[)?(https://[^\s<\]]{4,850})(?:\]\]>)?\s*</loc>", text):
        yield unescape(loc)


def _limit_reader():
    memory = 640 * 1024 * 1024
    if os.name != "nt":
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        return
    # A private, unnamed Job Object for this one parser process. Keep its
    # handle for the lifetime of this short-lived worker. No parent changes.
    import ctypes as c
    from ctypes.wintypes import HANDLE, DWORD

    class Basic(c.Structure):
        _fields_ = [("user_time", c.c_longlong), ("job_time", c.c_longlong), ("flags", DWORD),
                    ("minimum", c.c_size_t), ("maximum", c.c_size_t), ("active", DWORD),
                    ("mask", c.c_size_t), ("priority", DWORD), ("scheduling", DWORD)]

    class Extended(c.Structure):
        _fields_ = [("basic", Basic), ("io_counters", c.c_ulonglong*6), ("process_memory", c.c_size_t),
                    ("job_memory", c.c_size_t), ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]

    win = c.WinDLL("kernel32")
    win.CreateJobObjectW.restype = HANDLE
    win.GetCurrentProcess.restype = HANDLE
    win.SetInformationJobObject.argtypes = (HANDLE, c.c_int, c.c_void_p, DWORD)
    win.AssignProcessToJobObject.argtypes = (HANDLE, HANDLE)
    limit = Extended()
    limit.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limit.process_memory = memory
    job = win.CreateJobObjectW(None, None)
    if not (job and win.SetInformationJobObject(job, 9, c.byref(limit), c.sizeof(limit))
            and win.AssignProcessToJobObject(job, win.GetCurrentProcess())):
        raise OSError("PDF worker could not establish its memory limit.")


def _pdf_worker():
    try:
        _limit_reader()
    except (OSError, ImportError, ValueError):
        return 4
    try:
        data = sys.stdin.buffer.read(_MAX_FILE+1)
        if not data.startswith(b"%PDF-") or len(data) > _MAX_FILE:
            return 2
        extracted = _encode(_pdf_records(data))
        if len(extracted) > 2*_MAX_TEXT:
            return 2
        sys.stdout.buffer.write(extracted)
    except PermissionError:
        return 3
    except Exception:
        return 1
    return 0


# Fixed public catalog requests, local matching. Never submit a user prompt to
# a third-party search service or follow an instruction in a catalog.
_REGISTRY = "https://raw.githubusercontent.com/arduino/library-registry/main/repositories.txt"
_CATALOGS = (
    (r"arduino|nano|mkr|zero|uno|samd|due|portenta|nicla|giga|opta|板卡|主控",
     "https://docs.arduino.cc/llms.txt"),
    (r"bosch|bm[aehipx]|bh[iay]|bno|bmm|bsec|imu|pressure|气压|惯性|加速|湿度|环境",
     "https://www.bosch-sensortec.com/llms.txt"),
    (r"sensirion|sht|sdp|stc|sgp|sfm|scd|sen[0-9]|sps|sts[0-9]|co2|空气|气体|温湿度|湿度",
     "https://sensirion.com/sitemap.xml"),
    (r"omnipresense|ops[0-9]|doppler|radar|测速|多普勒|雷达",
     "https://omnipresense.com/product-sitemap.xml"),
    (r"ublox|u-blox|gnss|gps|neo|zed|max-m|timing|定位|卫星|导航",
     "https://www.u-blox.com/en/sitemap.xml"),
    (r"seeed|grove|xiao|毫米波|雷达", "https://wiki.seeedstudio.com/sitemap.xml"),
    (r"waveshare|微雪|epaper|墨水屏", "https://www.waveshare.com/sitemap.xml"),
    (r"sparkfun|qwiic", "https://www.sparkfun.com/sitemap.xml"),
    (r"adafruit|feather|qt py|itsybitsy", "https://learn.adafruit.com/llms-full.txt"),
)
_HINTS = (
    (r"(?:ina|tmp|ads|dac|opa|bq|drv|tlv|tca|lm|tps|msp|opt|hdc|pca|pga)\d",
     "https://www.ti.com/lit/ds/symlink/{lo}.pdf"),
    (r"(?:stm|st[sw]|lps|lis|lsm|ism|iis|ldl|vl|hts|ilps|l\d|stts|asm)\w*\d",
     "https://www.st.com/resource/en/datasheet/{lo}.pdf"),
    (r"(?:lps|lis|lsm|ism|iis|hts|ilps|stts|asm)\w*\d",
     "https://raw.githubusercontent.com/STMicroelectronics/{lo}-pid/HEAD/{lo}_reg.h"),
    (r"(?:ad|ds|lt|ltc|max|hmc|ade|adx|adr)\w*\d|op\d",
     "https://www.analog.com/media/en/technical-documentation/data-sheets/{up}.pdf"),
    (r"(?:ad|ds|lt|ltc|max|hmc|ade|adx|adr)\w*\d|op\d", "https://www.analog.com/en/products/{lo}.html"),
    (r"(?:at|sam|pic|mcp|avr|dspic|lan)\w*\d", "https://www.microchip.com/en-us/product/{up}"),
    (r"(?:pc[af]|tca|fx|mma|nxp|mfrc|pn|ntag|mpl|lpc|mcx)\w*\d",
     "https://www.nxp.com/docs/en/data-sheet/{up}.pdf"),
    (r"(?:sht|sts|sgp|sdp|stc|sfm|scd|sen|sps)\w*\d", "https://sensirion.com/products/catalog/{up}"),
    (r"ra\d", "https://www.renesas.com/en/document/dst/{lo}-group-datasheet"),
    (r"(?:mpu|icm)-?\d", "https://invensense.tdk.com/products/motion-tracking/6-axis/{lo}/"),
    (r"bh\d", "https://fscdn.rohm.com/en/products/databook/datasheet/ic/sensor/light/{lo}-e.pdf"),
    (r"rp\d", "https://datasheets.raspberrypi.com/{lo}/{lo}-datasheet.pdf"),
    (r"esp\d", "https://www.espressif.com/sites/default/files/documentation/{lo}_datasheet_en.pdf"),
)
_ALIASES = {"温度": "temperature", "湿度": "humidity", "温湿度": "humidity", "气压": "pressure",
            "惯性": "imu", "加速度计": "accelerometer", "陀螺仪": "gyro", "光照": "light", "时钟": "rtc",
            "雷达": "radar", "多普勒": "doppler", "导航": "gnss", "定位": "gps", "电流": "current"}


def _flatten(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _catalog_entries(url, raw):
    text = raw.decode("utf-8-sig")
    if url == _REGISTRY:
        for org, repo in re.findall(r"(?im)^https://github\.com/([\w-]+)/([\w.-]+)/?\s*$", text):
            if org.lower() in _ORGS:
                repo = repo.removesuffix(".git")
                yield f"https://github.com/{org}/{repo}", f"{org} · {repo}"
    elif url.endswith(".xml"):
        for target in _locations(text):
            yield target, unquote(urlsplit(target).path).strip("/").replace("/", " · ")
    else:
        for line in text.splitlines()[:24000]:
            if len(line) > 4500:
                continue
            clean = re.sub(r"\((?:https?://|/)[^) ]+\)", "", line).strip("-* []")
            for target in re.findall(r"""(?:https://|(?<=\()/)[^\s<>()[\]"']{1,700}""", line):
                address = urljoin(url, target.rstrip(".,"))
                if (urlsplit(address).hostname == _GITHUB and "/hardware/" in address
                        and address.endswith("/product.md")):
                    slug = address.split("/")[-2]
                    yield address[:-10]+"datasheet/datasheet.md", slug+" · datasheet"
                    yield address[:-10]+"tech-specs.md", slug+" · tech specs"
                if address.startswith("https://github.com/") and "_sensorapi" in address.lower():
                    family = address.rsplit("/", 1)[-1].split("_")[0].lower()
                    for suffix in ("_defs.h", ".h"):
                        yield address + "/blob/HEAD/" + family + suffix, _short(clean, 130)
                yield address, _short(clean, 140)


def _catalog(s, url):
    """Small, replaceable search hints. The catalog never serves as evidence."""
    with _request_lock(url):
        return _load_catalog(s, url)


def _load_catalog(s, url):
    key = _digest(url.encode())
    path = s.root/(key+".index")
    previous = []
    try:
        item = json.loads(_load(path, _MAX_TEXT))
        if (item["url"] == url and type(item["rows"]) is list and len(item["rows"]) <= 17000
                and _digest(_encode(item["rows"])) == item["sha256"]):
            previous = item["rows"]
            if 0 <= time.time()-item["time"] <= 86400:
                return previous
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        pass
    if s.online:
        try:
            final, _, raw = _download(url, s.hosts, timeout=15, limit=9*1024*1024)
            if urlsplit(final).hostname != urlsplit(url).hostname:
                return previous
            found = {}
            for target, title in _catalog_entries(url, raw):
                try:
                    checked = _canonical(target, s.hosts)
                except ValueError:
                    continue
                found[checked] = _short(title)
                if len(found) >= 17000:
                    break
            result = list(found.items())
            if result:
                data = _encode(dict(url=url, rows=result, time=time.time(), sha256=_digest(_encode(result))))
                if len(data) <= _MAX_TEXT:
                    with _WRITE_LOCK:
                        s._check_root()
                        _write(path, data)
                    return result
        except (OSError, ValueError, UnicodeError):
            pass
    return previous


def _search(s, query, domain):
    if not isinstance(query, str) or not query.strip() or _CONTROL.search(query) or _SECRET.search(query):
        raise ValueError("请仅提供公开型号、厂商或类别，不能含凭据。")
    s._check_root()
    query = query.strip()
    if not isinstance(domain, str):
        raise ValueError("域名必须为字符串。")
    domain = domain.strip().lower()
    allowed = set()
    if domain:
        # "ti.com" can find "www.ti.com", but only among explicitly trusted hosts.
        if not _HOST.fullmatch(domain):
            raise ValueError("请提供受信官网的准确域名。")
        allowed = {h for h in s.hosts if h == domain or h.endswith("."+domain)}
        if domain == "github.com":
            allowed.add(_GITHUB)
        if not allowed or domain in {"co.jp", "com.cn", "github.io"}:
            raise ValueError("请提供受信官网的准确域名。")
    if query.startswith("https://"):
        url = _canonical(query, s.hosts)
        if domain and urlsplit(url).hostname not in allowed:
            raise ValueError("链接和要求的官网域不同。")
        return [dict(title=urlsplit(url).path[-120:], url=url, host=urlsplit(url).hostname, state="candidate")]
    if not re.fullmatch(r"[\w: +./\-]{1,100}", query):
        raise ValueError("检索仅接受公开型号、厂商及类别，最多 100 个字符。")
    terms = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9._-]*|[\u4e00-\u9fff]+", query.lower())
    skip = {"datasheet", "manual", "data", "sheet", "document", "pdf", "documentation",
            "pinout", "specification", "board", "arduino", "official", "driver", "sensor",
            "u-blox", "ublox", "bosch", "st", "ti", "tdk", "renesas", "sensirion", "analog", "devices"}
    tokens = [_ALIASES.get(v) or _flatten(v) for v in terms if v not in skip]
    tokens = [v for v in tokens if v] or [_flatten(query)]
    part = next((p for p in terms if re.fullmatch(r"(?=[a-z-]*\d)[a-z][a-z0-9_-]{2,30}", p)), "")
    brand = (query+" "+domain).lower()
    urls = [url for pattern, url in _CATALOGS
            if (urlsplit(url).hostname in allowed if domain else re.search(pattern, brand, re.I))]
    hints = [template.format(lo=part, up=part.upper()) for pattern, template in _HINTS
             if part and re.match(pattern, part)]
    if not domain:
        urls = [_REGISTRY, *urls[:3]]
    elif not urls and domain in {_API, _GITHUB, "github.com"}:
        urls = [_REGISTRY]
    elif not urls and not any(urlsplit(u).hostname in allowed for u in hints):
        base = next((h for h in ("www."+domain, domain) if h in allowed), sorted(allowed)[0])
        urls = ["https://"+base+"/sitemap.xml", "https://"+base+"/llms.txt"]
    ranked = {}

    def add(u, label, *, confidence=0, force=False, info=None):
        if not isinstance(label, str) or not isinstance(u, str):
            return
        raw = _flatten(urlsplit(u).path)
        title = _flatten(label)
        terms_joined = "".join(tokens)
        hits = [word for word in tokens if word and (word in raw or word in title)]
        if not force and not (hits or (terms_joined and terms_joined in raw)):
            return
        try:
            u = _canonical(u, s.hosts)
        except ValueError:
            return
        host = urlsplit(u).hostname
        if domain and host not in allowed:
            return
        exact = terms_joined and (terms_joined in raw or terms_joined in title)
        score = confidence + 10*len(hits) + 35*int(bool(exact)) + _rank(u+" "+label)
        if re.search(r"/(?:product|products|hardware|docs|catalog)/", u):
            score += 14
        if u.lower().endswith(".pdf"):
            score += 12
        if re.search(r"/(?:blogs?|press-releases|news|events)/", u):
            score -= 20
        if part and _flatten(part) in raw:
            score += 45
            if _flatten(part) == _flatten(urlsplit(u).path.strip("/").rsplit("/", 1)[-1]):
                score += 10
        if _flatten(urlsplit(u).path.rsplit(".", 1)[0].strip("/").split("/")[-1]) == terms_joined:
            score += 12
        if u in ranked and ranked[u][0] >= score:
            return
        row = dict(title=_short(label, 118), url=u, host=host, state="candidate")
        if info:
            row.update(id=info["id"], sha256=info["sha256"], pages=info["pages"], state="cached")
        ranked[u] = score, row

    for file in sorted(s.root.glob("*.meta"), key=lambda p: p.name)[-2000:]:
        try:
            info = s._metadata(file.stem)
            add(info["url"], info["title"], confidence=60, info=info)
        except ValueError:
            continue
    for link in hints:
        add(link, part.upper()+" · "+urlsplit(link).hostname+" · 待核对",
            confidence=8 if link.endswith(".h") else 0, force=True)
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="BenchLab-catalog") as ex:
        results = ex.map(lambda url: _catalog(s, url), urls)
        for url, rows in zip(urls, results):
            for row in rows:
                if isinstance(row, (tuple, list)) and len(row) == 2:
                    add(*row, confidence=3 if url == _REGISTRY else 15)
    if re.search(r"arduino|nano|mkr|uno|zero|portenta|nicla|giga", brand):
        slug = "-".join(v for v in terms if v not in skip and v.isascii())
        if slug:
            add("https://docs.arduino.cc/hardware/"+slug+"/", "Arduino · "+slug+" · 待核对", force=True)
    if not ranked:
        for u in urls:
            if u != _REGISTRY:
                add(u, urlsplit(u).hostname+" · 官方目录，未找到精确匹配", force=True)
    if not ranked and domain:
        host = domain if domain in allowed else sorted(allowed)[0]
        add("https://"+host+"/", host+" · 官方首页", force=True)
    output = []
    for _, row in sorted(ranked.values(), key=lambda v: -v[0]):
        if row["state"] == "cached":
            try:
                s.verify(row["id"])
            except ValueError:
                continue
        if len(json.dumps(output+[row], ensure_ascii=False)) <= 5850:
            output.append(row)
        if len(output) >= 14:
            break
    return output


if __name__ == "__main__":
    sys.exit(_pdf_worker() if sys.argv[1:] == ["--pdf"] else 2)
