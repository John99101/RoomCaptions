import ssl
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch
from xml.etree import ElementTree
from lan_reader import LanConfig


class LanConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = LanConfig('192.168.10.2', 8766, 'cert.pem', 'key.pem')
        self.token = 'Ab01_' * 7

    def test_fragment_and_qr(self):
        url = urlsplit(self.config.reader_url(self.token))
        self.assertEqual((url.scheme, url.netloc, url.path, url.query, url.fragment),
                         ('https', '192.168.10.2:8766', '/read', '', self.token))
        svg = ElementTree.fromstring(self.config.qr_svg(self.token))
        self.assertTrue(svg.find('{http://www.w3.org/2000/svg}path').get('d'))
        with self.assertRaises(ValueError):
            self.config.reader_url('abc?wrong=1')

    def test_only_exact_host_and_private_ip(self):
        self.assertTrue(self.config.accepts_host('192.168.10.2:8766'))
        self.assertFalse(self.config.accepts_host('attacker.invalid'))
        for host in ('0.0.0.0', '127.0.0.1', '8.8.8.8', '::1', '0.1.2.3', '100.72.6.1'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                LanConfig(host, 8766, 'cert.pem', 'key.pem')

    def test_tls_uses_certificate_and_requires_tls12_or_newer(self):
        with patch.object(ssl.SSLContext, 'load_cert_chain') as load:
            context = self.config.tls_context()
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(load.call_args.args, ('cert.pem', 'key.pem'))
