import json
import re
import time
import random
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import quote_plus

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException
from webdriver_manager.chrome import ChromeDriverManager


# =========================================================
# CONFIG
# =========================================================
HEADLESS = False
LANG = "vi-VN"

# TEST_QUERY = "quán nhật Hải Châu Đà Nẵng"

DISTRICTS = [
    "Hải Châu",
    "Thanh Khê",
    "Sơn Trà",
    "Ngũ Hành Sơn",
    "Liên Chiểu",
    "Cẩm Lệ",
    "Hòa Vang"
]

KEYWORDS = {
    # "nhat": [
    #     "quán nhật", "sushi", "ramen", "izakaya", "yakiniku",
    #     "sashimi đà nẵng", "nhà hàng nhật bản", "mì udon", "bento"
    # ],
    "han": [
        "quán hàn", "korean bbq", "tokbokki", 
        "mì cay", "gà rán hàn quốc"
    ],
    "an_vat": [
        "ăn vặt", "trà sữa",
        "ốc đà nẵng", "cá viên chiên"
    ]
}

MAX_CARDS = 20
MAX_REVIEWS = 15

RETRY_TIMES = 3

OUTPUT_JSON = "danang_food_places.jsonl"
OUTPUT_CSV = "danang_food_places.csv"

# =========================================================
# DRIVER
# =========================================================
def make_driver():

    options = webdriver.ChromeOptions()

    options.add_argument(r"--user-data-dir=D:\chrome_maps_profile")

    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")

    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")

    options.add_argument("--remote-debugging-port=9222")

    service = Service(ChromeDriverManager().install())

    driver = webdriver.Chrome(service=service, options=options)

    return driver


# =========================================================
# UTILS
# =========================================================
def human_sleep(a=0.8, b=1.6):
    time.sleep(random.uniform(a, b))


