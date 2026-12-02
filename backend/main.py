import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import re
import threading
import time
import traceback
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote_plus, urljoin, urlparse

import fal_client
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, HttpUrl

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env")

WIRO_BASE_URL = "https://api.wiro.ai/v1"
SCRAPEDO_URL = "https://api.scrape.do/"
IMAGE_MODEL = "fal-ai/flux-pro/kontext"
VIDEO_MODEL = "fal-ai/minimax/video-01/image-to-video"
WIRO_TEXT_MODEL = ("qwen", "qwen2-5-7b-instruct")
WIRO_POLL_TIMEOUT_SECONDS = 45
SOURCE_LIMIT = 18_000
REQUEST_TIMEOUT = 35
RATE_LIMIT = 15
RATE_WINDOW_SECONDS = 60
CACHE_FILE = BACKEND_DIR / "data" / "demo_cache.json"
logger = logging.getLogger(__name__)

app = FastAPI(title="NeuroMerce Growth Cockpit", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_rate_lock = threading.Lock()
_request_times: Dict[str, Deque[float]] = defaultdict(deque)
_cache_lock = threading.Lock()
_jobs_lock = threading.Lock()
_video_jobs: Dict[str, Dict[str, Any]] = {}


class AnalyzeRequest(BaseModel):
    url: HttpUrl
    product_name: Optional[str] = Field(default=None, max_length=200)


class Competitor(BaseModel):
    name: str
    price: Optional[float] = None
    currency: str = "TRY"
    stock_status: str = "Bilinmiyor"
    url: str


class MarketCard(BaseModel):
    min_price: Optional[float] = None
    avg_price: Optional[float] = None
    max_price: Optional[float] = None
    current_price: Optional[float] = None
    position_label: str
    competitors: List[Competitor] = Field(default_factory=list)


class VoiceInsight(BaseModel):
    text: str
    rating: Optional[float] = None
    source_urls: List[str] = Field(default_factory=list)


class ComplaintInsight(VoiceInsight):
    preventive_action: str


class FAQ(BaseModel):
    question: str
    answer: str
    source_urls: List[str] = Field(default_factory=list)


class CustomerVoice(BaseModel):
    praised: List[VoiceInsight] = Field(default_factory=list)
    complaints: List[ComplaintInsight] = Field(default_factory=list)
    faqs: List[FAQ] = Field(default_factory=list)


class ListingCopy(BaseModel):
    seo_title: str
    short_description: str
    top_faq_question: str
    top_faq_answer: str
    ad_hook: str


class AnalysisScenario(BaseModel):
    title: str
    description: str
    estimated_monthly_delta_try: Optional[float] = None
    source_urls: List[str] = Field(default_factory=list)


class Media(BaseModel):
    lifestyle_image_url: str
    video_url: Optional[str] = None
    video_job_id: Optional[str] = None
    video_status: str
    error_detail: Optional[str] = None


class Source(BaseModel):
    label: str
    url: str
    kind: str = "live"


class AnalysisResponse(BaseModel):
    product_title: str
    original_image_url: str
    roi_savings_try: Optional[float] = None
    commercial_recommendation: str
    market_card: MarketCard
    customer_voice: CustomerVoice
    listing_copy: ListingCopy
    scenarios: List[AnalysisScenario] = Field(default_factory=list)
    media: Media
    sources: List[Source]


def _configured(name: str) -> bool:
    value = os.getenv(name, "").strip()
    return bool(value and not (value.startswith("<") and value.endswith(">")))


def _check_rate_limit(request: Request) -> bool:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _rate_lock:
        history = _request_times[client_ip]
        while history and now - history[0] >= RATE_WINDOW_SECONDS:
            history.popleft()
        if len(history) >= RATE_LIMIT:
            return False
        history.append(now)
        return True


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.method == "POST" and request.url.path == "/api/analyze" and not _check_rate_limit(request):
        return JSONResponse(
            status_code=429,
            content={"detail": "Dakikada en fazla 15 analiz isteği. Yaklaşık bir dakika sonra yeniden deneyin."},
            headers={"Retry-After": str(RATE_WINDOW_SECONDS)},
        )
    return await call_next(request)


def _validate_public_url(value: str) -> None:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Yalnızca kullanıcı bilgisi içermeyen HTTP/HTTPS URL'leri kabul edilir.")
    if host == "localhost" or host.endswith((".localhost", ".local")):
        raise HTTPException(status_code=422, detail="Yerel ağ adresleri ürün URL'si olarak kullanılamaz.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    if not address.is_global:
        raise HTTPException(status_code=422, detail="Genel erişime açık bir ürün URL'si girin.")


def _scrapedo_get(target_url: str, token: str) -> str:
    try:
        response = requests.get(
            SCRAPEDO_URL,
            params={
                "token": token,
                "url": target_url,
                "render": "true",
                "super": "true",
                "geoCode": "tr",
            },
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Scrape.do bağlantısı başarısız: {exc}") from exc
    if not response.ok:
        raise HTTPException(status_code=502, detail=f"Scrape.do HTTP {response.status_code}.")
    html = response.text
    if not html.strip():
        raise HTTPException(status_code=502, detail="Scrape.do boş içerik döndürdü.")
    return html


def _remove_personal_fields(soup: BeautifulSoup) -> None:
    personal_markers = re.compile(
        r"(reviewer|review-author|author-name|user-name|username|profile|avatar|"
        r"customer-name|author|reviewer-name|user-avatar|customer-profile)",
        re.IGNORECASE,
    )
    for node in reversed(list(soup.find_all(True))):
        if node.name in {"script", "style", "noscript", "svg", "iframe", "form", "button"}:
            node.decompose()
            continue
        classes = node.get("class", [])
        if isinstance(classes, str):
            classes = [classes]
        attributes = " ".join(
            [
                str(node.get("id", "")),
                " ".join(classes),
                str(node.get("itemprop", "")),
                str(node.get("aria-label", "")),
                str(node.get("data-testid", "")),
                str(node.get("data-hook", "")),
            ]
        )
        if personal_markers.search(attributes):
            node.decompose()


def _parse_market_price(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)):
        price = float(value)
        return price if math.isfinite(price) and price >= 0 else None
    raw = re.sub(r"(?:TRY|TL|₺)", "", str(value), flags=re.IGNORECASE)
    raw = re.sub(r"[^\d,.\s]", "", raw).replace(" ", "")
    if not raw:
        return None
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        tail = raw.rsplit(",", 1)[-1]
        raw = raw.replace(",", ".") if len(tail) in {1, 2} else raw.replace(",", "")
    elif "." in raw:
        tail = raw.rsplit(".", 1)[-1]
        if len(tail) == 3:
            raw = raw.replace(".", "")
    try:
        price = float(raw)
    except ValueError:
        return None
    return price if math.isfinite(price) and price >= 0 else None


def _is_try_offer(offer: Dict[str, Any]) -> bool:
    currency = str(offer.get("currency") or "TRY").strip().upper()
    return currency in {"TRY", "TL", "₺"}


_CURRENCY_PRICE_RE = re.compile(
    r"(?:₺\s*|\b(?:TRY|TL)\s*)(\d[\d.,\s]*\d|\d)|"
    r"(\d[\d.,\s]*\d|\d)\s*(?:TRY|TL)\b",
    re.IGNORECASE,
)


def _extract_currency_prices(text: str) -> List[float]:
    prices: List[float] = []
    for match in _CURRENCY_PRICE_RE.finditer(text or ""):
        price = _parse_market_price(match.group(1) or match.group(2))
        if price is not None and price not in prices:
            prices.append(price)
    return prices


def _parse_review_rating(value: Any) -> Optional[float]:
    rating = _as_price(value)
    if rating is not None:
        return rating if 0 <= rating <= 5 else None
    text = str(value or "")
    patterns = (
        r"(\d(?:[.,]\d+)?)\s*(?:out of|/)\s*5",
        r"5\s*(?:yıldız\s*)?üzerinden\s*(\d(?:[.,]\d+)?)",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return _as_price(match.group(1).replace(",", "."))
    match = re.search(r"\b([0-5](?:[.,]\d+)?)\b", text)
    return _as_price(match.group(1).replace(",", ".")) if match else None


def _sanitize_review_text(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "", text)
    text = re.sub(r"(?<!\w)@[\w.]+", "", text)
    text = re.sub(
        r"(?i)\b(?:sipariş|order)\s*(?:numarası|numara|no|number)\s*[:#]?\s*[\w-]+",
        "",
        text,
    )
    text = re.sub(r"(?<!\w)(?:\+?90[\s.-]?)?(?:\(?0\d{3}\)?[\s.-]?)?\d{3}[\s.-]?\d{2,3}[\s.-]?\d{2,4}(?!\w)", "", text)
    return re.sub(r"\s+", " ", text).strip(" \t\r\n-–—,:;")


def _review_search_source(product_name: str) -> Dict[str, str]:
    original_name = product_name.strip()[:120]
    review_subject = re.sub(
        r"\b\d+(?:[.,]\d+)?\s*(?:l|lt|liter|litre|ml|oz|qt)\b",
        "",
        original_name,
        flags=re.IGNORECASE,
    )
    review_subject = re.sub(r"\s+", " ", review_subject).strip()
    query = f"{review_subject or original_name} yorum deneyim memnuniyet"
    return {
        "label": (
            "Kullanıcı yorumu araması (Google; ürün ailesi)"
            if review_subject and review_subject != original_name
            else "Kullanıcı yorumu araması (Google)"
        ),
        "url": f"https://www.google.com/search?gl=tr&hl=tr&q={quote_plus(query)}",
        "query": query,
    }


def _looks_like_review_excerpt(text: str) -> bool:
    normalized = text.lower()
    if len(text) < 35 or re.search(r"bu sayfada bilgi yok|sonuç bulunamadı|sign in|giriş yap", normalized):
        return False
    review_markers = (
        "bende", "benim", "aldım", "satın aldım", "kullanıyorum", "memnun", "beğen",
        "tavsiye", "şikayet", "sorun", "sızdır", "kırıl", "koku", "güzel", "kaliteli",
        "dayanıklı", "leak", "love", "great", "bought", "recommend", "works", "problem",
    )
    return any(marker in normalized for marker in review_markers)


def _review_sentiment(review: Dict[str, Any]) -> Optional[str]:
    text = re.sub(r"\s+", " ", str(review.get("text") or "")).strip()
    rating = _parse_review_rating(review.get("rating"))
    normalized = text.lower()
    positive_terms = (
        "güzel", "harika", "kalite", "sağlam", "kolay", "memnun", "beğen", "dayanıklı", "iyi",
    )
    negative_terms = (
        "kötü", "bozuk", "kırık", "şikayet", "sorun", "sızdır", "ağır", "pahalı", "gecik", "eksik",
    )
    if (rating is not None and rating >= 4) or any(term in normalized for term in positive_terms):
        return "praised"
    if (rating is not None and rating <= 2) or any(term in normalized for term in negative_terms):
        return "complaints"
    return None


def _stock_status(text: str) -> str:
    normalized = (text or "").lower()
    compact = re.sub(r"[^a-z]", "", normalized)
    if re.search(r"stokta\s*yok|stokta\s*değil|tükendi|out of stock|sold out|unavailable", normalized) or any(
        marker in compact for marker in ("outofstock", "soldout")
    ):
        return "Stokta yok"
    if re.search(r"stokta|hemen\s*al|in stock|available", normalized) or "instock" in compact:
        return "Stokta"
    return "Bilinmiyor"


def _page_has_usable_data(page: Dict[str, Any]) -> bool:
    text = str(page.get("text") or "").strip()
    blocked_markers = ("access denied", "captcha", "robot check", "verify you are human", "request blocked")
    if any(marker in text.lower() for marker in blocked_markers) and not any(
        page.get(key) for key in ("image_url", "offers", "reviews", "faqs")
    ):
        return False
    return bool(len(text) >= 40 or page.get("image_url") or page.get("offers") or page.get("reviews") or page.get("faqs"))


def _extract_page(html: str, source_url: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title = re.sub(r"\s+", " ", soup.title.get_text(" ", strip=True)).strip() if soup.title else ""
    meta_image_url = ""
    image_url = ""
    for key in ("og:image", "twitter:image"):
        image_tag = soup.find("meta", property=key) or soup.find("meta", attrs={"name": key})
        if image_tag and image_tag.get("content"):
            meta_image_url = urljoin(source_url, str(image_tag["content"]))
            break

    product_offers: List[Dict[str, Any]] = []
    reviews: List[Dict[str, Any]] = []
    faqs: List[Dict[str, str]] = []

    def visit_jsonld(value: Any) -> None:
        nonlocal title, image_url
        if isinstance(value, list):
            for child in value:
                visit_jsonld(child)
            return
        if not isinstance(value, dict):
            return
        product_type = value.get("@type", [])
        type_names = product_type if isinstance(product_type, list) else [product_type]
        review_body = value.get("reviewBody")
        if isinstance(review_body, str) and review_body.strip():
            review_rating = value.get("reviewRating")
            if isinstance(review_rating, dict):
                review_rating = review_rating.get("ratingValue")
            sanitized_review = _sanitize_review_text(review_body)
            review_entry = {
                "text": sanitized_review[:1000],
                "rating": _parse_review_rating(review_rating),
            }
            if sanitized_review and review_entry not in reviews:
                reviews.append(review_entry)
        if "Question" in type_names:
            question = value.get("name")
            answer = value.get("acceptedAnswer")
            if isinstance(answer, dict):
                answer = answer.get("text")
            if isinstance(question, str) and isinstance(answer, str) and question.strip() and answer.strip():
                faq_entry = {"question": question.strip()[:300], "answer": answer.strip()[:1000]}
                if faq_entry not in faqs:
                    faqs.append(faq_entry)
        if "Product" in type_names:
            title = title or str(value.get("name", ""))
            images = value.get("image", [])
            if isinstance(images, str):
                image_url = image_url or urljoin(source_url, images)
            elif isinstance(images, list) and images:
                first_image = images[0]
                image_url = image_url or urljoin(
                    source_url,
                    str(first_image.get("url", "")) if isinstance(first_image, dict) else str(first_image),
                )
            raw_offers = value.get("offers", [])
            if isinstance(raw_offers, dict):
                raw_offers = [raw_offers]
            for offer in raw_offers if isinstance(raw_offers, list) else []:
                if not isinstance(offer, dict):
                    continue
                price = offer.get("price") or offer.get("lowPrice")
                if price is None:
                    continue
                parsed_price = _parse_market_price(price)
                if parsed_price is None:
                    continue
                product_offers.append(
                    {
                        "name": urlparse(source_url).hostname or "Ürün sayfası",
                        "price": parsed_price,
                        "currency": offer.get("priceCurrency", "TRY"),
                        "stock_status": str(offer.get("availability", "Bilinmiyor")).rsplit("/", 1)[-1],
                        "url": source_url,
                    }
                )
        for child in value.values():
            if isinstance(child, (dict, list)):
                visit_jsonld(child)

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            visit_jsonld(json.loads(script.string or script.get_text()))
        except (json.JSONDecodeError, TypeError):
            continue

    _remove_personal_fields(soup)
    product_card_selectors = (
        '[itemtype*="Product"], [data-testid*="product-card"], [class*="product-card"], '
        '[class*="productCard"], [class*="product-item"], [class*="productItem"]'
    )
    for card in soup.select(product_card_selectors):
        card_text = re.sub(r"\s+", " ", card.get_text(" ", strip=True)).strip()
        card_prices = _extract_currency_prices(card_text)
        if not card_prices:
            continue
        name_node = card.select_one('[itemprop="name"], h1, h2, h3, [class*="title"]')
        name = name_node.get_text(" ", strip=True) if name_node else ""
        if not name:
            image = card.find("img")
            name = str(image.get("alt", "")).strip() if image else ""
        anchor = card.find("a", href=True)
        offer_url = urljoin(source_url, str(anchor["href"])) if anchor else source_url
        stock = _stock_status(card_text)
        for price in card_prices:
            if not any(item.get("url") == source_url and _parse_market_price(item.get("price")) == price for item in product_offers):
                product_offers.append(
                    {
                        "name": name or title or urlparse(source_url).hostname or "Ürün",
                        "price": price,
                        "currency": "TRY",
                        "stock_status": stock,
                        "url": source_url,
                        "merchant_url": offer_url,
                    }
                )

    review_selectors = (
        '[itemprop="reviewBody"], .review-text, [data-testid*="review-text"], '
        '[data-testid*="review-body"], [data-testid*="review-content"], '
        '[data-hook="review-body"], [data-hook="review-collapsed"], '
        '[class*="review-content"], [class*="review-body"], '
        '[class*="comment-content"], [class*="comment-body"]'
    )
    for node in soup.select(review_selectors):
        review_text = _sanitize_review_text(node.get_text(" ", strip=True))
        if not review_text or len(review_text) < 8:
            continue
        review_parent = node.find_parent(attrs={"itemtype": re.compile(r"Review", re.IGNORECASE)})
        if review_parent is None:
            review_parent = node.find_parent(attrs={"data-hook": "review"})
        rating_node = None
        if review_parent:
            rating_node = review_parent.select_one(
                '[itemprop="ratingValue"], [data-hook="review-star-rating"], [class*="star-rating"]'
            )
        rating_value = None
        if rating_node:
            rating_value = rating_node.get("content") or rating_node.get_text(" ", strip=True)
        review_entry = {"text": review_text[:1000], "rating": _parse_review_rating(rating_value)}
        if review_entry not in reviews:
            reviews.append(review_entry)

    search_query = unquote_plus(parse_qs(urlparse(source_url).query).get("q", [""])[0]).lower()
    if re.search(r"yorum|review|değerlendirme|şikayet", search_query):
        seen_review_texts = {review["text"] for review in reviews}
        for result in soup.select("div.MjjYud"):
            snippet = result.select_one(".VwiC3b, [data-sncf]")
            if not snippet:
                continue
            review_text = _sanitize_review_text(snippet.get_text(" ", strip=True))
            if not _looks_like_review_excerpt(review_text) or review_text in seen_review_texts:
                continue
            rating_node = result.select_one('[aria-label*="yıldız"], [aria-label*="stars"]')
            rating = _parse_review_rating(rating_node.get("aria-label")) if rating_node else None
            reviews.append({"text": review_text[:1000], "rating": rating})
            seen_review_texts.add(review_text)

    faq_selectors = (
        '[class*="faq"] h2, [class*="faq"] h3, [class*="faq"] summary, '
        '[class*="question"], details > summary'
    )
    for question_node in soup.select(faq_selectors):
        question = re.sub(r"\s+", " ", question_node.get_text(" ", strip=True)).strip()
        if not question or len(question) > 300 or "?" not in question:
            continue
        answer_node = question_node.find_next_sibling()
        if answer_node is None:
            parent = question_node.parent
            answer_node = parent.find(["p", "div"]) if parent else None
        answer = re.sub(r"\s+", " ", answer_node.get_text(" ", strip=True)).strip() if answer_node else ""
        if answer and answer != question:
            faq_entry = {"question": question[:300], "answer": answer[:1000]}
            if faq_entry not in faqs:
                faqs.append(faq_entry)

    if not image_url:
        image_selectors = (
            '[itemtype*="Product"] img, [data-testid*="product-card"] img, '
            '[class*="product-card"] img, [class*="productCard"] img, [class*="product-item"] img'
        )
        for image in soup.select(image_selectors):
            image_path = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-original")
                or image.get("data-lazy-src")
            )
            if image_path and not str(image_path).startswith("data:"):
                image_url = urljoin(source_url, str(image_path))
                break

    if not image_url and title:
        for image in soup.find_all("img"):
            alt = str(image.get("alt", "")).strip()
            image_path = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-original")
                or image.get("data-lazy-src")
            )
            if image_path and alt and title.lower() in alt.lower() and not str(image_path).startswith("data:"):
                image_url = urljoin(source_url, str(image_path))
                break

    if not image_url:
        image_url = meta_image_url

    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    if not product_offers:
        for price in _extract_currency_prices(text)[:12]:
            product_offers.append(
                {
                    "name": title or urlparse(source_url).hostname or "Ürün",
                    "price": price,
                    "currency": "TRY",
                    "stock_status": _stock_status(text),
                    "url": source_url,
                }
            )
    return {
        "url": source_url,
        "title": title[:300],
        "text": text[:SOURCE_LIMIT],
        "image_url": image_url,
        "offers": product_offers,
        "reviews": reviews[:100],
        "faqs": faqs[:30],
    }


def _wiro_headers() -> Dict[str, str]:
    key = os.getenv("WIRO_API_KEY", "").strip()
    headers = {"x-api-key": key, "Content-Type": "application/json"}
    secret = os.getenv("WIRO_API_SECRET", "").strip()
    if _configured("WIRO_API_SECRET"):
        nonce = str(int(time.time()))
        signature = hmac.new(key.encode(), (secret + nonce).encode(), hashlib.sha256).hexdigest()
        headers.update({"x-nonce": nonce, "x-signature": signature})
    return headers


def _wiro_post(
    path: str,
    payload: Dict[str, Any],
    timeout_seconds: float = REQUEST_TIMEOUT,
) -> Dict[str, Any]:
    try:
        response = requests.post(
            f"{WIRO_BASE_URL}/{path.lstrip('/')}",
            headers=_wiro_headers(),
            json=payload,
            timeout=timeout_seconds,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Wiro bağlantısı başarısız: {exc}") from exc
    if not response.ok:
        raise HTTPException(status_code=502, detail=f"Wiro HTTP {response.status_code}.")
    try:
        result = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Wiro geçerli JSON döndürmedi.") from exc
    if result.get("result") is False:
        raise HTTPException(status_code=502, detail="Wiro isteği başarısız oldu.")
    return result


def _find_text_model() -> Dict[str, str]:
    return {
        "owner": WIRO_TEXT_MODEL[0],
        "slug": WIRO_TEXT_MODEL[1],
        "input_name": "prompt",
    }


def _extract_model_text(value: Any) -> Optional[str]:
    if isinstance(value, str):
        text = value.strip()
        return text if text.startswith("{") or text.startswith("```") or "{" in text else None
    if isinstance(value, dict):
        for key in ("text", "content", "output", "result", "generated_text"):
            found = _extract_model_text(value.get(key))
            if found:
                return found
        file_url = value.get("url") or value.get("fileurl") or value.get("download_url")
        if isinstance(file_url, str):
            parsed = urlparse(file_url)
            host = (parsed.hostname or "").lower()
            if parsed.scheme == "https" and (host == "wiro.ai" or host.endswith(".wiro.ai")):
                try:
                    with requests.get(file_url, timeout=20, stream=True) as response:
                        response.raise_for_status()
                        content = bytearray()
                        for chunk in response.iter_content(chunk_size=16_384):
                            content.extend(chunk)
                            if len(content) > 200_000:
                                raise HTTPException(status_code=502, detail="Wiro metin çıktısı çok büyük.")
                        text = content.decode(response.encoding or "utf-8", errors="replace").strip()
                        if text.startswith("{") or text.startswith("```") or "{" in text:
                            return text
                except requests.RequestException as exc:
                    raise HTTPException(status_code=502, detail=f"Wiro çıktısı indirilemedi: {exc}") from exc
        for item in value.values():
            found = _extract_model_text(item)
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _extract_model_text(item)
            if found:
                return found
    return None


def _parse_wiro_json(text: str) -> Dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for start, character in enumerate(cleaned):
        if character != "{":
            continue
        try:
            parsed, _ = decoder.raw_decode(cleaned[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise HTTPException(status_code=502, detail="Wiro geçerli yapılandırılmış JSON döndürmedi.")


def _run_wiro_prompt(
    prompt: str,
    model: Dict[str, str],
    deadline: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    if deadline is None:
        deadline = time.monotonic() + WIRO_POLL_TIMEOUT_SECONDS
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    run = _wiro_post(
        f"Run/{model['owner']}/{model['slug']}",
        {
            model["input_name"]: prompt,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        },
        timeout_seconds=max(0.2, min(REQUEST_TIMEOUT, remaining)),
    )
    task_token = run.get("socketaccesstoken")
    if not task_token:
        raise HTTPException(status_code=502, detail="Wiro görev belirteci döndürmedi.")
    last_status = "bilinmiyor"
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        task_response = _wiro_post(
            "Task/Detail",
            {"tasktoken": task_token},
            timeout_seconds=max(0.2, min(5.0, remaining)),
        )
        tasks = task_response.get("tasklist") or []
        if not isinstance(tasks, list):
            raise HTTPException(status_code=502, detail="Wiro görev durumu yanıtı geçersiz.")
        task = tasks[0] if tasks else {}
        task_status = str(task.get("status") or "") if isinstance(task, dict) else ""
        last_status = re.sub(r"[^a-zA-Z0-9_-]", "", task_status)[:40] or "unknown"
        if task_status in {"task_postprocess_end", "task_output"}:
            output = _extract_model_text(task.get("outputs") or task)
            if not output:
                raise HTTPException(status_code=502, detail="Wiro metin çıktısı bulunamadı.")
            return _parse_wiro_json(output)
        if task_status in {"task_cancel", "task_error"}:
            raise HTTPException(status_code=502, detail=f"Wiro görevi başarısız: {task_status}")
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(2.0, remaining))
    logger.warning("Wiro text task timed out (last_status=%s)", last_status)
    return None


def _select_search_source(
    product_name: str,
    product_page: Dict[str, Any],
    model: Dict[str, str],
    deadline: Optional[float] = None,
) -> Optional[Dict[str, str]]:
    prompt = (
        "Choose a live Turkish shopping search source for this product. Prefer Turkish sellers "
        "and prices in TRY/TL. Choose exactly google_shopping "
        "or bing_shopping and return JSON only: "
        '{"source":"google_shopping|bing_shopping","query":"concise product query"}. '
        f"Requested product: {product_name}. Page title: {product_page['title']}. "
        f"Sanitized page text: {product_page['text'][:2500]}"
    )
    selection = _run_wiro_prompt(prompt, model, deadline)
    if selection is None:
        return None
    source_kind = selection.get("source")
    query = selection.get("query")
    if source_kind not in {"google_shopping", "bing_shopping"} or not isinstance(query, str) or not query.strip():
        raise HTTPException(status_code=502, detail="Wiro kaynak seçimi geçersiz.")
    query = _localized_search_query(query.strip()[:160])
    if source_kind == "google_shopping":
        search_url = f"https://www.google.com/search?tbm=shop&gl=tr&hl=tr&q={quote_plus(query)}"
        label = "Google Alışveriş"
    else:
        search_url = f"https://www.bing.com/shop?q={quote_plus(query)}"
        label = "Bing Alışveriş"
    return {"label": label, "url": search_url, "query": query}


def _run_wiro_analysis(
    requested_product_name: str,
    product_page: Dict[str, Any],
    search_page: Dict[str, Any],
    sources: List[Dict[str, str]],
    model: Dict[str, str],
    deadline: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    allowed_urls = [source["url"] for source in sources]
    prompt = (
        "Create a truthful Turkish B2B growth-cockpit analysis from these two live, sanitized "
        "source pages. Never invent prices, stock, reviews, customer claims, or citations. Never "
        "include reviewer names, usernames, profiles, or other identifying information. "
        "Output one JSON object with: roi_savings_try (number or null; use null unless unit cost and "
        "sales volume are explicitly present in source data), commercial_recommendation (string), "
        "market_card {min_price,avg_price,max_price,current_price,position_label,competitors}; "
        "competitors are {name,price,currency,stock_status,url}. customer_voice {praised,complaints,"
        "faqs}; praised items are {text,source_urls}, complaints are {text,preventive_action,source_urls}, "
        "faqs are {question,answer,source_urls}. Return up to three real entries per group. "
        "listing_copy {seo_title,short_description,top_faq_question,top_faq_answer,ad_hook}. "
        "scenarios is an array of evidence-based {title,description,estimated_monthly_delta_try,"
        "source_urls}; use null for estimates unsupported by explicit inputs. "
        f"Use only citation URLs from this list: {allowed_urls}. "
        f"Requested product name: {requested_product_name}. "
        f"Live page data: {json.dumps([product_page, search_page], ensure_ascii=False)}"
    )
    return _run_wiro_prompt(prompt, model, deadline)


def _local_search_source(product_name: str) -> Dict[str, str]:
    query = _localized_search_query(product_name.strip()[:160] or "ürün fiyatı")
    return {
        "label": "Google Alışveriş (yerel kaynak seçimi)",
        "url": f"https://www.google.com/search?tbm=shop&gl=tr&hl=tr&q={quote_plus(query)}",
        "query": query,
    }


def _localized_search_query(product_name: str) -> str:
    if re.search(r"\b(?:TL|TRY|Türkiye)\b", product_name, flags=re.IGNORECASE):
        return product_name[:180]
    return f"{product_name} fiyat TL Türkiye"[:180]


def _alternate_search_source(product_name: str, excluded_urls: set) -> Dict[str, str]:
    query = _localized_search_query(product_name.strip()[:160] or "ürün fiyatı")
    candidates = [
        {
            "label": "Bing Alışveriş",
            "url": f"https://www.bing.com/shop?q={quote_plus(query)}",
            "query": query,
        },
        {
            "label": "Google Ürün Araması",
            "url": f"https://www.google.com/search?gl=tr&hl=tr&q={quote_plus(query)}",
            "query": query,
        },
        {
            "label": "Amazon Türkiye araması",
            "url": f"https://www.amazon.com.tr/s?k={quote_plus(query)}",
            "query": query,
        },
    ]
    return next((candidate for candidate in candidates if candidate["url"] not in excluded_urls), candidates[0])


def _scrape_page(target_url: str, token: str) -> Dict[str, Any]:
    page = _extract_page(_scrapedo_get(target_url, token), target_url)
    if not _page_has_usable_data(page):
        raise HTTPException(status_code=502, detail="Scrape.do kullanılabilir sayfa verisi döndürmedi.")
    return page


def _run_local_analysis(
    product_name: str,
    product_page: Dict[str, Any],
    search_page: Dict[str, Any],
    sources: List[Dict[str, str]],
    fallback_reason: str,
) -> Dict[str, Any]:
    source_by_url = {source["url"]: source for source in sources}
    review_pages = [
        page
        for page in search_page.get("review_pages", [])
        if isinstance(page, dict)
    ]
    evidence_pages = [product_page, search_page, *review_pages]
    offers = [
        (page, offer)
        for page in (product_page, search_page)
        for offer in page.get("offers", [])
        if isinstance(offer, dict)
        and _is_try_offer(offer)
        and _parse_market_price(offer.get("price")) is not None
    ]
    competitors: List[Dict[str, Any]] = []
    seen_offers = set()
    for page, offer in offers:
        offer_url = str(offer.get("url") or page["url"])
        price = _parse_market_price(offer.get("price"))
        key = (offer_url, price)
        if key in seen_offers:
            continue
        seen_offers.add(key)
        competitors.append(
            {
                "name": str(offer.get("name") or source_by_url.get(offer_url, {}).get("label") or "Ürün kaynağı"),
                "price": price,
                "currency": str(offer.get("currency") or "TRY"),
                "stock_status": str(offer.get("stock_status") or "Bilinmiyor"),
                "url": offer_url,
            }
        )

    product_prices = [
        _parse_market_price(offer.get("price"))
        for offer in product_page.get("offers", [])
        if isinstance(offer, dict)
        and _is_try_offer(offer)
        and _parse_market_price(offer.get("price")) is not None
    ]
    current_price = product_prices[0] if product_prices else None
    verified_prices = [item["price"] for item in competitors if item["price"] is not None]
    average_price = sum(verified_prices) / len(verified_prices) if verified_prices else None
    if current_price is None or average_price is None:
        position_label = "Yeterli doğrulanmış fiyat verisi yok"
    elif current_price < average_price * 0.98:
        position_label = "Piyasa ortalamasının altında"
    elif current_price > average_price * 1.02:
        position_label = "Piyasa ortalamasının üzerinde"
    else:
        position_label = "Piyasa ortalamasına yakın"

    praised: List[Dict[str, Any]] = []
    complaints: List[Dict[str, Any]] = []
    seen_reviews = set()
    for page in evidence_pages:
        source_url = page["url"]
        for review in page.get("reviews", []):
            if not isinstance(review, dict):
                continue
            text = re.sub(r"\s+", " ", str(review.get("text") or "")).strip()
            if not text or text in seen_reviews:
                continue
            seen_reviews.add(text)
            rating = _parse_market_price(review.get("rating"))
            sentiment = _review_sentiment(review)
            if sentiment == "praised":
                praised.append({"text": text[:280], "rating": rating, "source_urls": [source_url]})
            elif sentiment == "complaints":
                complaints.append(
                    {
                        "text": text[:280],
                        "rating": rating,
                        "preventive_action": "Ürün sayfasında bu geri bildirime yanıt veren kullanım ve özellik bilgisini netleştirin.",
                        "source_urls": [source_url],
                    }
                )

    faqs: List[Dict[str, Any]] = []
    seen_questions = set()
    for page in evidence_pages:
        for faq in page.get("faqs", []):
            if not isinstance(faq, dict):
                continue
            question = str(faq.get("question") or "").strip()
            answer = str(faq.get("answer") or "").strip()
            if question and answer and question.lower() not in seen_questions:
                seen_questions.add(question.lower())
                faqs.append(
                    {
                        "question": question[:300],
                        "answer": answer[:1000],
                        "source_urls": [page["url"]],
                    }
                )

    raw_description = re.sub(r"\s+", " ", str(product_page.get("text") or "")).strip()
    description_sentences = re.split(r"(?<=[.!?])\s+", raw_description)
    short_description = " ".join(sentence for sentence in description_sentences[:2] if sentence)[:360]
    if not short_description:
        short_description = "Ürün özellikleri ve güncel bilgileri kaynak sayfasından doğrulayın."

    evidence_urls = list(dict.fromkeys(page["url"] for page in evidence_pages if page.get("url")))
    scenarios = [
        {
            "title": "Fiyat görünümü",
            "description": (
                f"Canlı kaynaklarda doğrulanan fiyatlar {min(verified_prices):.2f}–{max(verified_prices):.2f} TRY aralığında."
                if verified_prices
                else "Bu çalıştırmada doğrulanmış TRY fiyatı bulunamadı; fiyat tahmini yapılmadı."
            ),
            "estimated_monthly_delta_try": None,
            "source_urls": evidence_urls,
        },
        {
            "title": "Müşteri sinyali",
            "description": (
                f"{len(praised) + len(complaints)} kişisel veri içermeyen yorum sinyali sınıflandırıldı."
                if praised or complaints
                else "Kaynaklarda sınıflandırılabilir yorum bulunamadı; müşteri görüşü üretilmedi."
            ),
            "estimated_monthly_delta_try": None,
            "source_urls": evidence_urls,
        },
        {
            "title": "Yatırım getirisi",
            "description": "Birim maliyet ve satış hacmi kaynaklarda bulunmadığı için ROI hesaplanmadı.",
            "estimated_monthly_delta_try": None,
            "source_urls": evidence_urls,
        },
    ]
    return {
        "roi_savings_try": None,
        "commercial_recommendation": (
            f"{fallback_reason} Bu kit yerel yedek motorla oluşturuldu. "
            "Yalnızca sayfalardan doğrulanabilen sinyaller kullanıldı; ROI için birim maliyet ve satış hacmi gerekir."
        ),
        "scenarios": scenarios,
        "market_card": {
            "min_price": min(verified_prices) if verified_prices else None,
            "avg_price": average_price,
            "max_price": max(verified_prices) if verified_prices else None,
            "current_price": current_price,
            "position_label": position_label,
            "competitors": competitors[:12],
        },
        "customer_voice": {
            "praised": praised[:3],
            "complaints": complaints[:3],
            "faqs": faqs[:3],
        },
        "listing_copy": {
            "seo_title": product_name[:60],
            "short_description": short_description,
            "top_faq_question": faqs[0]["question"] if faqs else "Kaynaklarda doğrulanmış sık sorulan soru yok.",
            "top_faq_answer": faqs[0]["answer"] if faqs else "Bu analizde kaynaklardan doğrulanmış bir SSS yanıtı bulunamadı.",
            "ad_hook": f"{product_name}: doğrulanmış ürün bilgilerini şimdi inceleyin.",
        },
    }


def _fal_auth_check() -> None:
    url = f"https://queue.fal.run/{VIDEO_MODEL}/requests/connection-check/status"
    try:
        response = requests.get(
            url,
            headers={"Authorization": f"Key {os.getenv('FAL_KEY', '').strip()}"},
            timeout=15,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"fal.ai bağlantısı başarısız: {exc}") from exc
    if response.status_code in {401, 403}:
        raise RuntimeError(f"fal.ai kimlik doğrulaması başarısız (HTTP {response.status_code}).")
    if response.status_code >= 500:
        raise RuntimeError(f"fal.ai servisi HTTP {response.status_code} döndürdü.")


def _as_price(value: Any) -> Optional[float]:
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price >= 0 else None


def _perform_live_analysis(payload: AnalyzeRequest) -> AnalysisResponse:
    required_keys = ("SCRAPEDO_TOKEN", "FAL_KEY")
    if not all(_configured(key) for key in required_keys):
        raise HTTPException(status_code=503, detail="backend/.env içinde Scrape.do ve fal.ai anahtarlarını yapılandırın.")

    product_url = str(payload.url)
    _validate_public_url(product_url)
    parsed_product_url = urlparse(product_url)
    path_name = re.sub(r"[-_]+", " ", parsed_product_url.path.rstrip("/").split("/")[-1])
    provided_name = (payload.product_name or "").strip()[:200]
    requested_name = provided_name or path_name or parsed_product_url.hostname or "Ürün"
    token = os.environ["SCRAPEDO_TOKEN"].strip()
    input_page_error: Optional[str] = None
    used_product_search = False
    try:
        product_page = _scrape_page(product_url, token)
        product_source = {"label": "Ürün sayfası", "url": product_url}
        product_name = provided_name or product_page["title"] or requested_name
    except HTTPException as exc:
        input_page_error = str(exc.detail)
        logger.warning("Product page scrape failed; falling back to product search (reason=%s)", input_page_error)
        product_search_source = _local_search_source(requested_name)
        try:
            product_page = _scrape_page(product_search_source["url"], token)
        except HTTPException as search_exc:
            raise HTTPException(
                status_code=502,
                detail=(
                    "Ürün sayfası ve ürün adına göre arama verisi alınamadı. "
                    f"Ürün sayfası: {input_page_error}; arama: {search_exc.detail}"
                ),
            ) from search_exc
        product_source = {
            "label": "Ürün araması (Google Alışveriş)",
            "url": product_search_source["url"],
        }
        product_name = requested_name
        used_product_search = True

    product_name = product_name.strip()[:300] or requested_name
    model = _find_text_model()
    local_fallback = False
    fallback_reason = ""
    selection = None
    wiro_deadline = None
    if _configured("WIRO_API_KEY"):
        wiro_deadline = time.monotonic() + WIRO_POLL_TIMEOUT_SECONDS
        try:
            selection = _select_search_source(product_name, product_page, model, wiro_deadline)
        except HTTPException as exc:
            logger.warning("Wiro source selection unavailable (reason=%s)", exc.detail)
    if selection is None:
        fallback_reason = "Wiro kaynak seçimi tamamlanmadı."
        selection = _local_search_source(product_name)

    used_source_urls = {product_source["url"]}
    if selection["url"] in used_source_urls:
        selection = _alternate_search_source(product_name, used_source_urls)

    search_page: Optional[Dict[str, Any]] = None
    search_source: Optional[Dict[str, str]] = None
    search_candidates = [selection]
    excluded_search_urls = used_source_urls | {selection["url"]}
    for _ in range(3):
        candidate = _alternate_search_source(product_name, excluded_search_urls)
        if candidate["url"] in excluded_search_urls:
            break
        search_candidates.append(candidate)
        excluded_search_urls.add(candidate["url"])

    search_errors: List[str] = []
    for candidate in search_candidates:
        try:
            candidate_page = _scrape_page(candidate["url"], token)
        except HTTPException as exc:
            search_errors.append(str(exc.detail))
            logger.warning(
                "Marketplace search scrape failed (source=%s, reason=%s)",
                candidate["label"],
                exc.detail,
            )
            continue
        search_page = candidate_page
        search_source = {"label": candidate["label"], "url": candidate["url"]}
        break

    if search_page is None or search_source is None:
        search_page = {
            "url": "",
            "title": "",
            "text": "",
            "image_url": "",
            "offers": [],
            "reviews": [],
            "faqs": [],
        }
        local_fallback = True
        fallback_reason = (
            "İkinci canlı pazar kaynağına erişilemedi; yalnızca erişilebilen kaynaklar kullanıldı. "
            + (search_errors[-1] if search_errors else "")
        ).strip()

    image_url = product_page.get("image_url") or search_page.get("image_url")
    if not image_url:
        detail = "Ürün sayfasında veya canlı arama sonuçlarında kullanılabilir ürün görseli bulunamadı."
        if input_page_error:
            detail = f"{input_page_error} {detail}"
        raise HTTPException(status_code=422, detail=detail)
    image_parts = urlparse(image_url)
    if image_parts.scheme not in {"http", "https"} or not image_parts.hostname:
        raise HTTPException(status_code=422, detail="Ürün görseli geçerli bir HTTP/HTTPS adresi değil.")

    review_pages: List[Dict[str, Any]] = []
    initial_reviews = [
        review
        for page in (product_page, search_page)
        for review in page.get("reviews", [])
        if isinstance(review, dict)
    ]
    initial_signal_count = sum(_review_sentiment(review) is not None for review in initial_reviews)
    if initial_signal_count < 3:
        review_source = _review_search_source(product_name)
        if review_source["url"] not in {product_source["url"], selection["url"]}:
            try:
                review_page = _scrape_page(review_source["url"], token)
            except HTTPException as exc:
                logger.warning("Review search unavailable (reason=%s)", exc.detail)
            else:
                if review_page.get("reviews"):
                    review_pages.append(
                        {
                            "url": review_page["url"],
                            "title": review_source["label"],
                            "text": "",
                            "offers": [],
                            "reviews": review_page["reviews"],
                            "faqs": [],
                        }
                    )

    live_sources = [product_source]
    if search_source and search_source["url"] not in {source["url"] for source in live_sources}:
        live_sources.append(search_source)
    for review_page in review_pages:
        if review_page["url"] not in {source["url"] for source in live_sources}:
            live_sources.append(
                {"label": "Kullanıcı yorumu araması (Google)", "url": review_page["url"]}
            )
    product_data = {
        "label": product_source["label"],
        "url": product_page["url"],
        "title": product_name,
        "text": product_page["text"],
        "offers": product_page["offers"],
        "reviews": product_page["reviews"],
        "faqs": product_page["faqs"],
    }
    search_data = {
        "label": search_source["label"] if search_source else "Ek pazar kaynağı bulunamadı",
        "url": search_page["url"] or product_page["url"],
        "query": selection["query"],
        "title": search_page["title"],
        "text": search_page["text"],
        "offers": search_page["offers"],
        "reviews": search_page["reviews"],
        "faqs": search_page["faqs"],
        "review_pages": review_pages,
    }
    if used_product_search and search_source and search_source["url"] == product_page["url"]:
        search_data = {
            **product_data,
            "label": search_source["label"],
            "query": selection["query"],
            "review_pages": review_pages,
        }

    if not _configured("WIRO_API_KEY"):
        local_fallback = True
        fallback_reason = "WIRO_API_KEY yapılandırılmamış."
    raw: Optional[Dict[str, Any]] = None
    if not local_fallback and search_source:
        try:
            raw = _run_wiro_analysis(
                product_name,
                product_data,
                search_data,
                live_sources,
                model,
                deadline=wiro_deadline,
            )
        except HTTPException as exc:
            logger.warning("Wiro analysis unavailable (reason=%s)", exc.detail)
            fallback_reason = str(exc.detail)
    if raw is None:
        local_fallback = True
        if not fallback_reason:
            fallback_reason = "Wiro analizi 45 saniyede tamamlanmadı."
        raw = _run_local_analysis(product_name, product_data, search_data, live_sources, fallback_reason)

    try:
        market = MarketCard.model_validate(raw["market_card"])
        voice = CustomerVoice.model_validate(raw["customer_voice"])
        listing = ListingCopy.model_validate(raw["listing_copy"])
        scenarios = [
            AnalysisScenario.model_validate(item)
            for item in raw.get("scenarios", [])
            if isinstance(item, dict)
        ]
    except (KeyError, ValueError, TypeError) as exc:
        logger.warning("Wiro analysis schema invalid; using local source-derived analysis (error=%s)", exc)
        local_fallback = True
        fallback_reason = "Wiro yapılandırılmış yanıtı şemaya uymadı."
        raw = _run_local_analysis(product_name, product_data, search_data, live_sources, fallback_reason)
        market = MarketCard.model_validate(raw["market_card"])
        voice = CustomerVoice.model_validate(raw["customer_voice"])
        listing = ListingCopy.model_validate(raw["listing_copy"])
        scenarios = [AnalysisScenario.model_validate(item) for item in raw["scenarios"]]
    if not scenarios:
        fallback_scenarios = _run_local_analysis(
            product_name,
            product_data,
            search_data,
            live_sources,
            fallback_reason or "Kaynak verilerine göre",
        )
        scenarios = [AnalysisScenario.model_validate(item) for item in fallback_scenarios["scenarios"]]

    allowed_urls = {source["url"] for source in live_sources}
    verified_offers: List[Competitor] = []
    seen_verified_offers = set()
    for page in (product_data, search_data):
        if page["url"] not in allowed_urls:
            continue
        for offer in page.get("offers", []):
            if not isinstance(offer, dict) or not _is_try_offer(offer):
                continue
            price = _parse_market_price(offer.get("price"))
            if price is None:
                continue
            offer_key = (page["url"], price)
            if offer_key in seen_verified_offers:
                continue
            seen_verified_offers.add(offer_key)
            verified_offers.append(
                Competitor(
                    name=str(offer.get("name") or page.get("title") or product_name),
                    price=price,
                    currency="TRY",
                    stock_status=_stock_status(str(offer.get("stock_status") or "")),
                    url=page["url"],
                )
            )
    market.competitors = verified_offers[:12]
    for item in voice.praised + voice.complaints + voice.faqs:
        item.source_urls = [url for url in item.source_urls if url in allowed_urls]
    for scenario in scenarios:
        scenario.source_urls = [url for url in scenario.source_urls if url in allowed_urls]

    primary_price = next(
        (
            _parse_market_price(offer.get("price"))
            for offer in product_page["offers"]
            if isinstance(offer, dict)
            and _is_try_offer(offer)
            and _parse_market_price(offer.get("price")) is not None
        ),
        None,
    )
    market.current_price = primary_price
    verified_prices = sorted(
        {
            value
            for value in [
                *(item.price for item in market.competitors),
            ]
            if value is not None and math.isfinite(value) and value >= 0
        }
    )
    if verified_prices:
        market.min_price = min(verified_prices)
        market.avg_price = sum(verified_prices) / len(verified_prices)
        market.max_price = max(verified_prices)
    else:
        market.min_price = None
        market.avg_price = None
        market.max_price = None
    if market.current_price is None or market.avg_price is None:
        market.position_label = "Yeterli doğrulanmış fiyat verisi yok"
    elif market.current_price < market.avg_price * 0.98:
        market.position_label = "Piyasa ortalamasının altında"
    elif market.current_price > market.avg_price * 1.02:
        market.position_label = "Piyasa ortalamasının üzerinde"
    else:
        market.position_label = "Piyasa ortalamasına yakın"

    lifestyle_prompt = (
        "Create a photorealistic 6-second-campaign key visual as a still lifestyle scene. "
        "Preserve the exact product geometry, proportions, materials, color, branding and details "
        "from the input image; only change the environment. "
        f"Customer insight: {voice.praised[0].text if voice.praised else 'Show the product in a natural daily use setting.'}"
    )
    os.environ["FAL_KEY"] = os.environ["FAL_KEY"].strip()
    try:
        image_result = fal_client.subscribe(
            IMAGE_MODEL,
            arguments={"image_url": image_url, "prompt": lifestyle_prompt},
            with_logs=False,
        )
        generated_images = image_result.get("images", []) if isinstance(image_result, dict) else []
        lifestyle_url = str(generated_images[0].get("url", "")) if generated_images else ""
        if not lifestyle_url:
            raise HTTPException(status_code=502, detail="fal.ai kullanım sahnesi görseli üretmedi.")
        video_prompt = (
            "A premium six-second product showcase. Use subtle cinematic camera movement and "
            "realistic lighting. Keep the product exactly unchanged; do not alter its shape, color, "
            "material, label or branding."
        )
        video_handle = fal_client.submit(
            VIDEO_MODEL,
            arguments={"image_url": lifestyle_url, "prompt": video_prompt},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"fal.ai medya görevi başlatılamadı: {exc}") from exc

    video_job_id = str(uuid.uuid4())
    with _jobs_lock:
        _video_jobs[video_job_id] = {
            "model": VIDEO_MODEL,
            "request_id": video_handle.request_id,
            "product_url": product_url,
            "product_title": product_name,
            "error_detail": None,
            "status": "processing",
        }

    roi_savings = _parse_market_price(raw.get("roi_savings_try"))
    if local_fallback or roi_savings == 0:
        roi_savings = None
    recommendation = str(raw.get("commercial_recommendation") or "").strip()
    if not recommendation:
        recommendation = "ROI ve ticari etkiyi hesaplamak için doğrulanmış maliyet ve satış hacmi verisi gerekir."
    response_sources = [Source(**source) for source in live_sources]
    if input_page_error:
        response_sources.append(
            Source(label="Girilen ürün URL'si (erişilemedi)", url=product_url, kind="unavailable")
        )
    if local_fallback:
        response_sources.append(
            Source(
                label="Yerel yedek analiz motoru",
                url=product_source["url"],
                kind="fallback",
            )
        )
    return AnalysisResponse(
        product_title=product_name,
        original_image_url=image_url,
        roi_savings_try=roi_savings,
        commercial_recommendation=recommendation,
        market_card=market,
        customer_voice=voice,
        listing_copy=listing,
        scenarios=scenarios,
        media=Media(
            lifestyle_image_url=lifestyle_url,
            video_url=None,
            video_job_id=video_job_id,
            video_status="processing",
            error_detail=None,
        ),
        sources=response_sources,
    )


def _read_cache() -> Dict[str, Any]:
    if not CACHE_FILE.exists():
        return {"version": 1, "analyses": {}}
    try:
        content = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Yerel analiz önbelleği okunamadı.") from exc
    if not isinstance(content, dict) or not isinstance(content.get("analyses"), dict):
        raise HTTPException(status_code=500, detail="Yerel analiz önbelleği biçimi geçersiz.")
    return content


def _write_cache(content: Dict[str, Any]) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_FILE.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, CACHE_FILE)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Analiz önbelleğe kaydedilemedi.") from exc


def _save_analysis_cache(product_url: str, response: AnalysisResponse) -> None:
    video_job_id = response.media.video_job_id
    with _jobs_lock:
        video_job = dict(_video_jobs.get(video_job_id, {})) if video_job_id else {}
    with _cache_lock:
        cache = _read_cache()
        cache["analyses"][product_url] = {
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "analysis": response.model_dump(mode="json"),
        }
        if video_job_id and video_job:
            cache.setdefault("video_jobs", {})[video_job_id] = video_job
        _write_cache(cache)


def _load_cached_analysis(product_url: str) -> Optional[AnalysisResponse]:
    with _cache_lock:
        cache = _read_cache()
        entry = cache["analyses"].get(product_url)
    if not isinstance(entry, dict) or not isinstance(entry.get("analysis"), dict):
        return None
    cached = dict(entry["analysis"])
    cached["sources"] = list(cached.get("sources", [])) + [
        {"label": "Başarılı önceki analiz (önbellek)", "url": product_url, "kind": "cache"}
    ]
    media = dict(cached.get("media", {}))
    if not media.get("video_url"):
        video_job_id = media.get("video_job_id")
        persisted_job = cache.get("video_jobs", {}).get(video_job_id) if video_job_id else None
        if isinstance(persisted_job, dict):
            media["video_status"] = persisted_job.get("status", media.get("video_status", "processing"))
        else:
            media["video_job_id"] = None
            media["video_status"] = "failed"
    cached["media"] = media
    try:
        return AnalysisResponse.model_validate(cached)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Önbellekteki analiz biçimi geçersiz.") from exc


def _update_cached_video(
    product_url: str,
    video_url: Optional[str],
    video_status: str,
    error_detail: Optional[str] = None,
    video_job_id: Optional[str] = None,
) -> None:
    with _cache_lock:
        cache = _read_cache()
        entry = cache["analyses"].get(product_url)
        if not entry or not isinstance(entry.get("analysis"), dict):
            return
        entry["analysis"]["media"]["video_url"] = video_url
        entry["analysis"]["media"]["video_status"] = video_status
        entry["analysis"]["media"]["error_detail"] = error_detail
        if video_job_id:
            persisted_job = cache.setdefault("video_jobs", {}).get(video_job_id)
            if isinstance(persisted_job, dict):
                persisted_job["status"] = video_status
                persisted_job["error_detail"] = error_detail
        _write_cache(cache)


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/api/test-connections")
def test_connections() -> Dict[str, Dict[str, Any]]:
    results: Dict[str, Dict[str, Any]] = {}
    if not _configured("SCRAPEDO_TOKEN"):
        results["scrape_do"] = {"ok": False, "message": "SCRAPEDO_TOKEN yapılandırılmamış."}
    else:
        try:
            _scrapedo_get("https://httpbin.org/ip", os.environ["SCRAPEDO_TOKEN"].strip())
            results["scrape_do"] = {"ok": True, "message": "Scrape.do canlı isteği başarılı."}
        except HTTPException as exc:
            results["scrape_do"] = {"ok": False, "message": str(exc.detail)}

    if not _configured("WIRO_API_KEY"):
        results["wiro"] = {"ok": False, "message": "WIRO_API_KEY yapılandırılmamış."}
    else:
        try:
            _wiro_post(
                "Tool/List",
                {"start": "0", "limit": "1", "hideworkflows": True, "summary": True},
            )
            results["wiro"] = {"ok": True, "message": "Wiro Tool/List isteği başarılı."}
        except HTTPException as exc:
            results["wiro"] = {"ok": False, "message": str(exc.detail)}

    if not _configured("FAL_KEY"):
        results["fal_ai"] = {"ok": False, "message": "FAL_KEY yapılandırılmamış."}
    else:
        try:
            _fal_auth_check()
            results["fal_ai"] = {"ok": True, "message": "fal.ai kimlik doğrulaması başarılı."}
        except RuntimeError as exc:
            results["fal_ai"] = {"ok": False, "message": str(exc)}
    return results


@app.post("/api/analyze", response_model=AnalysisResponse)
def analyze(payload: AnalyzeRequest) -> AnalysisResponse:
    product_url = str(payload.url)
    _validate_public_url(product_url)
    try:
        response = _perform_live_analysis(payload)
        _save_analysis_cache(product_url, response)
        return response
    except HTTPException:
        cached = _load_cached_analysis(product_url)
        if cached is not None:
            return cached
        raise
    except Exception as exc:
        reference = uuid.uuid4().hex[:8]
        app_frame = next(
            (
                frame
                for frame in reversed(traceback.extract_tb(exc.__traceback__))
                if Path(frame.filename).resolve() == Path(__file__).resolve()
            ),
            None,
        )
        logger.error(
            "Unexpected live analysis failure (reference=%s, error_type=%s, location=%s:%s)",
            reference,
            type(exc).__name__,
            app_frame.name if app_frame else "unknown",
            app_frame.lineno if app_frame else "unknown",
        )
        cached = _load_cached_analysis(product_url)
        if cached is not None:
            return cached
        raise HTTPException(
            status_code=502,
            detail=f"Canlı analiz beklenmeyen bir hatayla durdu. Destek referansı: {reference}.",
        ) from exc


def _video_url_from_result(result: Any) -> Optional[str]:
    video = result.get("video") if isinstance(result, dict) else None
    if isinstance(video, dict):
        return str(video.get("url") or "") or None
    return str(video) if isinstance(video, str) else None


def _safe_fal_error_detail(value: Any) -> str:
    detail = str(value or "").strip()
    fal_key = os.getenv("FAL_KEY", "").strip()
    if fal_key:
        detail = detail.replace(fal_key, "[REDACTED]")
    detail = re.sub(r"(?i)(authorization|api[-_ ]?key)\s*[:=]\s*\S+", r"\1=[REDACTED]", detail)
    return detail[:600] or "fal.ai ayrıntılı hata mesajı döndürmedi."


def _fal_status_error(current: Any) -> Optional[str]:
    if isinstance(current, dict):
        for key in ("error", "detail", "message"):
            if current.get(key):
                return _safe_fal_error_detail(current[key])
        logs = current.get("logs")
    else:
        for key in ("error", "detail", "message"):
            value = getattr(current, key, None)
            if value:
                return _safe_fal_error_detail(value)
        logs = getattr(current, "logs", None)
    if isinstance(logs, list):
        messages = []
        for entry in logs:
            message = entry.get("message") if isinstance(entry, dict) else getattr(entry, "message", None)
            if message:
                messages.append(str(message))
        if messages:
            return _safe_fal_error_detail(" | ".join(messages[-3:]))
    return None


def _fal_status_name(current: Any) -> str:
    if isinstance(current, dict):
        return str(current.get("status") or "").upper()
    if isinstance(current, fal_client.Queued):
        return "IN_QUEUE"
    if isinstance(current, fal_client.InProgress):
        return "IN_PROGRESS"
    if isinstance(current, fal_client.Completed):
        return "FAILED" if current.error else "COMPLETED"
    return str(getattr(current, "status", "") or "").upper()


@app.get("/api/video-status/{video_job_id}")
def video_status(video_job_id: str) -> Dict[str, Any]:
    with _jobs_lock:
        job = _video_jobs.get(video_job_id)
    if not job:
        with _cache_lock:
            cached_job = _read_cache().get("video_jobs", {}).get(video_job_id)
        if isinstance(cached_job, dict):
            job = dict(cached_job)
            with _jobs_lock:
                _video_jobs[video_job_id] = job
    if not job:
        return {
            "video_job_id": video_job_id,
            "status": "failed",
            "video_url": None,
            "error_detail": "Bu backend sürecinde video işi bulunamadı; sunucu yeniden başlamış olabilir.",
        }
    try:
        current = fal_client.status(job["model"], job["request_id"], with_logs=True)
        fal_status = _fal_status_name(current)
        video_url = None
        if fal_status == "COMPLETED":
            video_url = _video_url_from_result(fal_client.result(job["model"], job["request_id"]))
            if not video_url:
                raise RuntimeError("Completed video task returned no URL.")
    except Exception as exc:
        error_detail = _safe_fal_error_detail(exc)
        logger.warning(
            "fal.ai video status poll failed (job_id=%s, error_type=%s, detail=%s)",
            video_job_id,
            type(exc).__name__,
            error_detail,
        )
        job["error_detail"] = error_detail
        job["status"] = "failed"
        _update_cached_video(job["product_url"], None, "failed", error_detail, video_job_id)
        return {
            "video_job_id": video_job_id,
            "status": "failed",
            "video_url": None,
            "error_detail": error_detail,
        }
    if fal_status == "COMPLETED":
        job["error_detail"] = None
        job["status"] = "completed"
        _update_cached_video(job["product_url"], video_url, "completed", video_job_id=video_job_id)
        return {
            "video_job_id": video_job_id,
            "status": "completed",
            "video_url": video_url,
            "error_detail": None,
        }
    if fal_status in {"IN_QUEUE", "IN_PROGRESS", "QUEUED"}:
        job["status"] = "processing"
        return {
            "video_job_id": video_job_id,
            "status": "processing",
            "video_url": None,
            "error_detail": None,
        }
    error_detail = _fal_status_error(current) or f"fal.ai video status: {fal_status or 'unknown'}"
    job["error_detail"] = error_detail
    job["status"] = "failed"
    _update_cached_video(job["product_url"], None, "failed", error_detail, video_job_id)
    return {
        "video_job_id": video_job_id,
        "status": "failed",
        "video_url": None,
        "error_detail": error_detail,
    }
