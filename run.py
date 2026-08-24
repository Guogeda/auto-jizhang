#!/usr/bin/env python3
"""账单录入命令行入口（无 GUI，供终端 / agent 调用）

完整流程：从邮箱下载账单 zip -> 解压 -> 查重 -> AI 分类 -> 写入飞书多维表格 -> 读回对账

进度与去重（三层保护）:
1. 断点续传：config.json 中的 wechat_last_row / alipay_last_row 记录已处理进度，
   中断后重新运行自动跳过已录入的记录（与手动 GUI 方案共享同一断点）
2. 交易单号查重：写入前按账单时间范围查询表中已有的交易单号，跳过已存在的记录；
   即使导入有重叠日期段的旧账单文件也不会重复
3. 读回对账：写入后重新查询表格，确认本次写入的记录都已存在，并汇报条数与金额合计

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
from pathlib import Path

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)  # core/file_processor.py 以 cwd 定位账单文件夹
sys.path.insert(0, PROJECT_ROOT)

from core.bill_processor import BillProcessor
from core.email_handler import EmailHandler
from core.feishu_api import FeishuAPI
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


class MockFeishu:
    """模拟飞书客户端：dry-run 不产生真实写入（查询仍是只读的真实请求）"""

    def __init__(self):
        self.count = 0

    def append_row2table(self, values):
        self.count += 1
        if self.count == 1:
            print(f"[dry-run] 首条模拟写入: {values}", flush=True)
        return True


class WriteTracker:
    """包装飞书客户端，统计本次写入的记录（对账用）"""

    def __init__(self, inner):
        self.inner = inner
        self.written = []  # 成功写入的完整字段字典
        self.failed = 0

    def append_row2table(self, values):
        ok = self.inner.append_row2table(values)
        if ok:
            self.written.append(values)
        else:
            self.failed += 1
        return ok


def extract_text(value):
    """把多维表文本字段值（字符串或富文本分段数组）统一转为字符串"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "".join(seg.get("text", "") for seg in value if isinstance(seg, dict)).strip()
    return str(value).strip()


def make_feishu_client(config):
    return FeishuAPI(
        app_id=config["app_id"],
        app_secret=config["app_secret"],
        spreadsheet_token=config["spreadsheet_token"],
        sheet_id=config["sheet_id"],
        app_token=config["app_token"],
        table_id=config["table_id"],
    )


def query_transaction_ids(config):
    """查询表中全部记录，返回 (交易单号集合, 记录总数)。只读操作。

    交易单号全局唯一，直接用全表集合查重，防护不限于时间窗口
    （也绕开了 search 接口对日期筛选格式的限制）。
    """
    client = make_feishu_client(config)
    records = client.search_records(field_names=["交易单号"])
    ids = set()
    for rec in records:
        tid = extract_text((rec.get("fields") or {}).get("交易单号"))
        if tid:
            ids.add(tid)
    return ids, len(records)


def dedup_guard(config, label):
    """录入前查重：返回表中已存在的交易单号集合；失败时返回 None（断点机制仍生效）"""
    try:
        ids, total = query_transaction_ids(config)
        print(f"[run] {label}: 表中共 {total} 条记录，其中 {len(ids)} 条带交易单号（查重依据）", flush=True)
        return ids
    except Exception as e:
        print(f"[run] {label}: 查重查询失败（{type(e).__name__}: {e}），降级为仅断点模式", flush=True)
        return None


def reconcile(config, tracker, label, dry_run):
    """录入后对账：统计写入条数与金额，并读回表格校验"""
    uploaded_ids = {v["交易单号"] for v in tracker.written if v.get("交易单号")}
    local_sum = sum(v.get("金额") or 0 for v in tracker.written)
    print(f"[run] {label}: 本次写入 {len(tracker.written)} 条"
          f"（失败 {tracker.failed} 条），金额合计 {local_sum:.2f} 元", flush=True)
    if dry_run:
        print(f"[run] {label}: dry-run 模式，跳过读回校验", flush=True)
        return
    if not uploaded_ids:
        return
    try:
        table_ids, _ = query_transaction_ids(config)
        missing = uploaded_ids - table_ids
        if missing:
            print(f"[run] ⚠ {label}: {len(missing)} 条已写入的记录未在读回中找到: {sorted(missing)}", flush=True)
        else:
            print(f"[run] ✓ {label}: 读回校验通过，{len(uploaded_ids)} 条新记录均已确认在表中", flush=True)
    except Exception as e:
        print(f"[run] {label}: 读回校验失败（{type(e).__name__}: {e}）", flush=True)


