"""
丸久小山園（Marukyu Koyamaen）國際官網抹茶補貨監控程式
目標網址: https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha
透過 Playwright 讀取公開商品目錄頁，偵測商品由缺貨變為有貨時，透過 LINE Messaging API 推播通知。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

TARGET_URL = "https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha"
STATE_FILE = Path("state.json")
LINE_PUSH_ENDPOINT = "https://api.line.me/v2/bot/message/push"
TW_TZ = timezone(timedelta(hours=8))

OUT_OF_STOCK_KEYWORDS = (
    "out of stock",
    "sold out",
    "currently unavailable",
    "在庫切れ",
    "品切れ",
)
IN_STOCK_KEYWORDS = (
    "add to cart",
    "select options",
    "in stock",
    "buy now",
)


def fetch_html_with_playwright(url: str, timeout_ms: int = 45000) -> str:
    """使用無頭 Chromium 載入目標頁面並回傳完整 HTML。"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            viewport={"width": 1366, "height": 900},
        )
        page = context.new_page()
        page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            # 等待商品清單或 Cloudflare 頁面穩定
            page.wait_for_timeout(5000)
            html = page.content()
        finally:
            context.close()
            browser.close()
    return html


def is_cloudflare_blocked(html: str) -> bool:
    """判斷是否被 Cloudflare Turnstile / 驗證頁攔截。"""
    lower = html.lower()
    markers = (
        "just a moment...",
        "checking your browser",
        "cf-turnstile",
        "challenge-platform",
        "attention required! | cloudflare",
    )
    return any(m in lower for m in markers) and "product" not in lower


def parse_products(html: str, base_url: str = TARGET_URL) -> dict[str, dict[str, Any]]:
    """
    解析商品目錄頁的所有抹茶品項與庫存狀態。
    回傳格式:
    {
        "商品名稱": {
            "name": "商品名稱",
            "url": "https://...",
            "price": "¥1,500",
            "in_stock": True/False,
        }
    }
    """
    soup = BeautifulSoup(html, "html.parser")
    items = soup.select("li.product")
    if not items:
        items = soup.select(".products .product, .product-list .product-item, article.product")

    products: dict[str, dict[str, Any]] = {}

    for card in items:
        title_el = (
            card.select_one(".woocommerce-loop-product__title")
            or card.select_one("h2, h3, h4")
            or card.select_one(".product-title, .product-name")
        )
        link_el = card.select_one("a[href]")
        if not title_el:
            continue

        name = " ".join(title_el.get_text(" ", strip=True).split())
        if not name:
            continue

        href = link_el.get("href", "") if link_el else ""
        product_url = urljoin(base_url, href) if href else base_url

        price_el = card.select_one(".price, .amount")
        price = " ".join(price_el.get_text(" ", strip=True).split()) if price_el else ""

        classes = " ".join(card.get("class", [])).lower()
        card_text = " ".join(card.get_text(" ", strip=True).split()).lower()

        if "outofstock" in classes or any(k in card_text for k in OUT_OF_STOCK_KEYWORDS):
            in_stock = False
        elif "instock" in classes or any(k in card_text for k in IN_STOCK_KEYWORDS):
            in_stock = True
        else:
            # 保守預設為缺貨，避免未知標籤造成誤報
            in_stock = False

        products[name] = {
            "name": name,
            "url": product_url,
            "price": price,
            "in_stock": in_stock,
        }

    return products


def load_state(path: Path = STATE_FILE) -> dict[str, bool]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): bool(v) for k, v in data.items()}
    except json.JSONDecodeError:
        pass
    return {}


def save_state(state: dict[str, bool], path: Path = STATE_FILE) -> None:
    path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def send_line_message(text: str) -> None:
    """透過 LINE Messaging API Push Message 發送通知。"""
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    user_id = os.environ.get("LINE_USER_ID", "").strip()
    if not token or not user_id:
        raise RuntimeError(
            "缺少環境變數 LINE_CHANNEL_ACCESS_TOKEN 或 LINE_USER_ID，請先完成設定。"
        )

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {
        "to": user_id,
        "messages": [{"type": "text", "text": text[:4900]}],
    }
    resp = requests.post(LINE_PUSH_ENDPOINT, headers=headers, json=payload, timeout=15)
    if resp.status_code != 200:
        raise RuntimeError(f"LINE 推播失敗 ({resp.status_code}): {resp.text}")


def format_alert_message(newly_available: list[dict[str, Any]]) -> str:
    now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S (台灣時間)")
    lines = [
        "🍵 丸久小山園抹茶補貨通知！",
        f"偵測時間：{now_str}",
        "",
        "以下品項目前顯示可購買：",
    ]
    for item in newly_available:
        price_part = f" ({item['price']})" if item.get("price") else ""
        lines.append(f"• {item['name']}{price_part}")
        if item.get("url") and item["url"] != TARGET_URL:
            lines.append(f"  {item['url']}")
    lines.append("")
    lines.append(f"商品目錄頁：{TARGET_URL}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="丸久小山園抹茶庫存監控")
    parser.add_argument("--debug", action="store_true", help="印出所有解析到的商品狀態")
    parser.add_argument("--test-line", action="store_true", help="直接發送一則 LINE 測試訊息")
    args = parser.parse_args()

    if args.test_line:
        now_str = datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M:%S")
        send_line_message(f"✅ 抹茶補貨監控 LINE 推播測試成功！({now_str})")
        print("已成功發送 LINE 測試訊息。")
        return 0

    try:
        html = fetch_html_with_playwright(TARGET_URL)
    except Exception as exc:
        print(f"抓取網頁發生錯誤：{exc}")
        return 0

    if is_cloudflare_blocked(html):
        print("本次請求遇到 Cloudflare 驗證頁攔截，略過並等待下一次排程。")
        return 0

    products = parse_products(html)
    if not products:
        print("未解析到任何商品卡片，可能是網頁改版或遭遇驗證頁。")
        return 0

    if args.debug:
        for info in products.values():
            status = "IN STOCK" if info["in_stock"] else "OUT OF STOCK"
            print(f"[{status}] {info['name']} | {info['price']} | {info['url']}")

    prev_state = load_state()
    newly_available: list[dict[str, Any]] = []
    new_state: dict[str, bool] = {}

    for name, info in products.items():
        currently_in_stock = bool(info["in_stock"])
        was_in_stock = prev_state.get(name, False)
        new_state[name] = currently_in_stock

        if currently_in_stock and not was_in_stock:
            newly_available.append(info)

    save_state(new_state)

    in_stock_count = sum(1 for v in new_state.values() if v)
    print(f"掃描完成：共 {len(new_state)} 款商品，目前有貨 {in_stock_count} 款，新開放 {len(newly_available)} 款。")

    if newly_available:
        msg = format_alert_message(newly_available)
        send_line_message(msg)
        print("已發送 LINE 補貨通知！")

    return 0


if __name__ == "__main__":
    sys.exit(main())
