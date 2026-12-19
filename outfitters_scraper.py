import os
import re
import time
import random
import requests
import pandas as pd
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE = "https://outfitters.com.pk"
USER_AGENT = "UniversityScrapingProject/1.0 (contact: muhammad-haseeb.anjum@edu.devinci.fr)"
QUICK_TEST = False
ROWS_PER_GROUP = 500       # target rows for each of Men / Women / Girls / Boys
MAX_PAGES = 6
DELAY = (2, 3.5)

CSV_FILE = "outfitters_products_small.csv"
DONE_FILE = "outfitters_done_small.txt"     # remembers finished collections (for resume)

# (gender, age_group, [(category, collection handle), ...])
SEGMENTS = [
    ("Men", "Adult", [
        ("Outerwear", "men-outerwear"), ("Sweaters", "men-sweater-1"),
        ("Sweatshirts/Hoodies", "men-sweatshirts"), ("Shirts", "men-shirts"),
        ("T-Shirts", "men-t-shirts"), ("Polos", "men-polo-shirts"),
        ("Jeans", "men-denim-collection"), ("Trousers", "men-trousers"),
        ("Activewear", "men-activewear"), ("Shorts", "men-shorts"),
        ("Underwear", "men-underwears"), ("Footwear", "men-footwear"),
        ("Fragrances", "men-fragrances"), ("Accessories", "men-accessories")]),
    ("Women", "Adult", [
        ("Outerwear", "women-outerwear"), ("Sweaters", "women-sweaters"),
        ("Sweatshirts/Hoodies", "women-sweatshirts"),
        ("Dresses/Jumpsuits", "women-dresses-and-jumpsuit"),
        ("Shirts", "women-shirts"), ("T-Shirts", "women-t-shirts"),
        ("Jeans", "women-denim-collection"), ("Trousers", "women-trouser"),
        ("Skirts/Shorts", "women-skirts-and-shorts"),
        ("Activewear", "women-activewear"), ("Underwear", "women-underwears"),
        ("Footwear", "women-footwear"), ("Fragrances", "women-fragrances"),
        ("Accessories", "accessories-women")]),
    ("Girls", "Toddler", [
        ("Outerwear", "toddler-girls-outerwear"),
        ("Sweatshirts/Hoodies", "girls-sweat-shirt"),
        ("Sweaters", "toddler-girl-sweater"),
        ("Dresses/Jumpsuits", "baby-girls-dresses"),
        ("T-Shirts", "baby-girls-t-shirts"), ("Shirts", "baby-girls-shirts"),
        ("Co-ord sets", "baby-girls-suit"), ("Jeans", "baby-girls-jeans"),
        ("Trousers", "baby-girls-trousers"), ("Footwear", "baby-girls-shoes"),
        ("Accessories", "toddler-girl-accessories")]),
    ("Girls", "Junior", [
        ("Outerwear", "juniors-girl-outerwear"),
        ("Sweatshirts/Hoodies", "girls-sweatshirts"),
        ("Sweaters", "junior-girl-sweater"), ("T-Shirts", "girls-t-shirts"),
        ("Shirts", "girls-shirts"), ("Co-ord sets", "junior-girls-suits"),
        ("Dresses/Jumpsuits", "girls-dresses-and-jumpsuit"),
        ("Jeans", "junior-girls-jeans"), ("Trousers", "junior-girls-trousers"),
        ("Skirts/Shorts", "girls-skirts"), ("Footwear", "junior-girls-shoes"),
        ("Fragrances", "junior-girls-fragrances"),
        ("Accessories", "junior-girls-4-years-14-years")]),
    ("Boys", "Toddler", [
        ("Outerwear", "baby-boy-outerwear"), ("Sweaters", "toddler-boy-sweater"),
        ("Sweatshirts/Hoodies", "boys-sweatshirt"),
        ("T-Shirts", "baby-boy-t-shirt"), ("Shirts", "baby-boy-shirt"),
        ("Co-ord sets", "baby-boys-suits"), ("Jeans", "baby-boy-jeans"),
        ("Trousers", "baby-boy-trousers-1"), ("Footwear", "baby-boy-shoes"),
        ("Accessories", "toddler-boy-accessories")]),
    ("Boys", "Junior", [
        ("Outerwear", "boys-jackets-coats"), ("Sweaters", "junior-boys-sweater"),
        ("Sweatshirts/Hoodies", "boys-sweatshirts"),
        ("T-Shirts", "juniors-boy-t-shirts"), ("Shirts", "juniors-boy-shirts"),
        ("Co-ord sets", "juniors-boy-co-ord-sets"), ("Jeans", "juniors-boy-jeans"),
        ("Trousers", "junior-boys-trousers"), ("Footwear", "junior-boy-shoes"),
        ("Fragrances", "junior-boys-fragrances"),
        ("Accessories", "junior-boys-accessories")]),
]

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})


def parse_price(text):
    m = re.search(r"[\d,]+(?:\.\d+)?", text or "")
    return float(m.group().replace(",", "")) if m else None


def fetch(url, tries=5):
    """GET with retries. Waits longer after each failure; returns None if all fail."""
    for attempt in range(1, tries + 1):
        try:
            resp = session.get(url, timeout=20)
            if resp.status_code in (429, 503):
                wait = 30 * attempt
                print(f"    server busy (HTTP {resp.status_code}), waiting {wait}s")
                time.sleep(wait)
                continue
            return resp
        except requests.RequestException:
            wait = 15 * attempt
            print(f"    connection problem (try {attempt}/{tries}), waiting {wait}s")
            time.sleep(wait)
    return None


