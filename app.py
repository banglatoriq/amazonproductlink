import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json

# পেজ কনফিগারেশন
st.set_page_config(page_title="Amazon Scraper", page_icon="🛒", layout="centered")

# Amazon ইমেজ URL গুলোতে সাইজ টোকেন থাকে (যেমন: ._AC_SX679_.)
# এই টোকেন বাদ দিলে মূল full-resolution ইমেজ পাওয়া যায়।
SIZE_TOKEN = re.compile(r"\._[A-Za-z0-9,_-]+_\.", re.IGNORECASE)

# প্লেসহোল্ডার / স্প্রাইট / ট্র্যাকিং পিক্সেল বাদ দেওয়ার জন্য
JUNK = ("grey-pixel", "transparent", "sprite", "pixel.gif", "1x1", "loading")


def _unescape(u: str) -> str:
    r"""JSON সোর্সে থাকা \/ কে / বানায়।"""
    return u.replace("\\/", "/") if u else u


def upgrade_image_url(url: str) -> str:
    """যেকোনো Amazon ইমেজ লিংককে সর্বোচ্চ রেজোলিউশনে রূপান্তর করে।"""
    if not url:
        return url
    return SIZE_TOKEN.sub(".", _unescape(url))


def is_real_image(url: str) -> bool:
    """placeholder/base64/sprite ইমেজ বাদ দেয়।"""
    if not url or url.startswith("data:") or not url.startswith("http"):
        return False
    return not any(j in url.lower() for j in JUNK)


def dedupe(items):
    seen, out = set(), []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def extract_videos(html, soup):
    """প্রোডাক্টের সব ভিডিও (main gallery + description/A+) বের করে।"""
    mp4, hls = [], []

    # সোর্স কোড থেকে সরাসরি ভিডিও লিংক
    for m in re.findall(r'"(https:[^"]+?\.mp4)"', html):
        u = _unescape(m)
        if "amazon" in u:
            mp4.append(u)
    for m in re.findall(r'"(https:[^"]+?\.m3u8)"', html):
        u = _unescape(m)
        if "amazon" in u:
            hls.append(u)

    # data-video-url অ্যাট্রিবিউট থেকে
    for tag in soup.find_all(attrs={"data-video-url": True}):
        u = _unescape(tag["data-video-url"])
        (mp4 if u.endswith(".mp4") else hls).append(u)

    return dedupe(mp4), dedupe(hls)


def extract_description_media(soup):
    """A+ Content / Product Description সেকশনের সব ইমেজ বের করে।"""
    images = []
    selectors = [
        "#aplus", "#aplus_feature_div", "#aplusBrandStory_feature_div",
        "#aplus3p_feature_div", "#dpx-aplus-product-description_feature_div",
        "#productDescription",
    ]
    for sel in selectors:
        container = soup.select_one(sel)
        if not container:
            continue

        # <img> ট্যাগ (lazy-load হলে data-src / data-a-hires এ থাকে)
        for img in container.find_all("img"):
            src = (img.get("data-a-hires") or img.get("data-src")
                   or img.get("data-old-hires") or img.get("src"))
            if is_real_image(src):
                images.append(upgrade_image_url(src))

        # CSS background-image
        for el in container.find_all(style=re.compile(r"background-image", re.I)):
            m = re.search(r'url\((["\']?)(https:[^)"\']+)\1\)', el["style"])
            if m and is_real_image(m.group(2)):
                images.append(upgrade_image_url(m.group(2)))

    return dedupe(images)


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
        session = requests.Session()
        response = session.get(url, headers=headers, timeout=15)

        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code} — Amazon likely blocked the request."}

        html = response.text
        soup = BeautifulSoup(html, "html.parser")

        # 1. Product Title
        title = soup.find(id="productTitle")
        product_title = title.get_text(strip=True) if title else "Title Not Found"

        # 2. Main gallery — high-resolution ইমেজ (area অনুযায়ী সাজানো)
        candidates = []

        # Method A: page source থেকে সব "hiRes" (সর্বোচ্চ মান)
        for m in re.findall(r'"hiRes":"(https:[^"]+?)"', html):
            candidates.append((10**9, upgrade_image_url(m)))

        # Method B: data-a-dynamic-image JSON থেকে সবচেয়ে বড় ভ্যারিয়েন্ট
        imgs = soup.find("img", {"id": "landingImage"})
        if imgs and imgs.get("data-a-dynamic-image"):
            try:
                dyn = json.loads(imgs["data-a-dynamic-image"])
                for img_url, dims in dyn.items():
                    area = (dims[0] * dims[1]) if len(dims) == 2 else 0
                    candidates.append((area, upgrade_image_url(img_url)))
            except (json.JSONDecodeError, TypeError):
                pass

        # Method C: fallback — landingImage src
        if imgs and imgs.get("src"):
            candidates.append((0, upgrade_image_url(imgs["src"])))

        gallery = dedupe([u for _, u in sorted(candidates, key=lambda c: c[0], reverse=True)])
        image_url = gallery[0] if gallery else "https://via.placeholder.com/300?text=Image+Not+Found"

        # 3. Videos + Description media
        videos, streaming = extract_videos(html, soup)
        description_images = extract_description_media(soup)

        return {
            "product_title": product_title,
            "image_url": image_url,
            "gallery": gallery,
            "description_images": description_images,
            "videos": videos,
            "streaming_videos": streaming,
        }

    except requests.exceptions.Timeout:
        return {"error": "Request timed out. Try again."}
    except Exception as e:
        return {"error": str(e)}


# --------- Streamlit UI ---------

st.title("🛒 Amazon Product Media Extractor")
st.write("Amazon প্রোডাক্ট লিংক দিন — high-res ইমেজ, ভিডিও ও description-এর সব media পাবেন।")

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

            # ----- Main high-res image -----
            st.image(data["image_url"], caption="Highest-resolution image", use_container_width=True)
            st.text_area("Main image link (full-res):", data["image_url"])

            # ----- All gallery images -----
            extra = data["gallery"][1:]
            if extra:
                with st.expander(f"🖼️ All product photos ({len(data['gallery'])})"):
                    st.image(extra, width=200)
                    st.text_area("All photo links:", "\n".join(data["gallery"]), height=120)

            # ----- Videos -----
            vids, hls = data["videos"], data["streaming_videos"]
            if vids or hls:
                st.markdown(f"### 🎬 Videos ({len(vids) + len(hls)})")
                for v in vids:
                    st.video(v)          # mp4 সরাসরি প্লে হয়
                if hls:
                    st.caption("Streaming (.m3u8) — direct links (browser player লাগবে):")
                    st.text_area("Streaming video links:", "\n".join(hls), height=80)
                if vids:
                    st.text_area("Downloadable video links (.mp4):", "\n".join(vids), height=80)
            else:
                st.info("No product videos found.")

            # ----- Description / A+ Content media -----
            desc_imgs = data["description_images"]
            if desc_imgs:
                with st.expander(f"📄 Description / A+ Content images ({len(desc_imgs)})"):
                    st.image(desc_imgs, width=250)
                    st.text_area("Description image links:", "\n".join(desc_imgs), height=150)
            else:
                st.info("No description/A+ content images found.")