def main():
    parser = argparse.ArgumentParser(
        description="账单录入 CLI：下载账单邮件 -> 解压 -> 查重 -> AI 分类 -> 写入飞书 -> 对账")
    parser.add_argument("--wechat-pwd", default=os.environ.get("WECHAT_ZIP_PWD", ""),
                        help="微信账单解压密码（默认读环境变量 WECHAT_ZIP_PWD）")
    parser.add_argument("--alipay-pwd", default=os.environ.get("ALIPAY_ZIP_PWD", ""),
                        help="支付宝账单解压密码（默认读环境变量 ALIPAY_ZIP_PWD）")
    parser.add_argument("--skip-download", action="store_true",
                        help="跳过从邮箱下载（本地已有账单 zip 时使用）")
    parser.add_argument("--dry-run", action="store_true",
                        help="验证模式：不下载邮件、不解压、不写飞书、不调用 AI；"
                             "会真实查询表格做查重预览（只读），断点写入临时配置副本（已清空）。"
                             "此时密码参数仅用于选择要模拟哪个平台")
    parser.add_argument("--check", action="store_true",
                        help="配置自检：只读查询飞书表格验证凭据与权限，不需要账单文件和密码")
    args = parser.parse_args()

    if not args.check and not args.wechat_pwd and not args.alipay_pwd:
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
        Path(config_path).write_text(json.dumps(cfg, ensure_ascii=False, indent=4), encoding="utf-8")
        print(f"[run] DRY-RUN 模式：使用临时配置 {config_path}（断点已清空）", flush=True)

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)

        if args.check:
            ids, total = query_transaction_ids(cfg)
            print(f"[check] ✓ 飞书连接正常：表中共 {total} 条记录，其中 {len(ids)} 条带交易单号（查重可用）", flush=True)
            return

        # 1. 从邮箱下载账单（dry-run 固定跳过，保证不产生真实副作用）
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
        if args.dry_run:
            processor.call_model_api = lambda row: {
                "交易分类": "DRY-RUN",
                "商品说明": (str(row[3]) if len(row) > 3 and row[3] else "")[:40],
            }

        log_queue = PrintQueue()
        progress = make_progress()

        # 3. 解压 + 查重 + 录入 + 对账
        print("[run] 3/3 解压并录入账单 ...", flush=True)
        if args.wechat_pwd:
            if not args.dry_run:
                FileProcessor.extract_zip_files(WECHAT_DIR, args.wechat_pwd)
            wechat_file = FileProcessor.get_latest_xlsx(WECHAT_DIR)
            if wechat_file:
                print(f"[run] 微信账单文件: {os.path.basename(wechat_file)}", flush=True)
                existing = dedup_guard(cfg, "微信")
                tracker = WriteTracker(MockFeishu() if args.dry_run else processor.feishu_client)
                processor.feishu_client = tracker
                processor.process_wechat_bill_new(wechat_file, progress, log_queue, existing_ids=existing)
                reconcile(cfg, tracker, "微信", args.dry_run)
            else:
                print("[run] 未找到微信账单 xlsx 文件", flush=True)

        if args.alipay_pwd:
            if not args.dry_run:
                FileProcessor.extract_zip_files(ALIPAY_DIR, args.alipay_pwd)
            alipay_file = FileProcessor.get_latest_csv(ALIPAY_DIR)
            if alipay_file:
                print(f"[run] 支付宝账单文件: {os.path.basename(alipay_file)}", flush=True)
                existing = dedup_guard(cfg, "支付宝")
                tracker = WriteTracker(MockFeishu() if args.dry_run else processor.feishu_client)
                processor.feishu_client = tracker
                processor.process_alipay_bill(alipay_file, progress, log_queue, existing_ids=existing)
                reconcile(cfg, tracker, "支付宝", args.dry_run)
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
