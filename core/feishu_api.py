# feishu_api.py
import ipaddress
import socket
import requests
from requests_toolbelt import MultipartEncoder
import json
from .log import logger
from .security import safe_url
import time
import os
from urllib.parse import urlparse

FEISHU_BASE_URL = "https://open.feishu.cn/"
FEISHU_HOSTS = {"open.feishu.cn"}


def _feishu_url(path):
    """构造并校验飞书开放平台 URL：仅允许 https + 固定域名前缀，防 SSRF"""
    url = FEISHU_BASE_URL + path
    if not url.startswith(FEISHU_BASE_URL):
        raise ValueError(f"URL 越界: {url}")
    return safe_url(url, allowed_hosts=FEISHU_HOSTS)


class FeishuAPI:
    def __init__(self, app_id, app_secret, spreadsheet_token, sheet_id, app_token, table_id):
        self.app_id = app_id
        self.app_secret = app_secret
        self.spreadsheet_token = spreadsheet_token
        self.sheet_id = sheet_id
        self.app_token = app_token
        self.table_id = table_id
        self.access_token = None
        self.token_expires_at = 0  # 用于记录 access_token 的过期时间

    def _get_access_token(self):
        """获取飞书访问令牌"""
        headers = {
            "Content-Type": "application/json"
        }
        data = {
            "app_id": self.app_id,
            "app_secret": self.app_secret
        }

        try:
            response = requests.post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                                     headers=headers, json=data, allow_redirects=False)
            result = response.json()

            if result.get("code") == 0:
                self.access_token = result.get("tenant_access_token")
                # 记录过期时间，当前时间 + 有效期（秒） - 缓冲时间（如 60 秒）
                self.token_expires_at = time.time() + result.get("expire", 0) - 60
                logger.info("[FeishuAPI] Access token updated successfully.")
                return self.access_token
            else:
                logger.error(f"[FeishuAPI] Get access token failed: {result}")
                return None

        except Exception as e:
            logger.error(f"[FeishuAPI] Get access token error: {str(e)}")
            return None

    def _ensure_access_token(self):
        """确保 access_token 有效"""
        if not self.access_token or time.time() >= self.token_expires_at:
            self._get_access_token()

    def append_row(self, values):
        """添加一行数据到飞书表格"""
        self._ensure_access_token()
        if not self.access_token:
            raise Exception("Failed to get access token")

        url = FEISHU_BASE_URL + f"open-apis/sheets/v2/spreadsheets/{self.spreadsheet_token}/values_append"
        # SSRF 防护：协议/host 白名单 + DNS 解析阻断私网/环回/保留/链路本地地址
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "open.feishu.cn":
            raise ValueError(f"URL 校验失败: {url}")
        for info in socket.getaddrinfo(parsed.hostname, parsed.port or 443):
            addr = ipaddress.ip_address(info[4][0])
            if (addr.is_loopback or addr.is_private or addr.is_reserved
                    or addr.is_link_local or addr.is_multicast or addr.is_unspecified):
                raise ValueError(f"host 解析到禁用地址: {parsed.hostname} -> {addr}")
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
        data = {
            "valueRange": {
                "range": f"{self.sheet_id}",
                "values": [values]
            }
        }

        try:
            response = requests.post(url, headers=headers, json=data, allow_redirects=False)
            result = response.json()

            if result.get("code") == 0:
                return True
            elif result.get("code") == 99991663:  # Token 过期
                logger.warning("[FeishuAPI] Access token expired, refreshing token.")
                self._get_access_token()
                return self.append_row(values)  # 重试
            else:
                logger.error(f"[FeishuAPI] Append row failed: {result}")
                return False

        except Exception as e:
            logger.error(f"[FeishuAPI] Append row error: {str(e)}")
            return False

    def append_row2table(self, values):
        """添加一行数据到飞书多维表"""
        self._ensure_access_token()
        if not self.access_token:
            raise Exception("Failed to get access token")

        url = _feishu_url(f"open-apis/bitable/v1/apps/{self.app_token}/tables/{self.table_id}/records")
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
        data = {
            "fields": values
        }

        try:
            response = requests.post(url, headers=headers, json=data, allow_redirects=False)
            result = response.json()

            if result.get("code") == 0:
                return True
            elif result.get("code") == 99991663:  # Token 过期
                logger.warning("[FeishuAPI] Access token expired, refreshing token.")
                self._get_access_token()
                return self.append_row2table(values)  # 重试
            else:
                logger.error(f"[FeishuAPI] Append row failed: {result}")
                return False

        except Exception as e:
            logger.error(f"[FeishuAPI] Append row error: {str(e)}")
            return False

    def search_records(self, filter_dict=None, field_names=None, page_size=500):
        """按条件搜索多维表记录（自动翻页）

        Args:
            filter_dict: records/search 的 filter 结构，None 表示查询全部记录
            field_names: 需要返回的字段名列表
        Returns:
            记录列表，每项为 {"record_id": ..., "fields": {...}}
        """
        self._ensure_access_token()
        if not self.access_token:
            raise Exception("Failed to get access token")

        url = _feishu_url(f"open-apis/bitable/v1/apps/{self.app_token}/tables/{self.table_id}/records/search")
        records = []
        page_token = ""
        while True:
            headers = {
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json"
            }
            # 注意：此接口的 page_size/page_token 是 URL 查询参数，放 body 里会被忽略导致死循环
            params = {"page_size": page_size}
            if page_token:
                params["page_token"] = page_token
            data = {}
            if field_names:
                data["field_names"] = field_names
            if filter_dict:
                data["filter"] = filter_dict

            response = requests.post(url, headers=headers, params=params, json=data, allow_redirects=False)
            result = response.json()

            if result.get("code") == 0:
                records.extend((result.get("data") or {}).get("items") or [])
                if not result["data"].get("has_more"):
                    break
                page_token = result["data"].get("page_token") or ""
                if not page_token:
                    break
            elif result.get("code") == 99991663:  # Token 过期
                logger.warning("[FeishuAPI] Access token expired, refreshing token.")
                self._get_access_token()
                records = []  # 用新 token 从头重拉，避免重复
                page_token = ""
            else:
                logger.error(f"[FeishuAPI] Search records failed: {result}")
                raise Exception(f"搜索多维表记录失败: code={result.get('code')}, msg={result.get('msg')}")

        return records

    def upload_file(self, parent_type, parent_node, file_path, file_name=None):
        """上传文件到飞书服务器
        Args:
            parent_type: 文件类型（如 'doc_image', 'bitable_image' 等）
            parent_node: 父节点 ID
            file_path: 文件的本地路径
            file_name: 上传后的文件名（可选）
        Returns:
            成功返回文件的 file_token，失败返回 None
        """
        self._ensure_access_token()
        if not self.access_token:
            raise Exception("Failed to get access token")

        url = _feishu_url("open-apis/drive/v1/medias/upload_all")

        try:
            file_size = os.path.getsize(file_path)
            file_name = file_name or os.path.basename(file_path)

            with open(file_path, 'rb') as f:
                data = {
                    'file_name': file_name,
                    'parent_type': parent_type,
                    'parent_node': parent_node,
                    'size': str(file_size),
                    'file':f,
                }
                multi_form = MultipartEncoder(data)
                headers = {
                    'Authorization': f'Bearer {self.access_token}',
                }
                headers['Content-Type'] = multi_form.content_type
                response = requests.request("POST", url, headers=headers, data=multi_form, allow_redirects=False)
                result = response.json()

                if result.get("code") == 0:
                    file_token = result.get("data", {}).get("file_token")
                    logger.info(f"[FeishuAPI] File uploaded successfully, file_token: {file_token}")
                    return file_token
                elif result.get("code") == 99991663:  # Token 过期
                    logger.warning("[FeishuAPI] Access token expired, refreshing token.")
                    self._get_access_token()
                    return self.upload_file(parent_type, parent_node, file_path, file_name)  # 重试
                else:
                    logger.error(f"[FeishuAPI] Upload file failed: {result}")
                    return None

        except Exception as e:
            logger.error(f"[FeishuAPI] Upload file error: {str(e)}")
            return None
