import base64
import io
import json
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from mutagen.id3 import ID3

from decryptor import NCMDecryptor
from lyrics import bilingual


class DecodeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "song.ncm"
        self.output = self.folder / "out"
        self.audio = b"\xff\xfb\x90\x00" + bytes(413)
        self.cover = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+aGQAAAABJRU5ErkJggg=="
        )

    def fixture(self, cover):
        # Independent byte-wise reference for a tagless MPEG frame and padded cover slot.
        key = b"test"
        box = list(range(256))
        j = 0
        for i in range(256):
            j = (j + box[i] + key[i % len(key)]) % 256
            box[i], box[j] = box[j], box[i]
        encrypted = bytearray()
        for pos, value in enumerate(self.audio, 1):
            i = pos % 256
            encrypted.append(value ^ box[(box[i] + box[(box[i] + i) % 256]) % 256])
        cipher = AES.new(b"hzHRAmso5kInbaxW", AES.MODE_ECB)
        key_field = bytes(x ^ 0x64 for x in cipher.encrypt(pad(b"neteasecloudmusic" + key, 16)))
        info = {"musicName": "歌曲", "artist": [["甲", 1], ["乙", 2]], "album": "专辑"}
        cipher = AES.new(bytes.fromhex("2331346c6a6b5f215c5d2630553c2728"), AES.MODE_ECB)
        payload = cipher.encrypt(pad(b"music:" + json.dumps(info).encode(), 16))
        meta = bytes(x ^ 0x63 for x in b"163 key(Don't modify):" + base64.b64encode(payload))
        self.source.write_bytes(
            b"CTENFDAM\0\0" + struct.pack("<I", len(key_field)) + key_field
            + struct.pack("<I", len(meta)) + meta + bytes(5)
            + struct.pack("<II", len(cover) + 17, len(cover)) + cover + bytes(17) + encrypted
        )

    def decode(self):
        ok, result = NCMDecryptor().decrypt_ncm_file(self.source, self.output)
        self.assertTrue(ok, result)
        return Path(result["output_dir"])

    def test_tagless_mp3_with_cover_and_padding(self):
        self.fixture(self.cover)
        audio = self.decode().read_bytes()
        tags = ID3(io.BytesIO(audio))
        picture, = tags.getall("APIC")
        self.assertEqual((picture.type, picture.mime, picture.data), (3, "image/png", self.cover))
        self.assertEqual(tags["TIT2"].text, ["歌曲"])
        self.assertEqual(audio[tags.size:], self.audio)

    def test_metadata_without_cover_and_concurrent_names(self):
        self.fixture(b"")
        with ThreadPoolExecutor(2) as pool:
            paths = [task.result() for task in [pool.submit(self.decode), pool.submit(self.decode)]]
        self.assertNotEqual(*paths)
        for path in paths:
            self.assertEqual(ID3(path)["TALB"].text, ["专辑"])
            self.assertEqual(ID3(path)["TPE1"].text, ["甲/乙"])

    def test_truncated_input(self):
        self.source.write_bytes(b"CTENFDAM\0\0\xff")
        ok, _ = NCMDecryptor().decrypt_ncm_file(self.source, self.output)
        self.assertFalse(ok)
        self.assertFalse(self.output.exists())

    def test_bilingual_export_and_offline_fallback(self):
        self.fixture(b"")
        original = "[00:01.00]First\n[00:02]Second"
        translation = "[00:01]第一句\n[00:02.000]第二句"
        merged = bilingual(original, translation)
        self.assertEqual(merged.splitlines(), [original.splitlines()[0], translation.splitlines()[0],
                                               original.splitlines()[1], translation.splitlines()[1]])
        with patch("decryptor.fetch_lyrics", return_value=(merged, "已写入原词和中文翻译")):
            ok, result = NCMDecryptor().decrypt_ncm_file(self.source, self.output, online_lyrics=True)
        self.assertTrue(ok, result)
        self.assertEqual(ID3(result["output_dir"]).getall("USLT")[0].text, merged)
        with patch("lyrics.urlopen", side_effect=TimeoutError), patch(
                "decryptor.read_info", return_value={"musicId": "123"}):
            ok, result = NCMDecryptor().decrypt_ncm_file(self.source, self.output, online_lyrics=True)
        self.assertTrue(ok, result)
        self.assertIn("失败", result["lyric_status"])
        self.assertEqual(Path(result["output_dir"]).read_bytes(), self.audio)
