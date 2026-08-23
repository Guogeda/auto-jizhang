import os
import shutil
import json
import openpyxl
import tempfile
from queue import Queue
from core.bill_processor import BillProcessor
from core.log import logger


def update_progress(platform, current, total):
    progress = int((current / total) * 100) if total else 100
    logger.info(f"{platform} 进度: {progress}%")


def main():
    """测试 BillProcessor.process_wechat_bill_new 的入口。

    行为：
    - 复制一份 `config.json` 到临时目录，避免修改原配置
    - 禁用模型客户端初始化（防止外部调用）
    - 注入一个模拟的飞书客户端（返回 True）和一个简易的模型解析函数
    - 使用工作区中指定的 XLSX 文件运行 `process_wechat_bill_new`
    """
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))

    # 原始配置和临时配置
    orig_config = os.path.join(CURRENT_DIR, "config.json")
    if not os.path.exists(orig_config):
        print("未找到 config.json，请确保它位于脚本同级目录。")
        return

    tmp_config = os.path.join(tempfile.gettempdir(), "test_config_wechat.json")
    shutil.copy(orig_config, tmp_config)

    # 禁用模型客户端初始化（避免尝试连接外部模型服务）
    BillProcessor.initialize_model_clients = lambda self: None

    # 实例化 BillProcessor（使用临时配置）
    bp = BillProcessor(tmp_config)

    # 注入模拟的 Feishu 客户端，避免真实网络请求
    class DummyFeishuClient:
        def __init__(self):
            self.calls = []

        def append_row2table(self, values):
            print("[DummyFeishu] append_row2table called with:", values)
            self.calls.append(values)
            return True

    dummy = DummyFeishuClient()
    bp.feishu_client = dummy

    # 注入一个简单的模型解析函数，直接返回固定分类与商品说明
    def fake_call_model_api(row):
        # row 来自 openpyxl 的 values 元组；第 3 列通常为商品/说明
        product = None
        try:
            product = row[3]
        except Exception:
            product = "商品说明"
        return {"交易分类": "测试分类", "商品说明": product or "商品说明"}

    bp.call_model_api = fake_call_model_api

    # 日志队列
    log_queue = Queue()

    # 目标文件（按用户要求的文件名）
    filename = "微信支付账单流水文件(20251226-20260105)——【解压密码可在微信支付公众号查看】.xlsx"
    file_path = os.path.join(CURRENT_DIR, "微信账单", filename)

    if not os.path.exists(file_path):
        print("目标文件不存在，请确认文件路径：", file_path)
        return

    # 运行第一次处理（会写入临时 config 的 wechat_last_row）
    print("开始第一次处理文件:", file_path)
    bp.process_wechat_bill_new(file_path, update_progress, log_queue)

    print("DummyFeishu 调用次数（第一次运行后）：", len(dummy.calls))

    # 读取临时 config，展示保存的 last_row 及其类型
    with open(tmp_config, 'r', encoding='utf-8') as f:
        cfg = json.load(f)

    last_row = cfg.get('wechat_last_row')
    print("\n临时 config 中 wechat_last_row 的类型:", type(last_row))
    print("临时 config 中 wechat_last_row 的值(repr):", repr(last_row))

    # 载入 xlsx，构造 valid_rows，用于比较演示
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    valid_rows = rows[17:]
    if valid_rows:
        print("valid_rows[0] 的类型:", type(valid_rows[0]))
        print("valid_rows[0] 的 repr:", repr(valid_rows[0]))
        try:
            print("valid_rows[0] == last_row?", valid_rows[0] == last_row)
        except Exception as e:
            print("比较 valid_rows[0] 和 last_row 时出错:", e)
        try:
            print("valid_rows[0] == tuple(last_row)?", valid_rows[0] == tuple(last_row) if last_row else None)
        except Exception as e:
            print("将 last_row 转为 tuple 比较时出错:", e)

    # 尝试在 valid_rows 中查找 last_row（与 process_wechat_bill_new 中的逻辑一致）
    try:
        idx = valid_rows.index(last_row)
        print("使用存储的 last_row 作为 list 在 valid_rows 中找到了索引:", idx)
    except ValueError:
        print("使用存储的 last_row 作为 list 在 valid_rows 中未找到（这会导致重复导入）")
    except Exception as e:
        print("查找索引时出现异常:", e)

    try:
        idx2 = valid_rows.index(tuple(last_row))
        print("将 last_row 转为 tuple 后在 valid_rows 中找到了索引:", idx2)
    except Exception as e:
        print("将 last_row 转为 tuple 后查找索引失败或出错:", e)

    # 清空日志队列方便第二次运行观察
    while not log_queue.empty():
        log_queue.get()

    # 第二次运行（如果未正确比较，会重复上传；如果已修复比较逻辑，则不会上传）
    print("\n开始第二次处理文件（用于验证是否重复导入）：", file_path)
    bp.process_wechat_bill_new(file_path, update_progress, log_queue)

    print("DummyFeishu 调用次数（第二次运行后）：", len(dummy.calls))

    print("\n日志队列输出（第二次运行）：")
    while not log_queue.empty():
        print(log_queue.get())

    # 清理临时配置
    try:
        os.remove(tmp_config)
    except Exception:
        pass


if __name__ == "__main__":
    main()