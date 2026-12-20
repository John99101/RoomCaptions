"""Private-network configuration and offline QR for read-only captions."""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import re
import ssl

from qrcodegen import QrCode

_PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_TOKEN = re.compile(r'[A-Za-z0-9_-]{32,128}')


@dataclass(frozen=True)
class LanConfig:
    host: str
    port: int
    cert: str | Path
    key: str | Path

    def __post_init__(self):
        if not self.is_local_address(self.host):
            raise ValueError('LAN reader needs a specific private IPv4 address (RFC1918).')
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError('LAN port must be between 1 and 65535.')
        if not self.cert or not self.key:
            raise ValueError('LAN reader requires a certificate chain and its private key.')

    @staticmethod
    def is_local_address(value):
        try:
            address = IPv4Address(value)
        except (ValueError, TypeError):
            return False
        return any(address in network for network in _PRIVATE)

    @property
    def authority(self):
        return self.host if self.port == 443 else f'{self.host}:{self.port}'

    @property
    def origin(self):
        return 'https://' + self.authority

    def accepts_host(self, value):
        return value == self.authority or (self.port == 443 and value == f'{self.host}:443')

    def tls_context(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert, self.key, password=lambda: '')
        return context

    def reader_url(self, token):
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            raise ValueError('Invalid reader token.')
        return self.origin + '/read#' + token

    def qr_svg(self, token):
        qr = QrCode.encode_text(self.reader_url(token), QrCode.Ecc.MEDIUM)
        size = qr.get_size()
        edge = size + 8
        dark = ''.join(f'M{x + 4},{y + 4}h1v1h-1z'
                       for y in range(size) for x in range(size) if qr.get_module(x, y))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {edge} {edge}" '
                f'shape-rendering="crispEdges"><rect width="{edge}" height="{edge}" fill="#fff"/>'
                f'<path fill="#000" d="{dark}"/></svg>')
