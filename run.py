#!/usr/bin/env python3
"""账单录入命令行入口（无 GUI，供终端 / agent 调用）

完整流程：从邮箱下载账单 zip -> 解压 -> AI 分类 -> 写入飞书多维表格
断点续传：config.json 中的 wechat_last_row / alipay_last_row 记录已处理进度，
中断后重新运行会自动跳过已录入的记录，不会重复记账。

用法示例（在项目根目录执行）:
    venv/bin/python run.py --wechat-pwd 123456
    venv/bin/python run.py --wechat-pwd 123456 --alipay-pwd 654321
    venv/bin/python run.py --wechat-pwd 123456 --skip-download   # zip 已在本地，只解压+录入
    venv/bin/python run.py --wechat-pwd 123456 --dry-run         # 验证模式，见 --dry-run 说明

解压密码也可以通过环境变量传入，避免出现在命令行 / shell 历史中:
    WECHAT_ZIP_PWD=123456 venv/bin/python run.py
"""

import argparse
import json
import os
import shutil
import sys
import tempfile

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)  # core/file_processor.py 以 cwd 定位账单文件夹
sys.path.insert(0, PROJECT_ROOT)

from core.bill_processor import BillProcessor
from core.email_handler import EmailHandler
from core.file_processor import FileProcessor

WECHAT_DIR = os.path.join(PROJECT_ROOT, "微信账单")
ALIPAY_DIR = os.path.join(PROJECT_ROOT, "支付宝账单")


class PrintQueue:
    """替代 GUI 日志队列：把每条日志实时打印到 stdout，供调用方监控进度"""

    def put(self, item, *args, **kwargs):
        print(str(item), flush=True)


def make_progress():
    """节流版进度回调：每满 10% 或全部完成时打印一行"""
    last_pct = {}

    def update(platform, current, total):
        if not total:
            return
        pct = int(current * 100 / total)
        if pct - last_pct.get(platform, -1) >= 10 or current == total:
            print(f"[进度] {platform}: {current}/{total} ({pct}%)", flush=True)
            last_pct[platform] = pct

    return update


def install_dry_run_mocks(processor, label):
    """注入模拟飞书客户端与模拟模型：不写飞书、不调用外部 AI 接口"""
    class MockFeishu:
        def __init__(self):
            self.count = 0

        def append_row2table(self, values):
            self.count += 1
            if self.count == 1:
                print(f"[dry-run] {label}首条模拟写入: {values}", flush=True)
            return True

    mock = MockFeishu()
    processor.feishu_client = mock
    processor.call_model_api = lambda row: {
        "交易分类": "DRY-RUN",
        "商品说明": (str(row[3]) if len(row) > 3 and row[3] else "")[:40],
    }
    return mock


def main():
    parser = argparse.ArgumentParser(
        description="账单录入 CLI：下载账单邮件 -> 解压 -> AI 分类 -> 写入飞书")
    parser.add_argument("--wechat-pwd", default=os.environ.get("WECHAT_ZIP_PWD", ""),
                        help="微信账单解压密码（默认读环境变量 WECHAT_ZIP_PWD）")
    parser.add_argument("--alipay-pwd", default=os.environ.get("ALIPAY_ZIP_PWD", ""),
                        help="支付宝账单解压密码（默认读环境变量 ALIPAY_ZIP_PWD）")
    parser.add_argument("--skip-download", action="store_true",
                        help="跳过从邮箱下载（本地已有账单 zip 时使用）")
    parser.add_argument("--dry-run", action="store_true",
                        help="验证模式：不下载邮件、不解压、不写飞书、不调用 AI；"
                             "断点写入临时配置副本（已清空），不影响真实进度。"
                             "此时密码参数仅用于选择要模拟哪个平台")
    args = parser.parse_args()

    if not args.wechat_pwd and not args.alipay_pwd:
        parser.error("至少提供 --wechat-pwd 或 --alipay-pwd（或对应环境变量）")

    real_config = os.path.join(PROJECT_ROOT, "config.json")
    config_path = real_config
    tmpdir = None

    if args.dry_run:
        tmpdir = tempfile.mkdtemp(prefix="autojizhang_dryrun_")
        config_path = os.path.join(tmpdir, "config.json")
        shutil.copy(real_config, config_path)
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        cfg.pop("wechat_last_row", None)  # 清除断点，模拟全量录入
        cfg.pop("alipay_last_row", None)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=4)
        print(f"[run] DRY-RUN 模式：使用临时配置 {config_path}（断点已清空）", flush=True)

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)

        # 1. 从邮箱下载账单（dry-run 固定跳过，保证零副作用）
        if args.skip_download or args.dry_run:
            print("[run] 跳过邮箱下载", flush=True)
        else:
            print("[run] 1/3 从邮箱下载账单 ...", flush=True)
            EmailHandler(cfg["88mail_name"], cfg["88mail_password"]).download_bill_files(
                wechat=bool(args.wechat_pwd), alipay=bool(args.alipay_pwd))

        # 2. 构建处理器（dry-run 下禁用外部模型客户端初始化）
        print("[run] 2/3 初始化处理器 ...", flush=True)
        if args.dry_run:
            BillProcessor.initialize_model_clients = lambda self: None
        processor = BillProcessor(config_path)

        log_queue = PrintQueue()
        progress = make_progress()

        # 3. 解压 + 录入
        print("[run] 3/3 解压并录入账单 ...", flush=True)
        if args.wechat_pwd:
            if not args.dry_run:
                FileProcessor.extract_zip_files(WECHAT_DIR, args.wechat_pwd)
            wechat_file = FileProcessor.get_latest_xlsx(WECHAT_DIR)
            if wechat_file:
                print(f"[run] 微信账单文件: {os.path.basename(wechat_file)}", flush=True)
                mock = install_dry_run_mocks(processor, "微信") if args.dry_run else None
                processor.process_wechat_bill_new(wechat_file, progress, log_queue)
                if mock:
                    print(f"[run] [dry-run] 微信模拟写入共 {mock.count} 条", flush=True)
            else:
                print("[run] 未找到微信账单 xlsx 文件", flush=True)

        if args.alipay_pwd:
            if not args.dry_run:
                FileProcessor.extract_zip_files(ALIPAY_DIR, args.alipay_pwd)
            alipay_file = FileProcessor.get_latest_csv(ALIPAY_DIR)
            if alipay_file:
                print(f"[run] 支付宝账单文件: {os.path.basename(alipay_file)}", flush=True)
                mock = install_dry_run_mocks(processor, "支付宝") if args.dry_run else None
                processor.process_alipay_bill(alipay_file, progress, log_queue)
                if mock:
                    print(f"[run] [dry-run] 支付宝模拟写入共 {mock.count} 条", flush=True)
            else:
                print("[run] 未找到支付宝账单 csv 文件", flush=True)

        print("[run] 全部完成", flush=True)

    except Exception as e:
        print(f"[run] [错误] {type(e).__name__}: {e}", flush=True)
        sys.exit(1)
    finally:
        if tmpdir:
            print(f"[run] dry-run 临时配置保留在: {tmpdir}", flush=True)


if __name__ == "__main__":
    main()
