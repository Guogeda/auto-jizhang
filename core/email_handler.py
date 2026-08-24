from imbox import Imbox
import ssl
import re
import os
import requests
from datetime import datetime
import json
from pathlib import Path
from urllib.parse import urlparse
from .log import logger
from .security import safe_url, safe_filename

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_SAVE_PATH = os.path.abspath(os.path.join(CURRENT_DIR, '..'))

BILL_DOWNLOAD_HOSTS = {"tenpay.wechatpay.cn", "download.bill.weixin.qq.com"}


def _validated_bill_url(link):
    """账单下载链接防 SSRF 校验：仅允许 https + 微信支付账单域名，返回校验后的 URL"""
    parsed = urlparse(link)
    if parsed.scheme != "https" or parsed.hostname not in BILL_DOWNLOAD_HOSTS:
        raise ValueError(f"账单下载链接域名校验失败: {link}")
    return safe_url(link, allowed_hosts=BILL_DOWNLOAD_HOSTS)


class EmailHandler:
    def __init__(self, email, password):
        self.email = email
        self.password = password

    def download_bill_files(self, wechat=True, alipay=True):
        """从邮箱下载账单文件"""
        try:
            # 创建忽略 SSL 验证的上下文
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE

            with Imbox('imap.88.com', self.email, self.password,
                      ssl=True, ssl_context=ssl_context) as imbox:
                logger.info("邮箱登录成功!")

                # 获取所有邮件
                all_messages = list(imbox.messages())
                logger.info(f"共找到 {len(all_messages)} 封邮件")

                # 获取最新的三封邮件
                latest_three_messages = all_messages[-3:]

                wechat_processed = False
                alipay_processed = False

                # 从末尾到开头循环处理邮件
                for uid, message in reversed(latest_three_messages):
                    sender = message.sent_from[0]['email'] if message.sent_from else "未知发件人"

                    if wechat and "wechatpay@tencent.com" in sender and not wechat_processed:
                        self._process_wechat_message(message)
                        wechat_processed = True

                    if alipay and "service@mail.alipay.com" in sender and not alipay_processed:
                        self._process_alipay_message(message)
                        alipay_processed = True
        except Exception as e:
            logger.error(f"下载账单文件失败: {str(e)}")
            raise

    def _process_wechat_message(self, message):
        """处理微信支付邮件"""
        logger.info("找到微信支付邮件")

        # 提取下载链接
        html_body = message.body.get('html', [])
        if html_body:
            html_content = html_body[0]
            # download_links = re.findall(r'href="(https://download\.bill\.weixin\.qq\.com/[^"]+)"', html_content)
            download_links = re.findall(r'href="(https://tenpay\.wechatpay\.cn/userroll/userbilldownload/downloadfilefromemail\?[^"]+)"', html_content)
            # href="https://tenpay.wechatpay.cn/userroll/userbilldownload/downloadfilefromemail?
            if download_links:
                for link in download_links:
                    logger.info(f"找到微信账单下载链接: {link}")
                    url = _validated_bill_url(link)
                    response = requests.get(url, allow_redirects=False)
                    if response.status_code == 200:
                        if "当前文件下载次数已超出限制" not in response.text:
                            folder_path = os.path.join(BASE_SAVE_PATH, "微信账单")
                            os.makedirs(folder_path, exist_ok=True)

                            email_date = datetime.strptime(message.date, "%a, %d %b %Y %H:%M:%S %z").strftime("%y%m%d")
                            file_name = safe_filename(f"微信账单_{email_date}.zip")
                            file_path = os.path.join(folder_path, file_name)

                            Path(file_path).write_bytes(response.content)
                            logger.info(f"微信账单已下载到: {file_path}")
                        else:
                            logger.error("微信账单下载失败: 下载次数超出限制")
                    else:
                        logger.error(f"微信账单下载失败, 状态码: {response.status_code}")
            else:
                logger.warning("未找到微信账单下载链接")

    def _process_alipay_message(self, message):
        """处理支付宝提醒邮件"""
        logger.info("找到支付宝提醒邮件")

        # 检查附件
        if message.attachments:
            for attachment in message.attachments:
                # 附件文件名属不可信输入：清洗路径成分后再拼接
                filename = safe_filename(attachment.get('filename').encode('utf-8', errors='ignore').decode('utf-8'))
                logger.info(f"找到支付宝账单附件: {filename}")

                folder_path = os.path.join(BASE_SAVE_PATH, "支付宝账单")
                os.makedirs(folder_path, exist_ok=True)

                file_path = os.path.join(folder_path, filename)
                Path(file_path).write_bytes(attachment.get('content').read())
                logger.info(f"支付宝账单已保存到: {file_path}")
        else:
            logger.warning("支付宝邮件无附件")


if __name__ == "__main__":
    config_path = os.path.join(BASE_SAVE_PATH, "config.json")
    with open(config_path, "r", encoding="utf-8") as f:
                config = json.load(f)

    wechat_password = os.environ.get("WECHAT_ZIP_PWD", "")
    alipay_password = ""
    EmailHandler1 = EmailHandler(config["88mail_name"], config["88mail_password"])
    EmailHandler1.download_bill_files(wechat=bool(wechat_password), alipay=bool(alipay_password))
