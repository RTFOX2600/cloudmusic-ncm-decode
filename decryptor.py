import os
import struct
import base64
import json
import re
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
# noinspection PyProtectedMember
from mutagen.flac import FLAC, Picture
# noinspection PyProtectedMember
from mutagen.id3 import TIT2, TPE1, ID3, APIC, TALB


# COLOR ATTRIBUTES
DEFAULT = "\033[39m"
RED = "\033[91m"
ORANGE = "\033[33m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
BLUE = "\033[94m"
PURPLE = "\033[95m"
# TYPEFACE ATTRIBUTES
BOLD = "\033[1m"
INVERSE = "\033[7m"
# RESET ALL ATTRIBUTES
RESET = "\033[0m"
# CLEAR SCREEN
CLEAR = '\033[H\033[J'  # 先清屏，再将光标移至左上角


class RC4:
    """RC4流密码实现（网易云非标准版本，故按照网易云音乐实现）"""

    def __init__(self, key):
        self.s_box = list(range(256))
        self._key_schedule(key)

    def _key_schedule(self, key):
        """RC4密钥调度算法（KSA）"""
        key_len = len(key)
        j = 0
        for i in range(256):
            j = (j + self.s_box[i] + key[i % key_len]) & 0xFF
            # 交换s_box[i]和s_box[j]
            self.s_box[i], self.s_box[j] = self.s_box[j], self.s_box[i]

    def crypt(self, data):
        """RC4伪随机数生成算法（PRGA）"""
        data = bytearray(data)
        length = len(data)

        for k in range(length):
            i = (k + 1) & 0xFF
            j = (self.s_box[i] + i) & 0xFF
            data[k] ^= self.s_box[(self.s_box[i] + self.s_box[j]) & 0xFF]

        return bytes(data)


