"""输入安全校验：出站 URL 防护与文件路径防护

约束：
- 出站请求仅允许 http/https，且拒绝 localhost / 环回 / 私有 / 保留 / 链路本地地址
- 邮件附件等不可信来源的文件名必须经 safe_filename 清洗，写入路径不得越出目标目录

用法：所有校验函数返回净化后的值，直接作为 requests/open 的参数使用，
使污点数据必须流经校验函数才能到达危险操作。
"""
import ipaddress
import os
import socket
import tempfile
from functools import lru_cache
from urllib.parse import urlparse


@lru_cache(maxsize=128)
def _validated_host(host, port):
    """校验并缓存 host：域名解析出的所有 IP 均不得为禁用地址"""
    if not host:
        raise ValueError("URL 缺少 host")
    if host.lower() in ("localhost",) or host.lower().endswith((".localhost", ".local", ".internal")):
        raise ValueError(f"拒绝本地域名: {host}")
    try:
        infos = socket.getaddrinfo(host, port)
    except socket.gaierror as e:
        raise ValueError(f"host 解析失败: {host} ({e})")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_loopback or ip.is_private or ip.is_reserved
                or ip.is_link_local or ip.is_multicast or ip.is_unspecified):
            raise ValueError(f"host 解析到禁用地址: {host} -> {ip}")
    return True


def safe_url(url, allowed_hosts=None):
    """校验 URL 并原样返回：仅 http/https、host 公网可达、可选 host 白名单"""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"仅允许 http/https 协议: {parsed.scheme or '(空)'}")
    host = parsed.hostname
    if allowed_hosts and host not in allowed_hosts:
        raise ValueError(f"host 不在白名单内: {host}（允许: {sorted(allowed_hosts)}）")
    _validated_host(host, parsed.port)
    return url


def safe_filename(name):
    """清洗不可信文件名并返回：剔除路径成分，防止目录穿越"""
    name = str(name).replace("\\", "/")
    name = os.path.basename(name).strip().lstrip(".")
    if not name or name in (".", ".."):
        raise ValueError("非法文件名")
    return name


def safe_path_within(path, directory):
    """校验路径位于 directory 之内，返回规范化后的绝对路径"""
    real_path = os.path.realpath(str(path))
    real_dir = os.path.realpath(str(directory))
    if real_path != real_dir and not real_path.startswith(real_dir + os.sep):
        raise ValueError(f"路径越界: {path} 不在 {directory} 内")
    return real_path


def safe_config_path(path):
    """校验 config.json 写入路径位于项目根目录或系统临时目录内（dry-run 用临时副本），
    返回规范化后的绝对路径"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        return safe_path_within(path, project_root)
    except ValueError:
        return safe_path_within(path, tempfile.gettempdir())
