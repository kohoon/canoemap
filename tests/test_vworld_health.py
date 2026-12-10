import importlib.util
from pathlib import Path
import struct
import unittest
import zlib

spec = importlib.util.spec_from_file_location('health', Path(__file__).resolve().parents[1] / 'tools/check_vworld_health.py')
health = importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)


def chunk(kind, data):
    body = kind + data
    return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body))


class HealthTests(unittest.TestCase):
    def test_http_200_xml_error_is_failure(self):
        for layer in ['Satellite', 'Hybrid']:
            with self.assertRaises(ValueError):
                health.validate_image(b'<Exception>expired key</Exception>', layer)

    def test_transparent_hybrid_is_valid_but_truncated_or_corrupt_is_not(self):
        png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 256, 256, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress((b'\0' + b'\0' * 1024) * 256)) + chunk(b'IEND', b'')
        health.validate_image(png, 'Hybrid')
        for bad in [png[:-1], png[:30] + b'X' + png[31:]]:
            with self.assertRaises(ValueError):
                health.validate_image(bad, 'Hybrid')

    def test_alert_once_and_recovery(self):
        failures = [{'name': '서울 Satellite z12'}]
        self.assertEqual(health.transition({}, failures), 'incident')
        state = {'failures': [failures[0]['name']]}
        self.assertEqual(health.transition(state, failures), 'unchanged')
        self.assertEqual(health.transition(state, []), 'recovered')
        self.assertEqual(health.transition({'failures': []}, []), 'unchanged')


if __name__ == '__main__':
    unittest.main()
