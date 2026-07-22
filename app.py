import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json

# পেজ কনফিগারেশন
st.set_page_config(page_title="Amazon Scraper", page_icon="🛒")

# Amazon ইমেজ URL গুলোতে সাইজ টোকেন থাকে (যেমন: ._AC_SX679_.)
# এই টোকেন বাদ দিলে মূল full-resolution ইমেজ পাওয়া যায়।
SIZE_TOKEN = re.compile(r"\._[A-Za-z0-9,_-]+_\.", re.IGNORECASE)


def upgrade_image_url(url: str) -> str:
    """যেকোনো Amazon ইমেজ লিংককে সর্বোচ্চ রেজোলিউশনে রূপান্তর করে।"""
    if not url:
        return url
    # ._AC_SX679_.jpg  ->  .jpg  (original/full-res)
    return SIZE_TOKEN.sub(".", url)


def get_amazon_data(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }

    try:
        # একই session ব্যবহার + timeout দিলে ব্লক হওয়ার সম্ভাবনা কমে
        session = requests.Session()
        response = session.get(url, headers=headers, timeout=15)

        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code} — Amazon likely blocked the request."}

        html = response.text
        soup = BeautifulSoup(html, "html.parser")

        # 1. Product Title
        title = soup.find(id="productTitle")
        product_title = title.get_text(strip=True) if title else "Title Not Found"

        # 2. High-resolution ইমেজ বের করা (মান অনুযায়ী সাজানো)
        candidates = []  # (width*height, url) — বড় area আগে

        # Method A: page source থেকে সব "hiRes" ইমেজ (সবচেয়ে ভালো মান)
        for m in re.findall(r'"hiRes":"(https:[^"]+?)"', html):
            hires = m.encode().decode("unicode_escape")  # \/ -> /
            candidates.append((10**9, upgrade_image_url(hires)))  # hiRes সর্বোচ্চ অগ্রাধিকার

        # Method B: data-a-dynamic-image JSON থেকে সবচেয়ে বড় ভ্যারিয়েন্ট
        imgs = soup.find("img", {"id": "landingImage"})
        if imgs and imgs.get("data-a-dynamic-image"):
            try:
                dyn = json.loads(imgs["data-a-dynamic-image"])  # {url: [w, h], ...}
                for img_url, dims in dyn.items():
                    area = (dims[0] * dims[1]) if len(dims) == 2 else 0
                    candidates.append((area, upgrade_image_url(img_url)))
            except (json.JSONDecodeError, TypeError):
                pass

        # Method C: fallback — landingImage-এর সরাসরি src
        if imgs and imgs.get("src"):
            candidates.append((0, upgrade_image_url(imgs["src"])))

        # ডুপ্লিকেট বাদ দিয়ে area অনুযায়ী সাজানো
        seen, gallery = set(), []
        for _, img_url in sorted(candidates, key=lambda c: c[0], reverse=True):
            if img_url not in seen:
                seen.add(img_url)
                gallery.append(img_url)

        image_url = gallery[0] if gallery else "https://via.placeholder.com/300?text=Image+Not+Found"

        return {
            "product_title": product_title,
            "image_url": image_url,
            "gallery": gallery,  # সব high-res ইমেজের লিস্ট
        }

    except requests.exceptions.Timeout:
        return {"error": "Request timed out. Try again."}
    except Exception as e:
        return {"error": str(e)}


# --------- Streamlit UI ---------

st.title("🛒 Amazon Product Info Extractor")
st.write("Amazon এর প্রোডাক্ট লিংক নিচে দিয়ে high-resolution তথ্য দেখুন।")

url = st.text_input("Enter Amazon Product URL:", placeholder="Paste link here...")

if st.button("Get Data"):
    if not url:
        st.warning("Please enter a valid URL first.")
    else:
        with st.spinner("Fetching data from Amazon..."):
            data = get_amazon_data(url)

        if not data:
            st.error("Could not fetch data. Amazon might be blocking the bot.")
        elif "error" in data:
            st.error(f"Error occurred: {data['error']}")
        else:
            st.success("Product Found!")
            st.subheader(data["product_title"])

            # মূল high-res ইমেজ (full width দিলে quality ভালো বোঝা যায়)
            st.image(data["image_url"], caption="Highest-resolution image", use_container_width=True)
            st.text_area("Image Link (full-res):", data["image_url"])

            # বাকি সব ইমেজ (gallery)
            extra = data["gallery"][1:]
            if extra:
                with st.expander(f"See all {len(data['gallery'])} images"):
                    st.image(extra, width=200)
                    st.text_area("All image links:", "\n".join(data["gallery"]), height=120)