class NCMDecryptor:
    def __init__(self):
        # 核心密钥（AES密钥）
        self.core_key = bytes([
            0x68, 0x7A, 0x48, 0x52, 0x41, 0x6D, 0x73, 0x6F,
            0x35, 0x6B, 0x49, 0x6E, 0x62, 0x61, 0x78, 0x57
        ])

        # 元数据密钥
        self.meta_key = bytes([
            0x23, 0x31, 0x34, 0x6C, 0x6A, 0x6B, 0x5F, 0x21,
            0x5C, 0x5D, 0x26, 0x30, 0x55, 0x3C, 0x27, 0x28
        ])

        # 硬编码干扰盐
        self.rc4_key_salt = b'neteasecloudmusic'  # 17字节
        self.music_info_salt = b'163 key(Don\'t modify):'  # 22字节
        self.json_prefix = b'music:'  # 6字节

    @staticmethod
    def get_file_type(file_path):
        """判断文件类型"""
        extension = os.path.splitext(file_path)[1].lower()
        if extension == '.ncm':
            return 'ncm'
        elif extension == '.uc':
            return 'uc'
        else:
            return 'unknown'

    @staticmethod
    def clean_filename(filename):
        """清理文件名"""
        if not filename or filename == 'Unknown':
            return 'Unknown'

        illegal_chars = r'[<>:"/\\|?*]'
        cleaned = re.sub(illegal_chars, '_', filename)
        cleaned = cleaned.strip().strip('.')
        if len(cleaned) > 100:
            cleaned = cleaned[:100]
        return cleaned

    @staticmethod
    def parse_ncm_header(file_path):
        """解析NCM文件头结构（严格按照Java版本）"""
        with open(file_path, 'rb') as f:
            # 1. 10字节头信息
            magic_header = f.read(10)
            # noinspection PyUnresolvedReferences
            if magic_header[:8] != b'CTENFDAM':
                raise ValueError("无效的NCM文件格式")

            # 2. RC4密钥长度（4字节，小端序）
            rc4_key_length_bytes = f.read(4)
            rc4_key_length = struct.unpack('<I', rc4_key_length_bytes)[0]

            # 3. RC4密钥数据
            rc4_key_data = f.read(rc4_key_length)

            # 4. 音乐信息长度（4字节，小端序）
            music_info_length_bytes = f.read(4)
            music_info_length = struct.unpack('<I', music_info_length_bytes)[0]

            # 5. 音乐信息数据
            music_info_data = f.read(music_info_length)

            # 6. CRC校验（4字节）- 跳过
            _crc_data = f.read(4)

            # 7. 间隔（5字节）- 跳过
            _gap_data = f.read(5)

            # 8. 专辑图片大小（4字节，小端序）
            album_image_size_bytes = f.read(4)
            album_image_size = struct.unpack('<I', album_image_size_bytes)[0]

            # 9. 专辑图片数据
            album_image_data = b''
            if album_image_size > 0:
                # 检查图片大小是否合理
                current_pos = f.tell()
                file_size = os.path.getsize(file_path)
                if current_pos + album_image_size <= file_size:
                    album_image_data = f.read(album_image_size)
                else:
                    print(f"{INVERSE}{ORANGE} 警告: 专辑图片大小异常 {album_image_size}，跳过 {RESET}")

            # 10. 音频数据起始位置
            audio_data_start = f.tell()

            # 调试信息
            print(f"RC4密钥长度: {rc4_key_length}")
            print(f"音乐信息长度: {music_info_length}")
            print(f"专辑图片大小: {album_image_size}")
            print(f"音频数据起始位置: {audio_data_start}")
            print(f"文件总大小: {os.path.getsize(file_path)}")

            return {
                'magic_header': magic_header,
                'rc4_key_data': rc4_key_data,
                'music_info_data': music_info_data,
                'album_image_data': album_image_data,
                'audio_data_start': audio_data_start
            }

    def decrypt_rc4_key(self, rc4_key_data):
        """解密RC4密钥（严格按照流程）"""
        try:
            # 1. 每个字节异或0x64
            xored_key = bytes([b ^ 0x64 for b in rc4_key_data])

            # 2. AES ECB解密
            cipher = AES.new(self.core_key, AES.MODE_ECB)
            decrypted_key = cipher.decrypt(xored_key)

            # 3. 去除padding
            try:
                decrypted_key = unpad(decrypted_key, AES.block_size)
            except:
                # 如果padding失败，尝试手动去除
                decrypted_key = decrypted_key.rstrip(b'\x00')

            # 4. 检查并去除硬编码干扰盐（17字节）
            if not decrypted_key.startswith(self.rc4_key_salt):
                raise ValueError("RC4密钥干扰盐验证失败")

            # 5. 提取真正的RC4密钥
            actual_rc4_key = decrypted_key[len(self.rc4_key_salt):]

            print(f"{INVERSE}{GREEN} RC4密钥解密成功: {actual_rc4_key} (length={len(actual_rc4_key)}) {RESET}")
            return actual_rc4_key

        except Exception as e:
            raise Exception(f"RC4密钥解密失败: {str(e)}")

    def decrypt_music_info(self, music_info_data):
        """解密音乐信息（严格按照流程）"""
        try:
            # 1. 每个字节异或0x63
            xored_info = bytes([b ^ 0x63 for b in music_info_data])

            # 2. 检查并去除硬编码干扰盐（22字节）
            if not xored_info.startswith(self.music_info_salt):
                # 可能没有干扰盐，直接进行Base64解码
                try:
                    base64_data = base64.b64decode(xored_info)
                except:
                    # 尝试去除可能的干扰盐变种
                    xored_info_clean = xored_info
                    if b'163 key' in xored_info:
                        # 找到干扰盐位置
                        salt_pos = xored_info.find(b'163 key')
                        if salt_pos >= 0:
                            xored_info_clean = xored_info[salt_pos + 22:]
                    base64_data = base64.b64decode(xored_info_clean)
            else:
                # 去除干扰盐后进行Base64解码
                info_without_salt = xored_info[len(self.music_info_salt):]
                base64_data = base64.b64decode(info_without_salt)

            # 3. AES ECB解密
            cipher = AES.new(self.meta_key, AES.MODE_ECB)
            decrypted_info = cipher.decrypt(base64_data)

            # 4. 去除padding
            try:
                decrypted_info = unpad(decrypted_info, AES.block_size)
            except:
                decrypted_info = decrypted_info.rstrip(b'\x00')

            # 5. 检查并去除JSON前缀（6字节）
            if decrypted_info.startswith(self.json_prefix):
                json_data = decrypted_info[len(self.json_prefix):]
            else:
                json_data = decrypted_info

            # 6. 解析JSON
            try:
                json_str = json_data.decode('utf-8', errors='ignore')
                music_info = json.loads(json_str)
                print(f"{INVERSE}{GREEN} 音乐信息解析成功 {RESET}")
                return music_info
            except json.JSONDecodeError:
                # 尝试直接提取关键信息
                return self.extract_music_info_from_text(json_data.decode('utf-8', errors='ignore'))

        except Exception as e:
            print(f"{INVERSE}{ORANGE} 警告: 音乐信息解密失败: {str(e)} {RESET}")
            return None

    @staticmethod
    def extract_music_info_from_text(text):
        """从文本中提取音乐信息"""
        music_info = {
            'musicName': 'Unknown',
            'artist': [{'name': 'Unknown Artist'}],
            'album': {'name': 'Unknown Album'},
            'format': 'mp3'
        }

        # 尝试使用正则表达式提取信息
        patterns = {
            'musicName': r'"musicName"\s*:\s*"([^"]+)"',
            'artist': r'"artist"\s*:\s*\[[^\]]*"name"\s*:\s*"([^"]+)"',
            'album': r'"album"\s*:\s*\{[^\}]*"name"\s*:\s*"([^"]+)"',
            'format': r'"format"\s*:\s*"([^"]+)"'
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, text)
            if match:
                if key == 'artist':
                    music_info['artist'] = [{'name': match.group(1)}]
                elif key == 'album':
                    music_info['album'] = {'name': match.group(1)}
                else:
                    music_info[key] = match.group(1)

        return music_info

    @staticmethod
    def decrypt_audio_data(file_path, audio_start, rc4_key, output_path):
        """解密音频数据"""
        try:
            file_size = os.path.getsize(file_path)
            audio_size = file_size - audio_start

            if audio_size <= 0:
                return False, "没有音频数据可解密"

            rc4 = RC4(rc4_key)
            chunk_size = 0x140000  # 1.25MB

            with open(file_path, 'rb') as infile:
                infile.seek(audio_start)

                with open(output_path, 'wb') as outfile:
                    total_read = 0
                    chunk_count = 0

                    while total_read < audio_size:
                        remaining = audio_size - total_read
                        read_size = min(chunk_size, remaining)

                        chunk = infile.read(read_size)
                        if not chunk:
                            break

                        # RC4解密
                        decrypted_chunk = rc4.crypt(chunk)
                        outfile.write(decrypted_chunk)

                        total_read += len(chunk)
                        chunk_count += 1

                        progress = (total_read / audio_size) * 100
                        print(f"{INVERSE}{GREEN} 音频解密进度: {progress:.1f}% {RESET}")

                    print(f"{INVERSE}{GREEN} 音频解密完成: {chunk_count}块, {total_read:,}字节 {RESET}")

            return True, "音频解密成功"

        except Exception as e:
            return False, f"音频解密失败: {str(e)}"

    # @staticmethod
    # def save_album_image(image_data, output_dir, base_name):
    #     """保存专辑图片"""
    #     if image_data and len(image_data) > 0:
    #         # 检测图片格式
    #         if image_data.startswith(b'\xFF\xD8\xFF'):
    #             ext = 'jpg'
    #         elif image_data.startswith(b'\x89PNG'):
    #             ext = 'png'
    #         else:
    #             ext = 'jpg'
    #
    #         image_path = os.path.join(output_dir, f"{base_name}_cover.{ext}")
    #         try:
    #             with open(image_path, 'wb') as f:
    #                 f.write(image_data)
    #             return image_path
    #         except:
    #             pass
    #     return None

    def embed_cover_image(self, audio_path, image_data, music_info):
        """将专辑封面嵌入到音频文件中"""
        try:
            if not image_data or len(image_data) == 0:
                print(f"{ORANGE}警告: 没有封面数据可嵌入{RESET}")
                return False

            # 根据文件格式选择不同的处理方法
            file_ext = os.path.splitext(audio_path)[1].lower()

            if file_ext == '.flac':
                return self._embed_cover_to_flac(audio_path, image_data, music_info)
            elif file_ext in ['.mp3', '.m4a']:
                return self._embed_cover_to_mp3(audio_path, image_data, music_info)
            else:
                print(f"{INVERSE}{RED} 不支持的文件格式: {file_ext} {RESET}")
                return False

        except Exception as e:
            print(f"{INVERSE}{RED} 嵌入封面失败: {str(e)} {RESET}")
            return False

    def _embed_cover_to_flac(self, audio_path, image_data, music_info):
        """将封面嵌入FLAC文件"""
        try:
            audio = FLAC(audio_path)

            # 创建图片对象
            picture = Picture()
            picture.data = image_data

            # 检测图片格式
            if image_data.startswith(b'\xFF\xD8\xFF'):
                picture.type = 3  # 封面图片
                picture.mime = 'image/jpeg'
            elif image_data.startswith(b'\x89PNG'):
                picture.type = 3
                picture.mime = 'image/png'
            else:
                picture.type = 3
                picture.mime = 'image/jpeg'  # 默认JPEG

            picture.desc = 'Cover'
            picture.width = 500  # 可以尝试获取实际尺寸，这里用默认值
            picture.height = 500

            # 添加图片到FLAC文件
            audio.add_picture(picture)

            # 添加元数据
            if music_info.get('musicName'):
                audio['title'] = music_info['musicName']

            # 处理艺术家信息
            artist = self._extract_artist_name(music_info.get('artist', []))
            if artist:
                audio['artist'] = artist

            if music_info.get('album'):
                album_name = music_info['album']
                if isinstance(album_name, dict):
                    album_name = album_name.get('name', 'Unknown Album')
                audio['album'] = album_name

            # 保存修改
            audio.save()
            print(f"{GREEN}FLAC 封面嵌入成功{RESET}")
            return True

        except Exception as e:
            print(f"{GREEN}FLAC 封面嵌入失败: {str(e)}{RESET}")
            return False

    def _embed_cover_to_mp3(self, audio_path, image_data, music_info):
        """将封面嵌入MP3文件"""
        try:
            audio = ID3(audio_path)

            # 检测图片格式
            if image_data.startswith(b'\xFF\xD8\xFF'):
                mime = 'image/jpeg'
            elif image_data.startswith(b'\x89PNG'):
                mime = 'image/png'
            else:
                mime = 'image/jpeg'

            # 添加封面图片
            audio.add(APIC(
                encoding=3,  # UTF-8
                mime=mime,
                type=3,  # 封面图片
                desc='Cover',
                data=image_data
            ))

            # 添加其他元数据
            if music_info.get('musicName'):
                audio.add(TIT2(encoding=3, text=music_info['musicName']))

            artist = self._extract_artist_name(music_info.get('artist', []))
            if artist:
                audio.add(TPE1(encoding=3, text=artist))

            if music_info.get('album'):
                album_name = music_info['album']
                if isinstance(album_name, dict):
                    album_name = album_name.get('name', 'Unknown Album')
                audio.add(TALB(encoding=3, text=album_name))

            # 保存修改
            audio.save()
            print("MP3 封面嵌入成功")
            return True

        except Exception as e:
            print(f"MP3 封面嵌入失败: {str(e)}")
            return False

    @staticmethod
    def _extract_artist_name(artist_data):
        """从artist数据中提取艺术家名称"""
        if isinstance(artist_data, list) and len(artist_data) > 0:
            if isinstance(artist_data[0], list):
                return artist_data[0][0] if len(artist_data[0]) > 0 else None
            elif isinstance(artist_data[0], dict):
                return artist_data[0].get('name')
            elif isinstance(artist_data[0], str):
                return artist_data[0]
        elif isinstance(artist_data, dict):
            return artist_data.get('name')
        elif isinstance(artist_data, str):
            return artist_data
        return None

    def decrypt_ncm_file(self, input_path, output_dir = None):
        """解密NCM文件主函数"""
        try:
            if output_dir is None:
                output_dir = os.path.dirname(input_path)

            # 创建输出目录
            # output_dir = os.path.join(output_dir, "decrypted")
            # os.makedirs(output_dir, exist_ok=True)

            # 解析文件头
            header_data = self.parse_ncm_header(input_path)

            # 解密RC4密钥
            rc4_key = self.decrypt_rc4_key(header_data['rc4_key_data'])
            print(f"RC4密钥长度: {len(rc4_key)}")

            # 解密音乐信息
            music_info = self.decrypt_music_info(header_data['music_info_data'])
            if music_info:
                print(f"音乐信息: \n{json.dumps(music_info, indent=4, ensure_ascii=False)}")
            else:
                music_info = {
                    'musicName': 'Unknown',
                    'artist': [{'name': 'Unknown Artist'}],
                    'album': {'name': 'Unknown Album'},
                    'format': 'mp3'
                }
                print(f"{INVERSE}{ORANGE} 使用默认音乐信息: \n{json.dumps(music_info, indent=4, ensure_ascii=False)} {RESET}")

            # 生成输出文件名
            title = music_info.get('musicName', 'Unknown')
            # 处理artist字段的不同格式
            artist = 'Unknown Artist'
            artist_data = music_info.get('artist', [])

            if isinstance(artist_data, list) and len(artist_data) > 0:
                if isinstance(artist_data[0], list):
                    # 格式: [["xxx", "1132946"]]
                    # noinspection PyTypeChecker
                    artist = artist_data[0][0] if len(artist_data[0]) > 0 else 'Unknown Artist'
                elif isinstance(artist_data[0], dict):
                    # 格式: [{"name": "xxx", "id": "1132946"}]
                    artist = artist_data[0].get('name', 'Unknown Artist')
                elif isinstance(artist_data[0], str):
                    # 格式: ["xxx"]
                    artist = artist_data[0]
            elif isinstance(artist_data, dict):
                # 格式: {"name": "xxx", "id": "1132946"}
                artist = artist_data.get('name', 'Unknown Artist')
            elif isinstance(artist_data, str):
                # 格式: "xxx"
                artist = artist_data

            album = music_info.get('album', 'Unknown Album')
            if isinstance(album, dict):
                # noinspection PyUnusedLocal
                album = album.get('name', 'Unknown Album')

            clean_title = self.clean_filename(title)
            clean_artist = self.clean_filename(artist)
            format_ext = music_info.get('format', 'mp3')

            if clean_title == 'Unknown' and clean_artist == 'Unknown Artist':
                base_name = os.path.splitext(os.path.basename(input_path))[0]
            else:
                base_name = f"{clean_artist} - {clean_title}"

            output_dir = os.path.join(output_dir, f"{base_name}.{format_ext}")

            # 避免文件名冲突
            counter = 1
            original_path = output_dir
            while os.path.exists(output_dir):
                name, ext = os.path.splitext(original_path)
                output_dir = f"{name}_{counter}{ext}"
                counter += 1

            # 解密音频数据
            success, message = self.decrypt_audio_data(
                input_path,
                header_data['audio_data_start'],
                rc4_key,
                output_dir
            )

            if not success:
                return False, message

            # 嵌入专辑封面到音频文件
            if header_data['album_image_data']:
                embed_success = self.embed_cover_image(
                    output_dir,
                    header_data['album_image_data'],
                    music_info
                )

            # 保存专辑图片
            # cover_path = self.save_album_image(
            #     header_data['album_image_data'],
            #     decrypted_dir,
            #     base_name
            # )

            result_info = {
                'success': True,
                'output_dir': output_dir,
                'music_info': music_info,
                # 'cover_path': cover_path
            }

            print(f"{INVERSE}{GREEN} 文件解密成功！ {RESET}")

            return True, result_info

        except Exception as e:
            import traceback
            print(f"解密过程失败: {str(e)}")
            print(f"错误详情: {traceback.format_exc()}")
            return False, f"解密失败: {str(e)}"

    @staticmethod
    def decrypt_uc_file(input_path, output_path = None):
        """解密UC缓存文件（简单异或）"""
        try:
            if output_path is None:
                output_path = os.path.dirname(input_path)

            with open(input_path, 'rb') as infile:
                encrypted_data = infile.read()

            # 简单的异或解密（0xA3 = 163）
            decrypted_data = bytes([b ^ 0xA3 for b in encrypted_data])

            with open(output_path, 'wb') as outfile:
                outfile.write(decrypted_data)

            return True, {
                'success': True,
                'output_dir': output_path,
                'music_name': output_path,
                'artist': 'Unknown',
                'album': 'Unknown',
                'format': 'mp3',
                'cover_path': None
            }

        except Exception as e:
            return False, f"UC文件解密失败: {str(e)}"
