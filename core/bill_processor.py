import os
import csv
import json
import logging
from datetime import datetime
from pathlib import Path
from openai import OpenAI
from .feishu_api import FeishuAPI
from .log import logger
from .file_processor import FileProcessor
import openpyxl

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_SAVE_PATH = os.path.abspath(os.path.join(CURRENT_DIR, '..'))

class BillProcessor:
    def __init__(self, config_path="config.json"):
        """
        初始化账单处理器

        参数:
            config_path (str): 配置文件路径
        """
        self.config_path = config_path
        self.config = self.load_config(self.config_path)
        self.feishu_client = self.initialize_feishu_client()
        self.siliconflow_client = None
        self.volcengine_client = None
        self.initialize_model_clients()

    def load_config(self, config_path):
        """加载配置文件"""
        if not os.path.exists(config_path):
            raise FileNotFoundError(f"配置文件 {config_path} 不存在")

        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def initialize_feishu_client(self):
        """初始化飞书客户端"""
        return FeishuAPI(
            app_id=self.config["app_id"],
            app_secret=self.config["app_secret"],
            spreadsheet_token=self.config["spreadsheet_token"],
            sheet_id=self.config["sheet_id"],
            app_token=self.config["app_token"],
            table_id=self.config["table_id"]
        )

    def initialize_model_clients(self):
        """初始化AI模型客户端"""
        try:
            self.siliconflow_client = OpenAI(
                api_key=self.config["siliconflow_api_key"],
                base_url="https://api.siliconflow.cn/v1"
            )

            self.volcengine_client = OpenAI(
                api_key=self.config["ARK_API_KEY"],
                base_url="https://ark.cn-beijing.volces.com/api/v3"
            )
        except Exception as e:
            logger.error(f"初始化模型客户端失败: {e}")
            raise

    def process_alipay_bill(self, file_path, update_progress, log_queue, existing_ids=None):
        """
        处理支付宝账单CSV文件

        参数:
            file_path (str): 支付宝账单文件路径
            update_progress (function): 更新进度条的回调函数
            log_queue (Queue): 日志队列
        """
        with open(file_path, "r", encoding="gbk", errors="ignore") as csvfile:
            reader = csv.reader(csvfile)
            rows = list(reader)

            # 跳过前25行无效内容
            valid_rows = rows[25:]
            total_rows = len(valid_rows)
            update_progress("alipay", 0, total_rows)

            # 按时间升序排列 valid_rows
            valid_rows.sort(key=lambda row: datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S"))

            # 检查上次处理的行
            last_row = self.config.get("alipay_last_row")
            if last_row:
                try:
                    last_processed_index = valid_rows.index(last_row)
                    valid_rows = valid_rows[last_processed_index + 1:]
                except ValueError:
                    pass

            for index, row in enumerate(valid_rows):
                try:
                    # 跳过不计收支和金额为0的交易
                    if row[5] == "不计收支" or float(row[6]) == 0 or row[8] == "交易关闭":
                        continue

                    # 查重保护：表中已存在该交易单号则跳过（不传 existing_ids 时行为不变）
                    tid = str(row[9]).strip() if len(row) > 9 and row[9] else ""
                    if existing_ids and tid and tid in existing_ids:
                        log_queue.put(f"跳过表中已存在的记录: {tid}")
                        continue

                    log_queue.put(f"正在上传支付宝账单: {row}")

                    # 准备数据
                    row_data = [
                        row[1],  # 交易分类
                        int(datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").timestamp() * 1000),  # 时间戳
                        row[4],  # 商品说明
                        "支付宝",  # 支付方式
                        row[5],  # 收/支
                        float(row[6]),  # 金额
                        "日常消费",
                        tid  # 交易单号
                    ]

                    # 映射到飞表格式
                    mapped_data = {
                        key: row_data[idx] for idx, key in enumerate(self.config["table_colums"].values())
                    }

                    # 上传到飞书
                    if self.feishu_client.append_row2table(mapped_data):
                        self.config["alipay_last_row"] = row
                        # 更新配置文件（断点续传）
                        Path(self.config_path).write_text(json.dumps(self.config, ensure_ascii=False, indent=4), encoding="utf-8")
                        log_queue.put(f"成功上传支付宝账单: {row}")
                    else:
                        logger.error(f"上传支付宝记录失败: {row}")

                    # 更新进度条
                    update_progress("alipay", index + 1, total_rows)

                except Exception as e:
                    logger.error(f"处理支付宝行时出错: {row}, 错误: {e}")
                    continue

            update_progress("alipay", total_rows, total_rows)

    def process_wechat_bill(self, file_path, update_progress, log_queue, existing_ids=None):
        """
        处理微信账单CSV文件

        参数:
            file_path (str): 微信账单文件路径
            update_progress (function): 更新进度条的回调函数
            log_queue (Queue): 日志队列
        """
        with open(file_path, "r", encoding="utf-8-sig", errors="ignore") as csvfile:
            reader = csv.reader(csvfile)
            rows = list(reader)

            # 跳过前17行无效内容
            valid_rows = rows[17:]
            total_rows = len(valid_rows)
            update_progress("wechat", 0, total_rows)

            # 按时间升序排列 valid_rows
            valid_rows.sort(key=lambda row: datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S"))

            # 检查上次处理的行
            last_row = self.config.get("wechat_last_row")
            if last_row:
                try:
                    last_processed_index = valid_rows.index(last_row)
                    valid_rows = valid_rows[last_processed_index + 1:]
                except ValueError:
                    pass

            for index, row in enumerate(valid_rows):
                try:
                    log_queue.put(f"正在处理微信账单: {row}")

                    # 跳过不计收支的交易
                    if row[4] == "/" :
                        continue

                    # 查重保护：表中已存在该交易单号则跳过（不传 existing_ids 时行为不变）
                    tid = str(row[8]).strip() if len(row) > 8 and row[8] else ""
                    if existing_ids and tid and tid in existing_ids:
                        log_queue.put(f"跳过表中已存在的记录: {tid}")
                        continue

                    # 调用AI模型分类交易
                    parsed_data = self.call_model_api(row)
                    if not parsed_data:
                        logger.error(f"无法解析微信交易: {row}")
                        continue

                    # 准备数据
                    row_data = [
                        parsed_data["交易分类"],
                        int(datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").timestamp() * 1000),
                        parsed_data["商品说明"],
                        "微信支付",
                        row[4],  # 收/支
                        float(row[5][1:]),  # 金额(去掉¥符号)
                        "日常消费",
                        tid  # 交易单号
                    ]

                    # 映射到飞表格式
                    mapped_data = {
                        key: row_data[idx] for idx, key in enumerate(self.config["table_colums"].values())
                    }

                    # 上传到飞书
                    if self.feishu_client.append_row2table(mapped_data):
                        self.config["wechat_last_row"] = row
                        # 更新配置文件（断点续传）
                        Path(self.config_path).write_text(json.dumps(self.config, ensure_ascii=False, indent=4), encoding="utf-8")
                        log_queue.put(f"成功上传微信账单: {row}")
                    else:
                        logger.error(f"上传微信记录失败: {row}")

                    # 更新进度条
                    update_progress("wechat", index + 1, total_rows)

                except Exception as e:
                    logger.error(f"处理微信行时出错: {row}, 错误: {e}")
                    continue

            update_progress("wechat", total_rows, total_rows)

    def process_wechat_bill_new(self, file_path, update_progress, log_queue, existing_ids=None):
        """
        处理微信账单XLSX文件

        参数:
            file_path (str): 微信账单文件路径（.xlsx）
            update_progress (function): 更新进度条的回调函数
            log_queue (Queue): 日志队列
        """
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))

        # 跳过前17行无效内容，第18行是表头，第19行开始是数据
        valid_rows = rows[18:]
        total_rows = len(valid_rows)
        update_progress("wechat", 0, total_rows)

        # 按时间升序排列 valid_rows（row[0]已经是datetime对象）
        valid_rows.sort(key=lambda row: row[0] if row and len(row) > 0 and row[0] else datetime.min)

        # 检查上次处理的行（稳健版）
        last_row = self.config.get("wechat_last_row")
        if last_row:
            try:
                last_processed_index = None
                # 获取 last_row 的关键信息（交易时间和单号）用于匹配
                last_row_time = last_row[0] if (len(last_row) > 0 and last_row[0]) else None
                last_row_transaction_id = last_row[8] if (len(last_row) > 8 and last_row[8]) else None

                for idx, vr in enumerate(valid_rows):
                    if not vr or len(vr) < 10:
                        continue

                    vr_time_str = None
                    vr_transaction_id = None

                    if isinstance(vr[0], datetime):
                        vr_time_str = vr[0].strftime("%Y-%m-%d %H:%M:%S")
                    else:
                        vr_time_str = str(vr[0])

                    if len(vr) > 8:
                        vr_transaction_id = str(vr[8])

                    # 优先用交易单号匹配，次之用时间匹配
                    match_found = False
                    if last_row_transaction_id and vr_transaction_id:
                        if last_row_transaction_id == vr_transaction_id:
                            match_found = True
                    elif last_row_time and vr_time_str:
                        if last_row_time == vr_time_str:
                            match_found = True

                    if match_found:
                        last_processed_index = idx
                        logger.info(f"找到上次处理的记录（索引={idx}）")
                        break

                if last_processed_index is not None:
                    valid_rows = valid_rows[last_processed_index + 1:]
                    logger.info(f"跳过前 {last_processed_index + 1} 条已处理记录")
            except Exception as e:
                logger.error(f"查找上次处理的行时出错: {e}")
                # 出错时忽略，继续处理全部 valid_rows
                pass

        for index, row in enumerate(valid_rows):
            try:
                log_queue.put(f"正在处理微信账单: {row}")

                # 跳过不计收支的交易
                if row[4] == "/":
                    continue

                # 查重保护：表中已存在该交易单号则跳过（不传 existing_ids 时行为不变）
                tid = str(row[8]).strip() if len(row) > 8 and row[8] is not None else ""
                if existing_ids and tid and tid in existing_ids:
                    log_queue.put(f"跳过表中已存在的记录: {tid}")
                    continue

                # 调用AI模型分类交易
                parsed_data = self.call_model_api(row)
                if not parsed_data:
                    logger.error(f"无法解析微信交易: {row}")
                    continue

                # 准备数据
                row_data = [
                    parsed_data["交易分类"],
                    int(row[0].timestamp() * 1000),  # row[0] is datetime object
                    parsed_data["商品说明"],
                    "微信支付",
                    row[4],  # 收/支
                    float(row[5]),  # row[5] is already a float
                    "日常消费",
                    tid  # 交易单号
                ]

                # 映射到飞表格式
                mapped_data = {
                    key: row_data[idx] for idx, key in enumerate(self.config["table_colums"].values())
                }

                # 上传到飞书
                if self.feishu_client.append_row2table(mapped_data):
                    # 将行中的 datetime 转换为字符串以便 JSON 序列化
                    serializable_row = []
                    for item in row:
                        if isinstance(item, datetime):
                            serializable_row.append(item.strftime("%Y-%m-%d %H:%M:%S"))
                        else:
                            serializable_row.append(item)
                    self.config["wechat_last_row"] = serializable_row
                    # 更新配置文件（断点续传）
                    Path(self.config_path).write_text(json.dumps(self.config, ensure_ascii=False, indent=4), encoding="utf-8")
                    log_queue.put(f"成功上传微信账单: {row}")
                else:
                    logger.error(f"上传微信记录失败: {row}")

                # 更新进度条
                update_progress("wechat", index + 1, total_rows)

            except Exception as e:
                logger.error(f"处理微信行时出错: {row}, 错误: {e}")
                continue

        update_progress("wechat", total_rows, total_rows)

    def call_model_api(self, row_data):
        """
        调用AI模型API分类交易

        参数:
            row_data (list): 单行交易数据

        返回:
            dict: 包含分类和商品说明的字典
        """
        prompt = self.config["model_config"]["prompt"]

        # 确保每个字段都被正确地转为字符串，特别是 datetime 对象
        fields = []
        for i, item in enumerate(row_data):
            if isinstance(item, datetime):
                fields.append(item.strftime("%Y-%m-%d %H:%M:%S"))
            elif isinstance(item, float):
                fields.append(f"{item:.2f}")
            elif item is None:
                fields.append("/")
            else:
                fields.append(str(item))

        content = (
            f"交易时间: {fields[0]}, 交易类型: {fields[1]}, "
            f"交易对方: {fields[2]}, 商品: {fields[3]}, "
            f"收/支: {fields[4]}, 金额: {fields[5]}, "
            f"支付方式: {fields[6]}, 当前状态: {fields[7]}, "
            f"交易单号: {fields[8]}, 商户单号: {fields[9]}, 备注: {fields[10]}"
        )

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": content}
        ]

        # 优先调用硅基流动API
        try:
            completion = self.siliconflow_client.chat.completions.create(
                model=self.config["model_config"]["model"],
                messages=messages,
                max_tokens=self.config["model_config"]["max_tokens"],
                temperature=self.config["model_config"]["temperature"]
            )
            response = completion.choices[0].message.content
            return self._parse_model_response(response)

        except Exception as e:
            logger.error(f"硅基流动API调用失败: {e}, 尝试火山引擎API")

            try:
                completion = self.volcengine_client.chat.completions.create(
                    model=self.config["model_config"]["volcengine_model"],
                    messages=messages
                )
                response = completion.choices[0].message.content
                return self._parse_model_response(response)

            except Exception as e:
                logger.error(f"火山引擎API调用失败: {e}")
                return None

    def _parse_model_response(self, response):
        """
        解析模型响应

        参数:
            response (str): 模型响应文本

        返回:
            dict: 包含分类和商品说明的字典
        """
        try:
            lines = [line.strip() for line in response.split("\n") if line.strip()]
            return {
                "交易分类": lines[0].split("：")[1].strip(),
                "商品说明": lines[1].split("：")[1].strip()
            }
        except Exception as e:
            logger.error(f"解析模型响应失败: {response}, 错误: {e}")
            return None

    def get_latest_csv(self, folder_path):
        """
        获取指定文件夹中最新的CSV文件

        参数:
            folder_path (str): 文件夹路径

        返回:
            str: 最新CSV文件路径
        """
        if not os.path.exists(folder_path):
            raise FileNotFoundError(f"文件夹 {folder_path} 不存在")

        csv_files = [
            os.path.join(folder_path, f)
            for f in os.listdir(folder_path)
            if f.endswith(".csv")
        ]

        if not csv_files:
            raise FileNotFoundError(f"文件夹 {folder_path} 中没有CSV文件")

        return max(csv_files, key=os.path.getmtime)

if __name__ == "__main__":
    # 示例用法
    processor = BillProcessor(os.path.join(BASE_SAVE_PATH, "config.json"))

    def update_progress(source, current, total):
        progress = int((current / total) * 100)
        print(f"{source} 进度: {progress}%")

    # 处理支付宝账单
    alipay_file = processor.get_latest_csv("支付宝账单")
    alipay_success, alipay_total = processor.process_alipay_bill(alipay_file, update_progress)
    print(f"支付宝账单处理完成: 成功 {alipay_success}/{alipay_total}")

    # # 处理微信账单
    # wechat_file = processor.get_latest_csv("微信账单")
    # wechat_success, wechat_total = processor.process_wechat_bill(wechat_file, update_progress)
    # print(f"微信账单处理完成: 成功 {wechat_success}/{wechat_total}")