def scrape_collection(gender, age, category, handle, cap):
    """Collect up to `cap` products from one collection. Returns (rows, finished_ok)."""
    rows, local_seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        resp = fetch(f"{BASE}/collections/{handle}?page={page}")
        if resp is None:
            return rows, False
        if resp.status_code != 200:
            print(f"    stop page {page}: HTTP {resp.status_code}")
            break
        soup = BeautifulSoup(resp.text, "html.parser")
        cards = soup.select("li.grid__item") or soup.select("div.card-wrapper")
        new_on_page = 0
        for card in cards:
            link = card.select_one("a[href*='/products/']")
            if not link:
                continue
            product_url = urljoin(BASE, link["href"].split("?")[0])
            if product_url in local_seen:
                continue
            local_seen.add(product_url)
            new_on_page += 1
            name_tag = card.select_one(".card__heading") or link
            sale = card.select_one(".price-item--sale")
            regular = card.select_one(".price-item--regular")
            current = sale or regular
            rows.append({
                "gender": gender, "age_group": age, "category": category,
                "name": name_tag.get_text(strip=True),
                "price_pkr": parse_price(current.get_text() if current else ""),
                "original_price_pkr": parse_price(regular.get_text() if regular else ""),
                "on_sale": sale is not None,
                "url": product_url,
            })
            if len(rows) >= cap:
                return rows, True
        if new_on_page == 0:      # empty or repeated page: collection finished
            break
        time.sleep(random.uniform(*DELAY))
    return rows, True


def analyze(df):
    order = ["Men", "Women", "Girls", "Boys"]
    print("\n=== Price summary by gender (PKR) ===")
    g = df.groupby("gender")["price_pkr"].agg(["count", "mean", "median", "min", "max"]).round(0)
    print(g.reindex([x for x in order if x in g.index]))

    print("\n=== Share of items on sale, by gender ===")
    print((df.groupby("gender")["on_sale"].mean() * 100).round(1).astype(str) + " %")

    print("\n=== Median price by category and gender (PKR) ===")
    pivot = df.pivot_table(index="category", columns="gender",
                           values="price_pkr", aggfunc="median").round(0)
    pivot = pivot[[c for c in order if c in pivot.columns]]
    print(pivot)
    pivot.to_csv("outfitters_median_price_by_category_gender.csv")

    try:
        import matplotlib.pyplot as plt
        present = [x for x in order if x in df["gender"].unique()]
        data = [df.loc[df.gender == x, "price_pkr"].dropna() for x in present]
        plt.figure(figsize=(7, 5))
        try:
            plt.boxplot(data, tick_labels=present)   # matplotlib 3.9+
        except TypeError:
            plt.boxplot(data, labels=present)        # older matplotlib
        plt.ylabel("Price (PKR)")
        plt.title("Outfitters price distribution by gender")
        plt.tight_layout()
        plt.savefig("outfitters_price_by_gender.png", dpi=150)
        plt.close()

        pivot.plot(kind="bar", figsize=(11, 5))
        plt.ylabel("Median price (PKR)")
        plt.title("Median price by category and gender")
        plt.tight_layout()
        plt.savefig("outfitters_median_by_category_gender.png", dpi=150)
        plt.close()
        print("\nSaved charts: outfitters_price_by_gender.png, "
              "outfitters_median_by_category_gender.png")
    except ImportError:
        print("Install matplotlib for charts: pip install matplotlib")


def main():
    jobs = []
    for gender, age, items in SEGMENTS:
        chosen = items[:2] if QUICK_TEST else items
        jobs += [(gender, age, cat, handle) for cat, handle in chosen]

    # how many products to take from each collection so each gender totals ~ROWS_PER_GROUP
    per_gender = {}
    for gender, *_ in jobs:
        per_gender[gender] = per_gender.get(gender, 0) + 1
    cap_for = {g: max(1, ROWS_PER_GROUP // n) for g, n in per_gender.items()}
    print("Rows taken per collection:", cap_for)

    # resume support
    all_rows, done = [], set()
    if os.path.exists(CSV_FILE) and os.path.exists(DONE_FILE):
        all_rows = pd.read_csv(CSV_FILE).to_dict("records")
        with open(DONE_FILE, encoding="utf-8") as f:
            done = {line.strip() for line in f if line.strip()}
        print(f"Resuming: {len(done)} collections already finished, {len(all_rows)} rows loaded.")
    seen = {r["url"] for r in all_rows}

    for i, (gender, age, cat, handle) in enumerate(jobs, 1):
        key = f"{gender}|{age}|{cat}"
        if key in done:
            continue
        print(f"[{i}/{len(jobs)}] {gender} / {age} / {cat}  ({handle})")
        rows, ok = scrape_collection(gender, age, cat, handle, cap_for[gender])
        for row in rows:
            if row["url"] not in seen:
                seen.add(row["url"])
                all_rows.append(row)
        pd.DataFrame(all_rows).to_csv(CSV_FILE, index=False, encoding="utf-8-sig")
        if not ok:
            print("\nConnection lost. Data so far is saved. "
                  "Check your internet, then run the script again to continue.")
            return
        with open(DONE_FILE, "a", encoding="utf-8") as f:
            f.write(key + "\n")
        print(f"    got {len(rows)} | total unique so far: {len(all_rows)}")

    df = pd.DataFrame(all_rows)
    print(f"\nSaved {len(df)} products to {CSV_FILE}")
    print(df.groupby("gender").size().to_string())
    if not df.empty:
        analyze(df)


if __name__ == "__main__":
    main()