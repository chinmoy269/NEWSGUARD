"""CI only. Open 1,000 synthetic connections to the isolated loopback proxy."""
import asyncio
import ssl
from collections import Counter
from pathlib import Path

HOST = "news.example.org"
TLS = ssl.create_default_context(cafile=str(Path("ci.crt").resolve()))


async def fetch(path):
    reader, writer = await asyncio.open_connection("127.0.0.1", 8443, ssl=TLS, server_hostname=HOST)
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: {HOST}\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        data = await reader.read()
        header, body = data.split(b"\r\n\r\n", 1)
        return int(header.split()[1]), header.lower(), body
    finally:
        writer.close()
        await writer.wait_closed()


async def main():
    assert (await fetch("/healthz"))[0] == 200
    assert (await fetch("/app.py"))[0] == 404
    a, b = await fetch("/detect"), await fetch("/detect")
    assert a[0] == b[0] == 200 and a[2] != b[2]
    assert b"no-store" in a[1] and b"__host-ng=" in a[1]
    assert (await fetch("/"))[0] == 200
    results = await asyncio.gather(*(fetch("/") for _ in range(1000)))
    print(Counter(row[0] for row in results))
    assert all(code == 200 and b"set-cookie:" not in h and b"NewsGuard" in body
               for code, h, body in results)


asyncio.run(asyncio.wait_for(main(), timeout=90))
