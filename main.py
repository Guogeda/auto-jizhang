import os
import sys
import tkinter as tk
from tkinter import ttk
from gui.main_window import MainWindow
import json 

def main():
    # 创建主窗口
    root = tk.Tk()

    # 设置窗口标题和大小
    root.title("账单上传工具")
    root.geometry("800x600")

    # 创建应用程序实例
    app = MainWindow(root, None)  # 替换为 MainWindow

    # 运行主循环
    root.mainloop()


if __name__ == "__main__":
    # 检查必要的文件夹是否存在
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    required_folders = ["微信账单", "支付宝账单"]
    for folder in required_folders:
        folder_path = os.path.join(CURRENT_DIR, folder)
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)

    # 运行主程序
    main()