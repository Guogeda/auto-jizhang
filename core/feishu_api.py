# feishu_api.py
import requests
from requests_toolbelt import MultipartEncoder
import json
from .log import logger
import time
import os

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
        url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
        headers = {
            "Content-Type": "application/json"
        }
        data = {
            "app_id": self.app_id,
            "app_secret": self.app_secret
        }

        try:
            response = requests.post(url, headers=headers, json=data)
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

        url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{self.spreadsheet_token}/values_append"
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
            response = requests.post(url, headers=headers, json=data)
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

        # url = f"https://open.feishu.cn/open-apis/sheets/v2/spreadsheets/{self.spreadsheet_token}/values_append"
        url = f'https://open.feishu.cn/open-apis/bitable/v1/apps/{self.app_token}/tables/{self.table_id}/records'
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
        data = {
            "fields": values
        }

        try:
            response = requests.post(url, headers=headers, json=data)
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

        url = "https://open.feishu.cn/open-apis/drive/v1/medias/upload_all"
        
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
                print(data)
                multi_form = MultipartEncoder(data)
                headers = {
                    'Authorization': f'Bearer {self.access_token}',
                    
                }
                headers['Content-Type'] = multi_form.content_type
                # response = requests.post(url, headers=headers, data=data)
                response = requests.request("POST", url, headers=headers, data=multi_form)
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