import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from decryptor import NCMDecryptor

decryptor = NCMDecryptor()


class DecryptorUI:
    def __init__(self):
        # 设置主题
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # 创建主窗口
        self.root = ctk.CTk()
        self.root.title("网易云音乐文件解密工具")
        self.root.geometry("600x700")
        self.root.resizable(True, True)

        # 存储文件列表
        self.file_list = []

        self.setup_ui()

    def setup_ui(self):
        # 创建主框架
        main_frame = ctk.CTkFrame(self.root)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)

        # 标题
        title_label = ctk.CTkLabel(
            main_frame,
            text="网易云音乐文件解密工具",
            font=ctk.CTkFont(size=24, weight="normal")
        )
        title_label.pack(pady=(20, 10))

        # 说明文本
        desc_label = ctk.CTkLabel(
            main_frame,
            text="支持解密 NCM 文件和 UC 缓存文件（可多选）",
            font=ctk.CTkFont(size=16)
        )
        desc_label.pack(pady=(0, 20))

        # 文件选择区域
        file_frame = ctk.CTkFrame(main_frame)
        file_frame.pack(fill="x", padx=20, pady=10)

        # 选择文件按钮
        select_button = ctk.CTkButton(
            file_frame,
            text="选择文件",
            command=self.select_files,
            width=120,
            height=35
        )
        select_button.pack(pady=10)

        # 文件列表框架
        list_frame = ctk.CTkFrame(main_frame)
        list_frame.pack(fill="both", expand=True, padx=20, pady=10)

        # 文件列表标题
        list_title = ctk.CTkLabel(
            list_frame,
            text="已选择的文件:",
            font=ctk.CTkFont(size=14, weight="normal")
        )
        list_title.pack(anchor="w", padx=10, pady=(10, 5))

        # 文件列表框
        self.file_listbox = tk.Listbox(
            list_frame,
            bg="#2b2b2b",
            fg="white",
            selectbackground="#3b8ed0",
            font=("Arial", 20)
        )
        self.file_listbox.pack(fill="both", expand=True, padx=10, pady=5)

        # 滚动条
        scrollbar = ctk.CTkScrollbar(self.file_listbox)
        scrollbar.pack(side="right", fill="y")
        self.file_listbox.config(yscrollcommand=scrollbar.set)
        scrollbar.configure(command=self.file_listbox.yview)

        # 操作按钮框架
        button_frame = ctk.CTkFrame(main_frame)
        button_frame.pack(fill="x", padx=20, pady=10)

        # 解密按钮
        decrypt_button = ctk.CTkButton(
            button_frame,
            text="开始解密",
            command=self.start_decryption,
            width=120,
            height=35,
            fg_color="#3b8ed0"
        )
        decrypt_button.pack(side="left", padx=10)

        # 清空列表按钮
        clear_button = ctk.CTkButton(
            button_frame,
            text="清空列表",
            command=self.clear_list,
            width=120,
            height=35,
            fg_color="#d33b3b"
        )
        clear_button.pack(side="right", padx=10)

        # 进度条
        self.progress = ctk.CTkProgressBar(main_frame)
        self.progress.pack(fill="x", padx=20, pady=10)
        self.progress.set(0)

        # 状态标签
        self.status_label = ctk.CTkLabel(
            main_frame,
            text="准备就绪",
            font=ctk.CTkFont(size=12)
        )
        self.status_label.pack(pady=(0, 10))

    def select_files(self):
        """选择文件"""
        files = filedialog.askopenfilenames(
            title="选择NCM或UC文件",
            filetypes=[("网易云音乐文件", "*.ncm *.uc"), ("所有文件", "*.*")]
        )

        if files:
            for file_path in files:
                file_type = decryptor.get_file_type(file_path)
                if file_type != 'unknown':
                    self.file_list.append(file_path)
                    display_name = f"{os.path.basename(file_path)} ({file_type.upper()})"
                    self.file_listbox.insert(tk.END, display_name)
                else:
                    messagebox.showwarning("警告", f"不支持的文件类型: {file_path}")

            self.update_status(f"已选择 {len(files)} 个文件")

    def clear_list(self):
        """清空文件列表"""
        self.file_list.clear()
        self.file_listbox.delete(0, tk.END)
        self.update_status("列表已清空")

    def start_decryption(self):
        """开始解密"""
        if not self.file_list:
            messagebox.showwarning("警告", "请先选择文件")
            return

        # 在新线程中执行解密
        thread = threading.Thread(target=self.decrypt_files)
        thread.daemon = True
        thread.start()

    def decrypt_files(self):
        """解密文件"""
        total_files = len(self.file_list)
        success_count = 0

        for i, file_path in enumerate(self.file_list):
            try:
                # 更新进度和状态
                progress = (i / total_files) * 100
                self.root.after(0, self.update_progress, progress)
                self.root.after(0, self.update_status, f"正在处理: {os.path.basename(file_path)}")

                # 确定输出路径
                file_type = decryptor.get_file_type(file_path)
                output_dir = os.path.join(os.path.dirname(file_path), "decrypted")

                os.makedirs(output_dir, exist_ok=True)

                base_name = os.path.splitext(os.path.basename(file_path))[0]

                if file_type == 'ncm':
                    # output_path = os.path.join(output_dir, base_name + ".flac")
                    success, message = decryptor.decrypt_ncm_file(file_path, output_dir)
                else:  # uc文件
                    output_path = os.path.join(output_dir, base_name + ".mp3")
                    success, message = decryptor.decrypt_uc_file(file_path, output_path)

                if success:
                    success_count += 1

            except Exception as e:
                print(f"处理文件 {file_path} 时出错: {e}")

        # 完成解密
        self.root.after(0, self.update_progress, 100)
        self.root.after(0, self.decryption_complete, success_count, total_files)

    def update_progress(self, value):
        """更新进度条"""
        self.progress.set(value / 100)

    def update_status(self, message):
        """更新状态标签"""
        self.status_label.configure(text=message)

    def decryption_complete(self, success_count, total_files):
        """解密完成"""
        messagebox.showinfo(
            "解密完成",
            f"处理完成!\n成功: {success_count}/{total_files} 个文件\n解密后的文件保存在原文件同目录的decrypted文件夹中"
        )
        self.update_status("解密完成")

    def run(self):
        """运行界面"""
        self.root.mainloop()
