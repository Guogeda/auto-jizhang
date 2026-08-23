# gui/main_window.py
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import threading
import logging
from queue import Queue
import os
import json
from core.bill_processor import BillProcessor
from core.email_handler import EmailHandler
from core.file_processor import FileProcessor
from core.log import logger
from core.feishu_api import FeishuAPI

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_SAVE_PATH = os.path.abspath(os.path.join(CURRENT_DIR, '..'))

class MainWindow:
    def __init__(self, root, controller):
        self.root = root
        # 确保 controller 不为 None
        if controller is None:
            self.controller = self.default_controller()
        else:
            self.controller = controller
        self.root.title("账单上传工具")
        self.root.geometry("800x600")

        # 加载配置文件
        self.config_path = os.path.join(BASE_SAVE_PATH, "config.json")
        if not os.path.exists(self.config_path):
            raise FileNotFoundError("配置文件 config.json 不存在")
        with open(self.config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)

        # 初始化进度变量
        self.alipay_progress = tk.IntVar()
        self.wechat_progress = tk.IntVar()
        
        # 创建UI组件
        self.create_widgets()
        
        # 启动日志更新线程
        self.log_queue = Queue()
        self.start_log_updater()
    
    def default_controller(self):
        """提供默认的控制器实现"""
        class DefaultController:
            def start_upload_process(self, config, config_path, wechat_pwd, alipay_pwd, update_progress, log_queue, enable_start_button):
                """执行上传流程"""
                try:
                    # 1. 下载账单
                    EmailHandler1 = EmailHandler(config["88mail_name"], config["88mail_password"])
                    EmailHandler1.download_bill_files(wechat=bool(wechat_pwd), alipay=bool(alipay_pwd))
                    log_queue.put("账单下载完成")

                    BillProcessor1 = BillProcessor(config_path)

                    # 根据用户输入的密码决定处理逻辑
                    if wechat_pwd:
                        log_queue.put("处理微信账单")
                        wechat_latest_zip_path = os.path.join(BASE_SAVE_PATH, "微信账单")
                        FileProcessor.extract_zip_files(wechat_latest_zip_path, wechat_pwd)
                        log_queue.put("微信账单解压完成")
                        wechat_xlsx = FileProcessor.get_latest_xlsx(wechat_latest_zip_path)
                        if wechat_xlsx:
                            BillProcessor1.process_wechat_bill_new(wechat_xlsx, update_progress, log_queue)
                            log_queue.put("微信账单上传完成")

                    if alipay_pwd:
                        log_queue.put("处理支付宝账单")
                        alipay_latest_zip_path = os.path.join(BASE_SAVE_PATH, "支付宝账单")
                        FileProcessor.extract_zip_files(alipay_latest_zip_path, alipay_pwd)
                        log_queue.put("支付宝账单解压完成")
                        alipay_csv = FileProcessor.get_latest_csv(alipay_latest_zip_path)
                        if alipay_csv:
                            BillProcessor1.process_alipay_bill(alipay_csv, update_progress, log_queue)
                            log_queue.put("支付宝账单上传完成")

                except Exception as e:
                    log_queue.put(f"上传流程中发生错误: {str(e)}")
                finally:
                    enable_start_button()

        return DefaultController()

    def create_widgets(self):
        """创建所有UI组件"""
        # 主框架
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 密码输入部分
        self.create_password_section(main_frame)
        
        # 进度显示部分
        self.create_progress_section(main_frame)
        
        # 日志显示部分
        self.create_log_section(main_frame)
        
        # 按钮部分
        self.create_button_section(main_frame)
        
        # 配置网格权重
        main_frame.columnconfigure(0, weight=1)
    
    def create_password_section(self, parent):
        """创建密码输入区域"""
        password_frame = ttk.LabelFrame(parent, text="解压密码设置", padding="10")
        password_frame.pack(fill=tk.X, pady=5)
        
        # 微信密码
        ttk.Label(password_frame, text="微信解压密码:").grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.wechat_pwd_entry = ttk.Entry(password_frame)
        self.wechat_pwd_entry.grid(
            row=0, column=1, sticky=tk.EW, padx=5, pady=5)
        
        # 支付宝密码
        ttk.Label(password_frame, text="支付宝解压密码:").grid(
            row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.alipay_pwd_entry = ttk.Entry(password_frame)
        self.alipay_pwd_entry.grid(
            row=1, column=1, sticky=tk.EW, padx=5, pady=5)
        
        # 配置网格权重
        password_frame.columnconfigure(1, weight=1)
    
    def create_progress_section(self, parent):
        """创建进度显示区域"""
        progress_frame = ttk.LabelFrame(parent, text="上传进度", padding="10")
        progress_frame.pack(fill=tk.X, pady=5)
        
        # 支付宝进度
        ttk.Label(progress_frame, text="支付宝进度:").grid(
            row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.alipay_progress_bar = ttk.Progressbar(
            progress_frame, variable=self.alipay_progress, maximum=100)
        self.alipay_progress_bar.grid(
            row=0, column=1, sticky=tk.EW, padx=5, pady=5)
        self.alipay_progress_label = ttk.Label(progress_frame, text="0%")
        self.alipay_progress_label.grid(
            row=0, column=2, padx=5, pady=5)
        
        # 微信进度
        ttk.Label(progress_frame, text="微信进度:").grid(
            row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.wechat_progress_bar = ttk.Progressbar(
            progress_frame, variable=self.wechat_progress, maximum=100)
        self.wechat_progress_bar.grid(
            row=1, column=1, sticky=tk.EW, padx=5, pady=5)
        self.wechat_progress_label = ttk.Label(progress_frame, text="0%")
        self.wechat_progress_label.grid(
            row=1, column=2, padx=5, pady=5)
        
        # 配置网格权重
        progress_frame.columnconfigure(1, weight=1)
    
    def create_log_section(self, parent):
        """创建日志显示区域"""
        log_frame = ttk.LabelFrame(parent, text="日志信息", padding="10")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=15, state='disabled')
        self.log_text.pack(fill=tk.BOTH, expand=True)
    
    def create_button_section(self, parent):
        """创建按钮区域"""
        button_frame = ttk.Frame(parent)
        button_frame.pack(fill=tk.X, pady=5)
        
        self.start_button = ttk.Button(
            button_frame, text="开始上传", command=self.start_upload)
        self.start_button.pack(side=tk.LEFT, padx=5)
        
        ttk.Button(
            button_frame, text="清除日志", command=self.clear_log).pack(
                side=tk.LEFT, padx=5)
        
        ttk.Button(
            button_frame, text="退出", command=self.root.quit).pack(
                side=tk.RIGHT, padx=5)
    
    def start_upload(self):
        """开始上传流程"""
        wechat_pwd = self.wechat_pwd_entry.get()
        alipay_pwd = self.alipay_pwd_entry.get()

        if not wechat_pwd and not alipay_pwd:
            messagebox.showwarning("警告", "请输入至少一个解压密码")
            return

        # 禁用开始按钮
        self.start_button.config(state=tk.DISABLED)

        # 重置进度
        self.alipay_progress.set(0)
        self.wechat_progress.set(0)
        self.alipay_progress_label.config(text="0%")
        self.wechat_progress_label.config(text="0%")

        # 启动解压和处理线程
        threading.Thread(
            target=self.controller.start_upload_process,
            args=(
                self.config,
                self.config_path,
                wechat_pwd, 
                alipay_pwd, 
                self.update_progress, 
                self.log_queue,
                self.enable_start_button
            ),
            daemon=True
        ).start()

    def update_progress(self, platform, current, total):
        """更新进度条"""
        progress = int((current / total) * 100)
        if platform == "alipay":
            self.alipay_progress.set(progress)
            self.alipay_progress_label.config(text=f"{progress}%")
        elif platform == "wechat":
            self.wechat_progress.set(progress)
            self.wechat_progress_label.config(text=f"{progress}%")
    
    def clear_log(self):
        """清除日志"""
        self.log_text.config(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.config(state='disabled')
    
    def start_log_updater(self):
        """启动日志更新线程"""
        def log_updater():
            while True:
                try:
                    # 从队列获取日志消息
                    log_entry = self.log_queue.get_nowait()

                    # 更新日志显示
                    self.log_text.config(state='normal')
                    self.log_text.insert(tk.END, log_entry + "\n")
                    self.log_text.see(tk.END)
                    self.log_text.config(state='disabled')

                    # 处理完成后通知队列
                    self.log_queue.task_done()
                except:
                    # 队列为空时短暂休眠
                    self.root.after(100, log_updater)
                    break

        # 启动日志更新线程
        threading.Thread(target=log_updater, daemon=True).start()
    
    def enable_start_button(self):
        """启用开始按钮"""
        self.start_button.config(state=tk.NORMAL)
    
    def show_error(self, message):
        """显示错误消息"""
        messagebox.showerror("错误", message)