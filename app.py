import streamlit as st
import requests
from bs4 import BeautifulSoup
import re
import json

# পেজ কনফিগারেশন (অপশনাল, সুন্দর দেখানোর জন্য)
st.set_page_config(page_title="Amazon Scraper", page_icon="🛒")

def get_amazon_data(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9"
    }

    try:
        response = requests.get(url, headers=headers)
        # যদি পেজ লোড না হয় তবে এরর দেখাবে
        if response.status_code != 200:
            return None
            
        soup = BeautifulSoup(response.text, "html.parser")

        # 1. Product Title বের করা
        title = soup.find(id="productTitle")
        product_title = title.get_text(strip=True) if title else "Title Not Found"

        # 2. Image URL বের করা
        image_url = None

        # Method A: JSON ডাটা থেকে
        imgs = soup.find("img", {"id": "landingImage"})
        if imgs and imgs.get("data-a-dynamic-image"):
            json_data = imgs.get("data-a-dynamic-image")
            first_img = list(json.loads(json_data).keys())[0]
            image_url = first_img

        # Method B: সোর্স কোড থেকে fallback search
        if not image_url:
            match = re.search(r'"hiRes":"(.*?)"', response.text)
            if match:
                image_url = match.group(1)

        # Final fallback
        if not image_url:
            image_url = "https://via.placeholder.com/300?text=Image+Not+Found" # ডিফল্ট ইমেজ

        return {
            "product_title": product_title,
            "image_url": image_url
        }
    
    except Exception as e:
        return {"error": str(e)}

# --------- Streamlit UI ---------

st.title("🛒 Amazon Product Info Extractor")
st.write("Amazon এর প্রোডাক্ট লিংক নিচে দিয়ে তথ্য দেখুন।")

# ইনপুট নেওয়ার ঘর
url = st.text_input("Enter Amazon Product URL:", placeholder="Paste link here...")

# বাটন চাপলে কাজ শুরু হবে
if st.button("Get Data"):
    if url:
        with st.spinner("Fetching data from Amazon..."):
            data = get_amazon_data(url)

            if data and "error" not in data:
                if data:
                    # টাইটেল দেখানো
                    st.success("Product Found!")
                    st.subheader(data["product_title"])
                    
                    # ছবি দেখানো
                    st.image(data["image_url"], caption="Product Image", width=300)
                    
                    # লিংক কপি করার জন্য টেক্সট
                    st.text_area("Image Link:", data["image_url"])
                else:
                    st.error("Could not fetch data via requests. Amazon might be blocking the bot.")
            elif data and "error" in data:
                st.error(f"Error occurred: {data['error']}")
    else:
        st.warning("Please enter a valid URL first.")
