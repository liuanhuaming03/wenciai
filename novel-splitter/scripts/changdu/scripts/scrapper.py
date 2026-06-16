#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
常读平台小说爬虫脚本 - 已移除字数与篇幅限制
用于从 changdupingtai.com 下载小说章节内容
"""

import argparse
import glob
import json
import os
import random
import re
import shutil
import sys
import time
from html import unescape
from urllib.parse import urlparse, parse_qs

try:
    import requests
except ImportError:
    print("❌ 缺少 requests 库，请先安装：pip install requests")
    sys.exit(1)


# ============================================================
# 配置区域 - Cookie 可以写在这里，或通过 cookie.txt 文件提供
# ============================================================
DEFAULT_COOKIE = ""  # 留空则需要通过 --cookie 或 --cookie-file 提供


def parse_cookie_string_for_playwright(cookie_str: str, domain: str = ".changdupingtai.com") -> list:
    """将 cookie 字符串解析为 Playwright 所需的 cookie 列表格式"""
    cookies = []
    for pair in cookie_str.split('; '):
        pair = pair.strip()
        if '=' in pair:
            name, value = pair.split('=', 1)
            cookies.append({
                'name': name.strip(),
                'value': value.strip(),
                'domain': domain,
                'path': '/',
            })
    return cookies


def parse_cookie_string(cookie_str: str) -> dict[str, str]:
    cookie_dict: dict[str, str] = {}
    for pair in cookie_str.split(";"):
        pair = pair.strip()
        if "=" not in pair:
            continue
        name, value = pair.split("=", 1)
        name = name.strip()
        value = value.strip()
        if name and value:
            cookie_dict[name] = value
    return cookie_dict


def get_chapters_via_browser(book_id: str, cookie_str: str, headless: bool = True, timeout: int = 30) -> list:
    """使用 Playwright 浏览器自动获取章节列表"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  ⚠️  未安装 playwright，无法使用浏览器自动获取章节列表")
        print("  💡 安装方法: pip install playwright && playwright install chromium")
        return []

    all_chapters = []
    api_responses = []

    print(f"  🌐 启动浏览器获取章节列表...")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/131.0.0.0 Safari/537.36",
            )

            cookies = parse_cookie_string_for_playwright(cookie_str)
            context.add_cookies(cookies)
            page = context.new_page()

            def on_response(response):
                if 'chapter/info' in response.url and 'book_id' in response.url:
                    try:
                        body = response.json()
                        if body.get("code") == 0 and body.get("data"):
                            api_responses.append(body)
                    except Exception:
                        pass

            page.on("response", on_response)
            detail_url = f"https://www.changdupingtai.com/sale/novel/list/detail?id={book_id}"
            print(f"  📄 正在访问: {detail_url}")

            try:
                page.goto(detail_url, wait_until="networkidle", timeout=timeout * 1000)
            except Exception as e:
                print(f"  ⚠️  页面加载超时或出错: {e}")

            page.wait_for_timeout(2000)

            if not api_responses:
                print(f"  🔄 未捕获到章节 API，尝试刷新页面...")
                try:
                    page.reload(wait_until="networkidle", timeout=timeout * 1000)
                    page.wait_for_timeout(2000)
                except Exception:
                    pass

            for resp_data in api_responses:
                chapters = resp_data.get("data", [])
                total = resp_data.get("total", 0)
                all_chapters.extend(chapters)

            if api_responses:
                first_resp = api_responses[0]
                total = first_resp.get("total", 0)
                fetched = len(all_chapters)

                if fetched < total:
                    print(f"  📄 正在获取剩余 {total - fetched} 个章节...")
                    page_index = 1
                    page_size = 20
                    while fetched < total:
                        try:
                            more_data = page.evaluate(f"""async () => {{
                                try {{
                                    const url = '/novelsale/distributor/content/chapter/info/v1?book_id={book_id}&page_index={page_index}&page_size={page_size}&aweme_user_new_version=false';
                                    const resp = await fetch(url);
                                    return await resp.json();
                                }} catch (e) {{ return {{ error: e.message }}; }}
                            }}""")
                            if more_data and more_data.get("code") == 0:
                                new_chapters = more_data["data"]
                                all_chapters.extend(new_chapters)
                                fetched += len(new_chapters)
                                print(f"  📖 已获取 {fetched}/{total} 个章节")
                            else: break
                            page_index += 1
                            time.sleep(random.uniform(0.5, 1.5))
                        except Exception: break
            browser.close()
    except Exception as e:
        print(f"  ❌ 浏览器操作失败: {e}")
        return []

    seen = set()
    unique_chapters = []
    for ch in all_chapters:
        iid = ch.get("item_id", "")
        if iid and iid not in seen:
            seen.add(iid)
            unique_chapters.append(ch)
    return unique_chapters


