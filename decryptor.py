import base64
import json
import os
import re
import tempfile
from pathlib import Path

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from Crypto.Util.strxor import strxor
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TIT2, TPE1, USLT
from mutagen.mp4 import MP4, MP4Cover
from lyrics import fetch_lyrics


CHUNK_SIZE = 1024 * 1024


def read_exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("NCM 文件不完整")
    return data


def read_size(stream):
    return int.from_bytes(read_exact(stream, 4), "little")


def read_field(stream, limit):
    size = read_size(stream)
    if size > limit:
        raise ValueError("NCM 数据段长度异常")
    return read_exact(stream, size)


def aes_decode(data, key):
    plain = AES.new(key, AES.MODE_ECB).decrypt(data)
    try:
        return unpad(plain, AES.block_size)
    except ValueError:
        if plain.endswith(b"\0"):
            return plain.rstrip(b"\0")
        raise


def audio_mask(encrypted_key):
    data = bytes(x ^ 0x64 for x in encrypted_key)
    plain = aes_decode(data, b"hzHRAmso5kInbaxW")
    prefix = b"neteasecloudmusic"
    key = plain[len(prefix):]
    if not plain.startswith(prefix) or not key:
        raise ValueError("音频密钥无效")

    box = list(range(256))
    j = 0
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) & 255
        box[i], box[j] = box[j], box[i]

    # NCM 的流密钥每 256 字节重复，整块长度必须是周期的整数倍。
    cycle = bytearray()
    for k in range(256):
        i = (k + 1) & 255
        cycle.append(box[(box[i] + box[(box[i] + i) & 255]) & 255])
    return bytes(cycle) * (CHUNK_SIZE // 256)


def read_info(data):
    if not data:
        return {}
    encoded = bytes(x ^ 0x63 for x in data).removeprefix(b"163 key(Don't modify):")
    decoded = aes_decode(base64.b64decode(encoded), bytes.fromhex("2331346c6a6b5f215c5d2630553c2728"))
    info = json.loads(decoded.removeprefix(b"music:"))
    if not isinstance(info, dict):
        raise ValueError("歌曲信息格式异常")
    return info


def audio_format(data):
    if data.startswith(b"fLaC"):
        return "flac"
    if data[4:8] == b"ftyp":
        return "m4a"
    if data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 255 and data[1] & 0xe0 == 0xe0):
        return "mp3"
    raise ValueError("无法识别音频格式，文件可能已损坏")


def name_of(value):
    if isinstance(value, dict):
        value = value.get("name")
    elif isinstance(value, list):
        value = value[0] if value else None
    return value.strip() if isinstance(value, str) else ""


def artist_names(info):
    artists = info.get("artist", [])
    if not isinstance(artists, list):
        artists = [artists]
    return [name for artist in artists if (name := name_of(artist))]


def write_tags(path, fmt, info, cover, mime, lyrics=""):
    title = name_of(info.get("musicName"))
    artists = artist_names(info)
    album = name_of(info.get("album"))
    if not any((title, artists, album, cover, lyrics)):
        return
    if fmt == "mp3":
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        for frame, value in ((TIT2, title), (TPE1, artists), (TALB, album)):
            if value:
                tags.add(frame(encoding=1, text=value))
        if cover:
            for pic in tags.getall("APIC"):
                if pic.type == 3:
                    del tags[pic.HashKey]
            desc = "Cover"
            while "APIC:" + desc in tags:
                desc += " "
            tags.add(APIC(encoding=1, mime=mime, type=3, desc=desc, data=cover))
        if lyrics:
            tags.add(USLT(encoding=1, lang="und", desc="", text=lyrics))
        tags.save(path, v2_version=3)
    elif fmt == "flac":
        audio = FLAC(path)
        for field, value in (("title", title), ("artist", artists), ("album", album)):
            if value:
                audio[field] = value
        if cover:
            others = [pic for pic in audio.pictures if pic.type != 3]
            audio.clear_pictures()
            for pic in others:
                audio.add_picture(pic)
            pic = Picture()
            pic.type, pic.mime, pic.data = 3, mime, cover
            audio.add_picture(pic)
        if lyrics:
            audio["lyrics"] = lyrics
        audio.save()
    else:
        audio = MP4(path)
        for field, value in (("©nam", [title]), ("©ART", artists), ("©alb", [album])):
            if any(value):
                audio[field] = value
        if cover:
            kind = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            audio["covr"] = [MP4Cover(cover, imageformat=kind)]
        if lyrics:
            audio["©lyr"] = [lyrics]
        audio.save()


def output_stem(info, source):
    title = name_of(info.get("musicName"))
    stem = " - ".join(filter(None, (", ".join(artist_names(info)), title))) if title else source.stem
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem)
    stem = stem.encode("utf-8")[:220].decode("utf-8", "ignore").strip(" .") or "audio"
    return "_" + stem if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)", stem, re.I) else stem


def publish(temp, folder, stem, fmt):
    index = 0
    while True:
        suffix = f"_{index}" if index else ""
        target = folder / f"{stem}{suffix}.{fmt}"
        try:
            if os.name == "nt":
                temp.rename(target)  # Windows 拒绝覆盖同名文件。
            else:
                os.link(temp, target)
            return target
        except FileExistsError:
            index += 1


class NCMDecryptor:
    def decrypt_ncm_file(self, input_path, output_dir=None, *, online_lyrics=False):
        """返回 (成功, 结果字典) 或 (失败, 错误说明)。"""
        source = Path(input_path)
        folder = Path(output_dir) if output_dir is not None else source.parent
        temp = None
        warnings = []
        try:
            with source.open("rb") as stream:
                if source.suffix.lower() != ".ncm" or read_exact(stream, 10)[:8] != b"CTENFDAM":
                    raise ValueError("请选择有效的 NCM 文件")
                mask = audio_mask(read_field(stream, 1024 * 1024))
                meta = read_field(stream, 16 * 1024 * 1024)
                try:
                    info = read_info(meta)
                except (ValueError, UnicodeError):
                    info = {}
                    warnings.append("歌曲信息损坏，已使用原文件名")
                read_exact(stream, 5)
                reserved, size = read_size(stream), read_size(stream)
                reserved = reserved or size
                if size > reserved or size > 64 * 1024 * 1024:
                    raise ValueError("封面数据长度异常")
                cover = read_exact(stream, size)
                stream.seek(reserved - size, os.SEEK_CUR)
                chunk = stream.read(CHUNK_SIZE)
                if not chunk:
                    raise ValueError("缺少音频数据")
                head = chunk[:16]
                fmt = audio_format(strxor(head, mask[:len(head)]))
                folder.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as out:
                    temp = Path(out.name)
                    while chunk:
                        out.write(strxor(chunk, mask[:len(chunk)]))
                        chunk = stream.read(CHUNK_SIZE)

            mime = None
            if cover.startswith(b"\xff\xd8\xff"):
                mime = "image/jpeg"
            elif cover.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif cover:
                warnings.append("无法识别封面图片，已保留原音频中的封面")
                cover = b""
            lyrics, lyric_status = fetch_lyrics(info.get("musicId")) if online_lyrics else ("", "")
            write_tags(temp, fmt, info, cover, mime, lyrics)
            target = publish(temp, folder, output_stem(info, source), fmt)
            return True, dict(success=True, output_dir=str(target), music_info=info,
                              warnings=warnings, lyric_status=lyric_status)
        except Exception as exc:
            return False, f"解码失败：{exc}"
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
