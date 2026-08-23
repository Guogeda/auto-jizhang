import os
import zipfile
import shutil
from .log import logger
import pyzipper  # 新增

DELETE_ZIP_AFTER_EXTRACTION = True  # 全局变量，控制是否删除 .zip 文件

class FileProcessor:
    @staticmethod
    def extract_zip_files(folder_name, password):
        """解压ZIP文件"""
        folder_path = os.path.join(os.getcwd(), folder_name)
        
        if not os.path.exists(folder_path):
            logger.error(f"{folder_name}文件夹不存在")
            return
        
        for file_name in os.listdir(folder_path):
            if file_name.endswith(".zip"):
                zip_path = os.path.join(folder_path, file_name)
                extract_path = os.path.join(folder_path, os.path.splitext(file_name)[0])
                os.makedirs(extract_path, exist_ok=True)
                try:
                    # 用 pyzipper 替代 zipfile
                    with pyzipper.AESZipFile(zip_path) as zip_ref:
                        zip_ref.extractall(path=extract_path, pwd=password.encode('utf-8'))
                    logger.info(f"成功解压: {zip_path} 到 {extract_path}")

                    # 查找解压后的.csv文件
                    for root, _, files in os.walk(extract_path):
                        for file in files:
                            if file.endswith(".csv") or file.endswith(".xlsx"):
                                csv_path = os.path.join(root, file)
                                target_path = os.path.join(folder_path, file)
                                shutil.move(csv_path, target_path)
                                logger.info(f"成功移动: {csv_path} 到 {target_path}")
                                break

                    # 删除解压生成的文件夹
                    shutil.rmtree(extract_path)
                    logger.info(f"成功删除文件夹: {extract_path}")

                    # 删除 .zip 文件（如果设置为删除）
                    if DELETE_ZIP_AFTER_EXTRACTION:
                        os.remove(zip_path)
                        logger.info(f"成功删除ZIP文件: {zip_path}")

                except RuntimeError as e:
                    logger.error(f"解压失败: {zip_path}, 错误: {e}")
                    shutil.rmtree(extract_path, ignore_errors=True)  # 删除解压生成的文件夹
                except Exception as e:
                    logger.error(f"处理ZIP文件时发生错误: {str(e)}")

    @staticmethod
    def get_latest_csv(folder_path):
        """获取指定文件夹中最新的CSV文件"""
        if not os.path.exists(folder_path):
            logger.error(f"指定的文件夹不存在: {folder_path}")
            return None

        logger.debug(f"开始查找CSV文件: {folder_path}")

        csv_files = [
            os.path.join(folder_path, f) for f in os.listdir(folder_path) 
            if f.endswith(".csv")
        ]

        if not csv_files:
            logger.error(f"文件夹中没有CSV文件: {folder_path}")
            return None

        latest_csv = max(csv_files, key=os.path.getmtime)
        logger.debug(f"找到最新的CSV文件: {latest_csv}")
        return latest_csv
    
    @staticmethod
    def get_latest_xlsx(folder_path):
        """获取指定文件夹中最新的XLSX文件"""
        if not os.path.exists(folder_path):
            logger.error(f"指定的文件夹不存在: {folder_path}")
            return None

        logger.debug(f"开始查找XLSX文件: {folder_path}")

        xlsx_files = [
            os.path.join(folder_path, f) for f in os.listdir(folder_path)
            if f.endswith(".xlsx")
        ]

        if not xlsx_files:
            logger.error(f"文件夹中没有XLSX文件: {folder_path}")
            return None

        latest_xlsx = max(xlsx_files, key=os.path.getmtime)
        logger.debug(f"找到最新的XLSX文件: {latest_xlsx}")
        return latest_xlsx
    


if __name__ == "__main__":
    # 测试代码
    test_folder = "../微信账单"
    test_password = os.environ.get("WECHAT_ZIP_PWD", "")
    
    # 创建测试文件夹和测试.zip文件
    # os.makedirs(test_folder, exist_ok=True)
    # with zipfile.ZipFile(os.path.join(test_folder, "test.zip"), 'w') as zipf:
    #     zipf.writestr("test.csv", "name,amount\nAlice,100\nBob,200")

    # 测试解压功能
    FileProcessor.extract_zip_files(test_folder, test_password)
    
    # # 获取最新的CSV文件
    # latest_csv = FileProcessor.get_latest_csv(test_folder)
    # print(f"最新的CSV文件: {latest_csv}")