def normalize_space(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return re.sub(r"\s+", " ", text).strip()


def extract_rating(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(\d+[.,]?\d*)", text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except Exception:
        return None


def extract_number(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = re.findall(r"[\d\.,]+", text)
    if not m:
        return None
    raw = m[0].replace(".", "").replace(",", "")
    try:
        return int(raw)
    except Exception:
        return None


def safe_text(el) -> Optional[str]:
    try:
        return normalize_space(el.text)
    except Exception:
        return None


def safe_attr(el, attr: str) -> Optional[str]:
    try:
        return el.get_attribute(attr)
    except Exception:
        return None


def retry(func, times=RETRY_TIMES, delay=1.0, exceptions=(Exception,)):
    last_err = None
    for attempt in range(1, times + 1):
        try:
            return func()
        except exceptions as e:
            last_err = e
            print(f"[RETRY] attempt {attempt}/{times} failed: {e}")
            time.sleep(delay * attempt)
    raise last_err


def dedupe_places(data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for item in data:
        key = (
            (item.get("name") or "").strip().lower(),
            (item.get("address") or "").strip().lower(),
        )
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out

def build_search_queries():

    queries = []

    for cuisine, kws in KEYWORDS.items():

        for kw in kws:

            for district in DISTRICTS:

                query = f"{kw} {district} Đà Nẵng"

                queries.append({
                    "query": query,
                    "cuisine": cuisine,
                    "keyword": kw,
                    "district": district
                })

    return queries

# =========================================================
# GOOGLE MAPS
# =========================================================
def open_maps_search(driver: webdriver.Chrome, query: str):
    url = f"https://www.google.com/maps/search/{quote_plus(query)}?hl=vi"
    driver.get(url)
    WebDriverWait(driver, 25).until(
        EC.presence_of_element_located((By.TAG_NAME, "body"))
    )
    human_sleep(2, 3)


def try_accept_consent(driver: webdriver.Chrome):
    xpaths = [
        "//button[contains(., 'Chấp nhận tất cả')]",
        "//button[contains(., 'Accept all')]",
        "//button[contains(., 'I agree')]",
    ]
    for xp in xpaths:
        try:
            btn = WebDriverWait(driver, 3).until(
                EC.element_to_be_clickable((By.XPATH, xp))
            )
            btn.click()
            human_sleep()
            print("[INFO] Consent clicked")
            return
        except Exception:
            pass


def find_result_feed(driver: webdriver.Chrome):
    candidates = [
        "//div[@role='feed']",
        "//div[contains(@aria-label, 'Kết quả')]",
        "//div[contains(@aria-label, 'Results')]",
    ]
    for xp in candidates:
        try:
            return WebDriverWait(driver, 6).until(
                EC.presence_of_element_located((By.XPATH, xp))
            )
        except Exception:
            pass
    return None


def scroll_result_list(driver: webdriver.Chrome, target_count=10):
    feed = find_result_feed(driver)
    if not feed:
        print("[WARN] Cannot find result feed")
        return

    last_count = 0
    stable_rounds = 0

    while True:
        cards = get_result_cards(driver)
        current_count = len(cards)
        print(f"[INFO] Current cards: {current_count}")

        if current_count >= target_count:
            break

        driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight;", feed)
        human_sleep(1.2, 2.0)

        if current_count == last_count:
            stable_rounds += 1
        else:
            stable_rounds = 0

        last_count = current_count

        if stable_rounds >= 3:
            break


def get_result_cards(driver: webdriver.Chrome) -> List[Dict[str, str]]:
    anchors = driver.find_elements(By.XPATH, "//a[contains(@href, '/maps/place/')]")
    items = []
    seen = set()

    for a in anchors:
        href = safe_attr(a, "href")
        text = safe_text(a)
        if href and href not in seen:
            seen.add(href)
            items.append({
                "href": href,
                "title": text or ""
            })
    return items


def open_place_in_new_tab(driver: webdriver.Chrome, href: str):
    driver.execute_script("window.open(arguments[0], '_blank');", href)
    driver.switch_to.window(driver.window_handles[-1])
    human_sleep(2, 3)


def close_current_tab_and_back(driver: webdriver.Chrome):
    if len(driver.window_handles) > 1:
        driver.close()
        driver.switch_to.window(driver.window_handles[0])
        human_sleep(1, 1.5)


# =========================================================
# DETAIL PARSE
# =========================================================
def wait_place_loaded(driver: webdriver.Chrome):
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.TAG_NAME, "h1"))
    )
    human_sleep(1.2, 2.0)


def get_place_name(driver: webdriver.Chrome) -> Optional[str]:
    xpaths = [
        "//h1",
        "//div[@role='main']//h1",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            txt = safe_text(el)
            if txt:
                return txt
        except Exception:
            pass
    return None


def get_category(driver: webdriver.Chrome) -> Optional[str]:
    xpaths = [
        "//button[contains(@jsaction, 'pane.rating.category')]",
        "//button[contains(@aria-label, 'Danh mục')]",
        "//div[contains(@class, 'skqShb')]//button",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            txt = safe_text(el)
            if txt:
                return txt
        except Exception:
            pass
    return None


def get_address(driver: webdriver.Chrome) -> Optional[str]:
    xpaths = [
        "//button[@data-item-id='address']",
        "//div[@data-item-id='address']//button",
        "//button[contains(@aria-label, 'Địa chỉ')]",
        "//button[contains(@aria-label, 'Address')]",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            txt = safe_text(el)
            if txt:
                txt = txt.replace("Địa chỉ:", "").replace("Address:", "")
                txt = txt.replace("","").strip()
                return normalize_space(txt)
        except Exception:
            pass
    return None


def get_phone(driver: webdriver.Chrome) -> Optional[str]:
    xpaths = [
        "//button[contains(@data-item-id, 'phone')]",
        "//button[contains(@aria-label, 'Điện thoại')]",
        "//button[contains(@aria-label, 'Phone')]",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            txt = safe_text(el)
            if txt:
                txt = txt.replace("Điện thoại:", "").replace("Phone:", "")
                txt = txt.replace("","").strip()
                return normalize_space(txt)
        except Exception:
            pass
    return None


def get_website(driver: webdriver.Chrome) -> Optional[str]:
    xpaths = [
        "//a[@data-item-id='authority']",
        "//a[contains(@aria-label, 'Trang web')]",
        "//a[contains(@aria-label, 'Website')]",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            href = safe_attr(el, "href")
            if href:
                return href
        except Exception:
            pass
    return None


def get_rating_and_review_count(driver):

    rating = None
    total_reviews = None

    # rating
    try:
        rating = extract_rating(
            driver.find_element(
                By.XPATH,
                "//div[contains(@class,'F7nice')]//span[@aria-hidden='true']"
            ).text
        )
    except:
        pass

    # review count
    try:
        aria = driver.find_element(
            By.XPATH,
            "//span[@role='img' and (contains(@aria-label,'review') or contains(@aria-label,'đánh giá'))]"
        ).get_attribute("aria-label")

        total_reviews = extract_number(aria)

    except:
        pass

    return rating, total_reviews


def get_open_status_and_hours(driver: webdriver.Chrome) -> Tuple[Optional[str], Optional[str]]:
    open_status = None
    hours = None

    xpaths = [
        "//button[contains(@data-item-id, 'oh')]",
        "//div[contains(@aria-label, 'Giờ hoạt động')]",
        "//div[contains(@aria-label, 'Hours')]",
    ]
    for xp in xpaths:
        try:
            el = driver.find_element(By.XPATH, xp)
            txt = safe_text(el)
            if txt:
                hours = txt
                break
        except Exception:
            pass

    try:
        page_text = normalize_space(driver.find_element(By.TAG_NAME, "body").text)
        if page_text:
            m = re.search(r"(Đang mở cửa.*?|Đóng cửa.*?|Open.*?|Closed.*?)(?=Chia sẻ|Lưu|Gần đây|Nearby|$)", page_text)
            if m:
                open_status = normalize_space(m.group(1))
    except Exception:
        pass

    return open_status, hours


def get_price_level(driver):

    try:

        el = driver.find_element(
            By.XPATH,
            "//span[contains(text(),'₫') or contains(text(),'đ')]"
        )

        return el.text.strip()

    except:
        return None


def parse_place_detail(driver: webdriver.Chrome) -> Dict[str, Any]:
    wait_place_loaded(driver)

    rating, total_reviews = get_rating_and_review_count(driver)
    open_status, hours = get_open_status_and_hours(driver)

    data = {
        "name": get_place_name(driver),
        "rating": rating,
        "total_reviews": total_reviews,
        "price": get_price_level(driver),
        "category_google": get_category(driver),
        "address": get_address(driver),
        "phone": get_phone(driver),
        "website": get_website(driver),
        "open_status": open_status,
        "hours": hours,
        "map_url": driver.current_url,
        "reviews_detail": [],
    }
    return data


# =========================================================
# REVIEW PARSE
# =========================================================
def open_reviews_panel(driver: webdriver.Chrome) -> bool:

    xpaths = [
        "//button[@role='tab' and contains(@aria-label,'Bài đánh giá')]",
        "//button[@role='tab' and contains(@aria-label,'Reviews')]",
        "//button[contains(@aria-label,'bài đánh giá')]",
        "//button[contains(@aria-label,'reviews')]",
    ]

    for xp in xpaths:
        try:
            btn = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.XPATH, xp))
            )

            driver.execute_script("arguments[0].click()", btn)

            human_sleep(2,3)

            return True

        except Exception:
            continue

    return False


def find_review_scrollable(driver: webdriver.Chrome):

    containers = driver.find_elements(
        By.XPATH,
        "//div[contains(@class,'m6QErb')]"
    )

    for c in containers[::-1]:

        try:
            if c.is_displayed() and c.size["height"] > 300:
                return c
        except Exception:
            continue

    return None


def click_more_buttons_in_reviews(driver: webdriver.Chrome):
    btns = driver.find_elements(
        By.XPATH,
        "//button[contains(., 'Thêm') or contains(., 'More') or contains(@aria-label, 'thêm') or contains(@aria-label, 'more')]"
    )
    for b in btns[:30]:
        try:
            driver.execute_script("arguments[0].click();", b)
            time.sleep(0.1)
        except Exception:
            pass


def get_review_blocks(driver: webdriver.Chrome):

    xpaths = [
        "//div[contains(@class,'jftiEf')]",
        "//div[@data-review-id]"
    ]

    for xp in xpaths:

        try:
            blocks = driver.find_elements(By.XPATH, xp)

            if blocks:
                return blocks

        except Exception:
            continue

    return []

def scroll_reviews_until_enough(driver: webdriver.Chrome, target=15):

    scrollable = find_review_scrollable(driver)

    if not scrollable:
        print("[WARN] review container not found")
        return

    last_count = 0
    stable = 0

    while True:

        blocks = get_review_blocks(driver)
        count = len(blocks)

        print(f"[INFO] reviews loaded: {count}")

        if count >= target:
            break

        driver.execute_script(
            "arguments[0].scrollTop = arguments[0].scrollHeight",
            scrollable
        )

        human_sleep(0.8,1.5)

        click_more_buttons_in_reviews(driver)

        new_count = len(get_review_blocks(driver))

        if new_count == last_count:
            stable += 1
        else:
            stable = 0

        last_count = new_count

        if stable >= 4:
            break

def parse_single_review_block(block):

    reviewer_name = None
    rating = None
    review_time = None
    review_content = None

    try:
        reviewer_name = block.find_element(
            By.XPATH,
            ".//div[contains(@class,'d4r55')]"
        ).text
    except:
        pass

    try:
        rating_text = block.find_element(
            By.XPATH,
            ".//span[contains(@aria-label,'sao') or contains(@aria-label,'star')]"
        ).get_attribute("aria-label")

        rating = extract_rating(rating_text)
    except:
        pass

    try:
        review_time = block.find_element(
            By.XPATH,
            ".//span[contains(@class,'rsqaWe')]"
        ).text
    except:
        pass

    try:
        review_content = block.find_element(
            By.XPATH,
            ".//span[contains(@class,'wiI7pd')]"
        ).text
    except:
        pass

    if not review_content:
        return None

    return {
        "reviewer_name": reviewer_name,
        "rating": rating,
        "review_time": review_time,
        "review_content": review_content
    }
def extract_reviews(driver: webdriver.Chrome, max_reviews=15):

    reviews = []

    if not open_reviews_panel(driver):
        print("[WARN] cannot open review panel")
        return reviews

    scroll_reviews_until_enough(driver, target=max_reviews)

    click_more_buttons_in_reviews(driver)

    blocks = get_review_blocks(driver)

    seen = set()

    for block in blocks:

        if len(reviews) >= max_reviews:
            break

        try:

            review_id = block.get_attribute("data-review-id")

            if review_id in seen:
                continue

            seen.add(review_id)

            parsed = parse_single_review_block(block)

            if parsed:
                reviews.append(parsed)

        except StaleElementReferenceException:
            continue

    return reviews

# =========================================================
# MAIN SCRAPE FLOW
# =========================================================
def scrape_one_place(driver: webdriver.Chrome, href: str, query: str) -> Optional[Dict[str, Any]]:
    def _run():
        open_place_in_new_tab(driver, href)
        try:
            place = parse_place_detail(driver)
            place["search_query"] = query
            place["source_card_url"] = href

            try:
                place["reviews_detail"] = extract_reviews(driver, max_reviews=MAX_REVIEWS)
            except Exception as e:
                print(f"[WARN] extract_reviews failed: {e}")
                place["reviews_detail"] = []

            return place
        finally:
            close_current_tab_and_back(driver)

    return retry(_run, times=RETRY_TIMES, delay=1.2)


def scrape_test_query(driver: webdriver.Chrome, query: str) -> List[Dict[str, Any]]:
    print(f"[INFO] TEST QUERY: {query}")
    open_maps_search(driver, query)
    try_accept_consent(driver)
    scroll_result_list(driver, target_count=MAX_CARDS)

    cards = get_result_cards(driver)
    print(f"[INFO] Total cards collected: {len(cards)}")

    results = []

    for idx, card in enumerate(cards[:MAX_CARDS], start=1):
        href = card["href"]
        title = card["title"]

        print("\n" + "=" * 100)
        print(f"[INFO] Card {idx}/{min(MAX_CARDS, len(cards))}")
        print(f"[INFO] Card title: {title}")
        print(f"[INFO] URL: {href}")

        try:
            place = scrape_one_place(driver, href, query)
            if place:
                print(f"[OK] name           : {place.get('name')}")
                print(f"[OK] rating         : {place.get('rating')}")
                print(f"[OK] total_reviews  : {place.get('total_reviews')}")
                print(f"[OK] category       : {place.get('category_google')}")
                print(f"[OK] address        : {place.get('address')}")
                print(f"[OK] reviews fetched: {len(place.get('reviews_detail', []))}")
                results.append(place)

                # save immediately to avoid losing data
                try:
                    append_place_to_json(place, OUTPUT_JSON)
                except Exception as e:
                    print("[WARN] append json failed:", e)
        except Exception as e:
            print(f"[ERROR] scrape failed for card {idx}: {e}")

    return dedupe_places(results)

# threshold for intermediate save (number of unique places added)
AUTO_SAVE_THRESHOLD = 10


def scrape_all_queries(driver):

    queries = build_search_queries()

    all_results: List[Dict[str, Any]] = []
    saved_count = 0

    for q in queries:

        query = q["query"]

        print("\n" + "#"*100)
        print(f"[QUERY] {query}")

        try:

            results = scrape_test_query(driver, query)

            for r in results:
                r["district_query"] = q["district"]
                r["keyword"] = q["keyword"]
                r["cuisine_group"] = q["cuisine"]

            # extend and dedupe after every query to maintain unique count
            all_results.extend(results)
            all_results = dedupe_places(all_results)

            # auto-save when we have at least AUTO_SAVE_THRESHOLD new places
            if len(all_results) - saved_count >= AUTO_SAVE_THRESHOLD:
                save_json(all_results, OUTPUT_JSON)
                save_csv(all_results, OUTPUT_CSV)
                print(f"[INFO] Auto-saved {len(all_results)} unique places to disk")
                saved_count = len(all_results)

        except Exception as e:

            print("[ERROR] query failed:", e)

    return all_results

# =========================================================
# SAVE
# =========================================================
def save_json(data: List[Dict[str, Any]], path: str):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def append_place_to_json(place: Dict[str, Any], path: str):

    with open(path, "a", encoding="utf-8") as f:
        json.dump(place, f, ensure_ascii=False)
        f.write("\n")

def save_csv(data: List[Dict[str, Any]], path: str):
    rows = []
    for item in data:
        row = item.copy()
        row["reviews_detail"] = json.dumps(item.get("reviews_detail", []), ensure_ascii=False)
        rows.append(row)
    pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8-sig")


# =========================================================
# ENTRY
# =========================================================
def main():
    driver = make_driver()
    try:
        results = scrape_all_queries(driver)

        print("\n" + "#" * 100)
        print(f"[DONE] Total places: {len(results)}")

        save_json(results, OUTPUT_JSON)
        save_csv(results, OUTPUT_CSV)

        print(f"[DONE] Saved JSON: {OUTPUT_JSON}")
        print(f"[DONE] Saved CSV : {OUTPUT_CSV}")

    finally:
        driver.quit()


if __name__ == "__main__":
    main()