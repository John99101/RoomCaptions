"""Read-only network listener configuration and offline QR generation."""
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import re
import ssl

from qrcodegen import QrCode

_PRIVATE = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
_TOKEN = re.compile(r'[A-Za-z0-9_-]{32,128}')
_LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
_HTTPS_ORIGIN = re.compile(rf'https://((?:{_LABEL}\.)+[a-z](?:[a-z0-9-]{{0,61}}[a-z0-9])?)(?::([1-9][0-9]{{0,4}}))?')


def port_number(value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError('Reader port must be between 1 and 65535.')


class ReaderLink:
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


@dataclass(frozen=True)
class PrivateConfig(ReaderLink):
    host: str
    port: int

    def __post_init__(self):
        if not self.is_local_address(self.host):
            raise ValueError('LAN reader needs a specific private IPv4 address (RFC1918).')
        port_number(self.port)

    @staticmethod
    def is_local_address(value):
        try:
            address = IPv4Address(value)
        except (ValueError, TypeError):
            return False
        return any(address in network for network in _PRIVATE)

    @property
    def authority(self):
        return self.host if self.port == self.default_port else f'{self.host}:{self.port}'

    @property
    def origin(self):
        return f'{self.scheme}://{self.authority}'

    def accepts_host(self, value):
        return value == self.authority or (self.port == self.default_port and
                                           value == f'{self.host}:{self.port}')


@dataclass(frozen=True)
class LanConfig(PrivateConfig):
    cert: str | Path
    key: str | Path

    mode = 'tls'
    label = 'Local Wi-Fi (trusted HTTPS)'
    scheme = 'https'
    default_port = 443

    def __post_init__(self):
        super().__post_init__()
        if not self.cert or not self.key:
            raise ValueError('LAN reader requires a certificate chain and its private key.')

    def tls_context(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert, self.key, password=lambda: '')
        return context


@dataclass(frozen=True)
class HotspotConfig(PrivateConfig):
    mode = 'hotspot'
    label = 'Private hotspot (unencrypted HTTP)'
    scheme = 'http'
    default_port = 80

    def tls_context(self):
        return None


@dataclass(frozen=True)
class ProxyConfig(ReaderLink):
    """Plain HTTP on loopback only; an external proxy terminates public HTTPS."""

    mode: str
    origin: str
    port: int
    host = '127.0.0.1'

    def __post_init__(self):
        if self.mode not in ('tailscale', 'guest'):
            raise ValueError('Unknown reader proxy mode.')
        port_number(self.port)
        match = _HTTPS_ORIGIN.fullmatch(self.origin)
        if not match or len(match[1]) > 253:
            raise ValueError('Reader proxy origin must be a lowercase HTTPS hostname, without path or credentials.')
        name, port = match.groups()
        if port is not None:
            port_number(int(port))
            if port == '443':
                object.__setattr__(self, 'origin', 'https://' + name)
        if self.mode == 'tailscale' and not name.endswith('.ts.net'):
            raise ValueError('Tailscale Serve origin must end in .ts.net.')

    @property
    def label(self):
        return 'Remote (private Tailscale)' if self.mode == 'tailscale' else 'Remote guests (HTTPS link)'

    @staticmethod
    def is_local_address(value):
        return value == '127.0.0.1'

    def accepts_host(self, value):
        authority = self.origin.removeprefix('https://')
        # Default port may be explicitly present in an HTTP Host field.
        return value == authority or (':' not in authority and value == authority + ':443')

    def tls_context(self):
        return None
