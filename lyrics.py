"""按 NCM 歌曲 ID 获取歌词，保留 LRC 时间轴。"""
import json
import re
from http.client import HTTPException
from urllib.request import Request, urlopen


STAMP = re.compile(r"\[(\d+):([0-5]\d)(?:[.:](\d{1,3}))?\]")


def timed_lines(text):
    entries = []
    for line in text.splitlines():
        line = line.strip()
        times = []
        while match := STAMP.match(line):
            minutes, seconds, fraction = match.groups()
            times.append(((int(minutes) * 60 + int(seconds)) * 1000
                          + int((fraction or "").ljust(3, "0")), match.group()))
            line = line[match.end():].lstrip()
        if line and not times:
            return []  # 保留带额外说明、偏移量或无时间轴的原文。
        entries.extend((time, stamp + line) for time, stamp in times if line)
    return entries


def bilingual(original, translation):
    if not translation or translation == original:
        return original
    first, second = timed_lines(original), timed_lines(translation)
    if first and second:
        return "\n".join(line for _, line in sorted(first + second, key=lambda entry: entry[0]))
    return original + "\n\n中文翻译\n" + translation


def fetch_lyrics(song_id):
    song_id = str(song_id)
    if not re.fullmatch(r"[0-9]{1,20}", song_id):
        return "", "缺少有效歌曲 ID，已跳过歌词查询"
    url = f"https://music.163.com/api/song/lyric?id={song_id}&lv=-1&tv=-1"
    request = Request(url, headers={"Referer": "https://music.163.com/"})
    try:
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read(1_048_577))
        if not isinstance(data, dict) or data.get("code") != 200:
            return "", "歌词服务暂不可用"
        def field(key):
            block = data.get(key)
            value = block.get("lyric") if isinstance(block, dict) else None
            return value.strip() if isinstance(value, str) else ""
        original, translation = field("lrc"), field("tlyric")
        if data.get("nolyric"):
            return "", "纯音乐，无歌词"
        if not original:
            return "", "未找到原词"
        return bilingual(original, translation), "已写入原词和中文翻译" if translation else "已写入原词"
    except (OSError, HTTPException, ValueError):
        return "", "歌词查询失败，可稍后联网重试"
