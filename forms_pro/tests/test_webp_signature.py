from unittest import TestCase
from unittest.mock import patch

import frappe

from forms_pro.services.uploads import form_files

RULES = {"file_types": ["webp"], "max_size": 1024 * 1024}
WEBP = b"RIFF" + b"\x24\x00\x00\x00" + b"WEBP" + b"VP8 "


class TestWebpSignature(TestCase):
	def check(self, content):
		with patch.object(form_files, "_virus_scan"):
			form_files.check_file("photo.webp", content, RULES)

	def test_real_webp_is_accepted(self):
		self.check(WEBP)

	def test_riff_without_webp_marker_is_refused(self):
		wav = b"RIFF" + b"\x24\x00\x00\x00" + b"WAVE" + b"fmt "
		with self.assertRaises(frappe.ValidationError):
			self.check(wav)

	def test_truncated_riff_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self.check(b"RIFF")