class ChangduScraper:
    """常读平台小说爬虫类"""
    BASE_URL = "https://www.changdupingtai.com"
    CHAPTER_LIST_API = "/novelsale/distributor/content/chapter/info/v1"
    CHAPTER_DETAIL_API = "/novelsale/distributor/content/chapter/detail/v1"

    EXTRA_HEADERS = {
        "aduserid": "1755285862233752",
        "agw-js-conv": "str",
        "appid": "40012831",
        "apptype": "8",
        "distributorid": "1834611691561993",
        "x-secsdk-csrf-token": "DOWNGRADE",
    }
    EXTRA_COOKIES = {
        "is_staff_user": "false",
        "passport_csrf_token": "516da5360af1b4dd74579efe60d506bd",
        "passport_csrf_token_default": "516da5360af1b4dd74579efe60d506bd",
        "distributorid": "1834611691561993",
        "appId": "40012831",
        "appType": "8",
    }

    def __init__(self, cookie: str, delay_range: tuple = (1.0, 3.0), max_retries: int = 3):
        self.cookie = cookie
        self.session = requests.Session()
        self.delay_range = delay_range
        self.max_retries = max_retries
        cookie_dict = parse_cookie_string(cookie)
        runtime_distributor = cookie_dict.get("distributorId") or cookie_dict.get("distributorid")
        runtime_app_id = cookie_dict.get("appId") or cookie_dict.get("appid")
        runtime_app_type = cookie_dict.get("appType") or cookie_dict.get("apptype")
        runtime_ad_user = cookie_dict.get("adUserId") or cookie_dict.get("aduserid") or self.EXTRA_HEADERS["aduserid"]
        runtime_csrf = (
            cookie_dict.get("passport_csrf_token")
            or cookie_dict.get("passport_csrf_token_default")
            or self.EXTRA_COOKIES["passport_csrf_token"]
        )

        merged_cookies = {**self.EXTRA_COOKIES, **cookie_dict}
        if runtime_distributor:
            merged_cookies["distributorid"] = runtime_distributor
            merged_cookies["distributorId"] = runtime_distributor
        if runtime_app_id:
            merged_cookies["appId"] = runtime_app_id
        if runtime_app_type:
            merged_cookies["appType"] = runtime_app_type
        if runtime_csrf:
            merged_cookies["passport_csrf_token"] = runtime_csrf
            merged_cookies["passport_csrf_token_default"] = runtime_csrf

        for name, value in merged_cookies.items():
            self.session.cookies.set(name, value, domain=".changdupingtai.com")

        runtime_headers = dict(self.EXTRA_HEADERS)
        runtime_headers["aduserid"] = runtime_ad_user
        if runtime_app_id:
            runtime_headers["appid"] = runtime_app_id
        if runtime_app_type:
            runtime_headers["apptype"] = runtime_app_type
        if runtime_distributor:
            runtime_headers["distributorid"] = runtime_distributor

        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.changdupingtai.com/",
            **runtime_headers,
        })

    def _request(self, url: str, params: dict = None) -> dict:
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.get(url, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()
                if data.get("code") == 0: return data
                print(f"  ⚠️  API 错误: {data.get('message')}")
            except Exception as e:
                print(f"  ❌ 请求失败 (第 {attempt} 次): {e}")
            if attempt < self.max_retries:
                time.sleep(random.uniform(*self.delay_range) * attempt)
        return None

    def get_chapter_list_auto(self, book_id: str, use_browser: bool = True) -> list:
        # 尝试 API
        all_chapters = []
        page_index = 0
        while True:
            params = {"book_id": book_id, "page_index": page_index, "page_size": 20, "aweme_user_new_version": "false"}
            data = self._request(self.BASE_URL + self.CHAPTER_LIST_API, params)
            if not data or not data.get("data"): break
            all_chapters.extend(data["data"])
            if len(all_chapters) >= data.get("total", 0): break
            page_index += 1
            time.sleep(random.uniform(*self.delay_range))
        
        if all_chapters: return all_chapters
        if use_browser: return get_chapters_via_browser(book_id, self.cookie)
        return []

    def download_novel(self, book_id: str, item_ids: list = None, output_file: str = None, use_browser: bool = True) -> str:
        chapters = []
        if item_ids:
            chapters = [{"item_id": iid, "chapter_name": f"章节{i+1}"} for i, iid in enumerate(item_ids)]
        else:
            chapters = self.get_chapter_list_auto(book_id, use_browser)

        if not chapters: return None

        output_file = output_file or f"novel_{book_id}.txt"
        progress_file = f"progress_{book_id}.json"
        downloaded = {}
        if os.path.exists(progress_file):
            with open(progress_file, "r", encoding="utf-8") as f:
                downloaded = json.load(f).get("downloaded", {})

        all_content = []
        cache_dir = f"cache_{book_id}"
        os.makedirs(cache_dir, exist_ok=True)

        for idx, chapter in enumerate(chapters):
            item_id = chapter["item_id"]
            name = chapter.get("chapter_name", f"第{idx+1}章")
            cache_file = os.path.join(cache_dir, f"{item_id}.txt")

            if item_id in downloaded and os.path.exists(cache_file):
                with open(cache_file, "r", encoding="utf-8") as f:
                    all_content.append(f.read())
                continue

            print(f"  📖 [{idx + 1}/{len(chapters)}] 正在下载: {name}")
            data = self._request(self.BASE_URL + self.CHAPTER_DETAIL_API, {"book_id": book_id, "item_id": item_id})
            
            if data and data.get("data"):
                raw = data["data"].get("content", "")
                clean = unescape(re.sub(r'<[^>]+>', '', raw.replace('<br>', '\n').replace('</p>', '\n')))
                formatted = f"\n{'='*40}\n{name}\n{'='*40}\n\n{clean.strip()}\n"
                
                with open(cache_file, "w", encoding="utf-8") as f: f.write(formatted)
                all_content.append(formatted)
                downloaded[item_id] = name
                with open(progress_file, "w", encoding="utf-8") as f:
                    json.dump({"downloaded": downloaded}, f, ensure_ascii=False, indent=2)
                time.sleep(random.uniform(*self.delay_range))

        if all_content:
            with open(output_file, "w", encoding="utf-8") as f: f.write("\n".join(all_content))
            return output_file
        return None


def batch_download(book_list_file: str, cookie: str, output_dir: str = "下载小说存储库", use_browser: bool = True):
    """
    批量下载模式：已移除字数和章节数限制。
    """
    if not os.path.exists(book_list_file):
        print(f"❌ 书单文件不存在: {book_list_file}")
        return

    os.makedirs(output_dir, exist_ok=True)
    scraper = ChangduScraper(cookie=cookie)

    with open(book_list_file, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]

    print(f"\n🚀 开始批量下载，共 {len(lines)} 本小说...")

    for idx, line in enumerate(lines):
        parts = line.split(None, 1)
        book_id = parts[0]
        book_name = parts[1] if len(parts) > 1 else f"Book_{book_id}"
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', book_name)
        output_file = os.path.join(output_dir, f"{safe_name}.txt")

        print(f"\n{'─'*60}\n进度: [{idx+1}/{len(lines)}] | 小说: {book_name}")

        if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            print(f"  ⏭️  文件已存在，跳过。")
            continue

        try:
            result = scraper.download_novel(book_id=book_id, output_file=output_file, use_browser=use_browser)
            if result:
                print(f"  ✅ 下载成功！大小: {os.path.getsize(result)/1024:.1f} KB")
                # 下载成功后清理
                for pf in glob.glob(f"progress_{book_id}*.json"): os.remove(pf)
                if os.path.isdir(f"cache_{book_id}"): shutil.rmtree(f"cache_{book_id}")
            else:
                print(f"  ❌ 下载失败。")
        except Exception as e:
            print(f"  ❌ 发生错误: {e}")
        
        time.sleep(random.uniform(2, 5))


def main():
    parser = argparse.ArgumentParser(description="常读平台小说爬虫")
    parser.add_argument("--batch", action="store_true", help="批量下载模式")
    parser.add_argument("--book-list", default="book_list_deduped.txt", help="书单文件")
    parser.add_argument("--book_id", help="小说 ID")
    parser.add_argument("--cookie", help="Cookie 字符串")
    args = parser.parse_args()

    # Cookie 加载逻辑简化
    cookie = args.cookie or (open("cookie.txt", "r").read().strip() if os.path.exists("cookie.txt") else None)
    if not cookie:
        print("❌ 缺少 Cookie！")
        return

    if args.batch:
        batch_download(args.book_list, cookie)
    elif args.book_id:
        scraper = ChangduScraper(cookie)
        scraper.download_novel(args.book_id)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
