import ipaddress
import socket
import ssl
from urllib.parse import quote, urljoin, urlsplit

import urllib3
from bs4 import BeautifulSoup


class ArticleUnavailable(Exception):
    pass


REDIRECTS = {301, 302, 303, 307, 308}


def read_article_page(url, *, allow_redirects=True):
    """Connect only to a checked public IP, including after redirects."""
    for _ in range(4):
        if len(url) > 4096 or any(ord(c) < 33 or c == chr(92) for c in url):
            raise ValueError("Use a valid public article link.")
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            raise ValueError("Enter a public HTTP or HTTPS article link.")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if port != (443 if parts.scheme == "https" else 80):
            raise ValueError("Use a standard article link or paste its headline.")
        host = parts.hostname.encode("idna").decode()
        if "%" in host or host.rstrip(".").lower().endswith((".local", ".internal", ".localhost")):
            raise ValueError("Use a public news article link.")
        try:
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ips = [ipaddress.ip_address(row[4][0]) for row in addresses]
            if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                              or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))
                              for ip in ips):
                raise ValueError("Use a public news article link.")
            address = str(ips[0])
            if parts.scheme == "https":
                pool = urllib3.HTTPSConnectionPool(address, port, server_hostname=host,
                                                  assert_hostname=host, ssl_context=ssl.create_default_context())
            else:
                pool = urllib3.HTTPConnectionPool(address, port)
            path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parts.query:
                path += "?" + quote(parts.query, safe="=&%:/?@!$'()*+,;~-._")
            with pool:
                with pool.urlopen("GET", path, headers={"Host": parts.netloc, "Accept-Encoding": "identity",
                                                        "User-Agent": "NewsGuard/1.0"},
                                  timeout=urllib3.Timeout(connect=3, read=5), retries=False,
                                  redirect=False, preload_content=False) as response:
                    if allow_redirects and response.status in REDIRECTS and response.headers.get("Location"):
                        url = urljoin(url, response.headers["Location"])
                        continue
                    if response.status != 200 or "html" not in response.headers.get("Content-Type", "").lower():
                        break
                    html = response.read(512 * 1024, decode_content=False)
            soup = BeautifulSoup(html, "html.parser")
            return soup
        except (OSError, urllib3.exceptions.HTTPError) as exc:
            raise ArticleUnavailable("The article could not be opened. Paste its headline to search.") from exc
    raise ValueError("Could not read a headline from that link. Paste the headline or article text.")



def article_preview(url, fallback):
    if not url or len(fallback) >= 1400:
        return fallback
    try:
        page = read_article_page(url)
    except (ArticleUnavailable, ValueError, UnicodeError):
        return fallback
    body = page.select_one('[itemprop="articleBody"]') or page.find("article") or page.find("main")
    if body is None:
        return fallback
    for node in body.select("nav, aside, footer, form, script, style"):
        node.decompose()
    paragraphs = []
    for node in body.find_all("p"):
        paragraph = " ".join(node.stripped_strings)
        if len(paragraph) >= 50 and paragraph not in paragraphs:
            paragraphs.append(paragraph)
        if len(paragraphs) == 3:
            break
    preview = "\n\n".join(paragraphs)
    if len(preview) > 1400:
        preview = preview[:1399].rsplit(" ", 1)[0] + "…"
    return preview if len(preview) > len(fallback) else fallback
