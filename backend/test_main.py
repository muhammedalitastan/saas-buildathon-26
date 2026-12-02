import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fal_client
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.main import (
    AnalysisResponse,
    AnalyzeRequest,
    Media,
    MarketCard,
    CustomerVoice,
    ListingCopy,
    Source,
    _extract_page,
    _alternate_search_source,
    _find_text_model,
    _local_search_source,
    _perform_live_analysis,
    _review_search_source,
    _run_wiro_prompt,
    _save_analysis_cache,
    _scrapedo_get,
    WIRO_POLL_TIMEOUT_SECONDS,
    app,
)


def demo_analysis():
    return AnalysisResponse(
        product_title="Demo product",
        original_image_url="https://shop.example/item.jpg",
        roi_savings_try=0,
        commercial_recommendation="Demo",
        market_card=MarketCard(position_label="Demo"),
        customer_voice=CustomerVoice(),
        listing_copy=ListingCopy(
            seo_title="Demo",
            short_description="Demo",
            top_faq_question="Demo?",
            top_faq_answer="Demo",
            ad_hook="Demo",
        ),
        media=Media(
            lifestyle_image_url="https://fal.media/demo.jpg",
            video_status="processing",
        ),
        sources=[Source(label="Product", url="https://shop.example/item")],
    )


class PageExtractionTests(unittest.TestCase):
    def test_extracts_product_fields_without_review_identity(self):
        html = """
        <html>
          <head>
            <title>Demo item</title>
            <meta property="og:image" content="/images/item.jpg">
            <script type="application/ld+json">
              {"@type":"Product","name":"Demo item","offers":{"price":"129.90",
               "priceCurrency":"TRY","availability":"https://schema.org/InStock"},
               "review":{"author":{"name":"Aylin Yilmaz"}}}
            </script>
          </head>
          <body>
            <div class="review-author">
              <span class="avatar"><img alt="Aylin Yilmaz"></span>
              <strong>Aylin Yilmaz</strong>
            </div>
            <p class="review-text">Very sturdy and easy to use.</p>
            <script>const profile = "Aylin Yilmaz";</script>
          </body>
        </html>
        """

        page = _extract_page(html, "https://shop.example/products/demo")

        self.assertEqual(page["image_url"], "https://shop.example/images/item.jpg")
        self.assertEqual(page["offers"][0]["price"], 129.9)
        self.assertNotIn("Aylin", page["text"])
        self.assertIn("Very sturdy and easy to use.", page["text"])

    def test_extracts_try_prices_stock_reviews_and_faqs_from_page_text(self):
        html = """
        <html>
          <head><title>Demo product</title><meta property="og:image" content="/demo.jpg"></head>
          <body>
            <section class="product-card">
              <h2>Demo product</h2><p>₺2.499,90</p><p>Stokta</p>
            </section>
            <section class="review-content">Very durable and useful every day.</section>
            <section class="faq"><h3>How should I clean it?</h3><p>Wash by hand with warm water.</p></section>
          </body>
        </html>
        """

        page = _extract_page(html, "https://shop.example/products/demo")

        self.assertEqual(page["offers"][0]["price"], 2499.9)
        self.assertEqual(page["offers"][0]["stock_status"], "Stokta")
        self.assertEqual(page["reviews"][0]["text"], "Very durable and useful every day.")
        self.assertEqual(page["faqs"][0]["question"], "How should I clean it?")

    def test_extracts_amazon_review_body_and_rating_without_author_data(self):
        html = """
        <html><body>
          <div data-hook="review">
            <span class="a-profile-name">Private Reviewer</span>
            <i data-hook="review-star-rating"><span>4.0 out of 5 stars</span></i>
            <span data-hook="review-body"><span>Durable and keeps drinks hot all day.</span></span>
          </div>
        </body></html>
        """

        page = _extract_page(html, "https://www.amazon.com.tr/product-reviews/demo")

        self.assertEqual(
            page["reviews"],
            [{"text": "Durable and keeps drinks hot all day.", "rating": 4.0}],
        )
        self.assertNotIn("Private Reviewer", page["text"])

    def test_extracts_review_text_from_google_search_snippets(self):
        html = """
        <html><body>
          <div class="MjjYud">
            <a href="https://reviews.example/item"><h3>Stanley user experiences</h3></a>
            <div class="VwiC3b">Bende de aynısı var, gayet memnun kullanıyorum ve temizliği kolay.</div>
          </div>
          <div class="MjjYud"><div class="VwiC3b">Bu sayfada bilgi yok.</div></div>
        </body></html>
        """
        source = _review_search_source("Stanley Classic Termos 1.0 L")["url"]

        page = _extract_page(html, source)

        self.assertEqual(len(page["reviews"]), 1)
        self.assertIn("gayet memnun kullanıyorum", page["reviews"][0]["text"])


class ScrapeDoTests(unittest.TestCase):
    def test_all_scrape_requests_use_render_super_and_turkey_geo(self):
        response = SimpleNamespace(ok=True, text="<html><body>Rendered content</body></html>")
        with patch("backend.main.requests.get", return_value=response) as get:
            _scrapedo_get("https://shop.example/item", "test-token")

        params = get.call_args.kwargs["params"]
        self.assertEqual(params["render"], "true")
        self.assertEqual(params["super"], "true")
        self.assertEqual(params["geoCode"], "tr")


class WiroModelTests(unittest.TestCase):
    def test_wiro_polling_window_is_45_seconds(self):
        self.assertEqual(WIRO_POLL_TIMEOUT_SECONDS, 45)

    def test_uses_the_pinned_qwen_25_7b_model(self):
        self.assertEqual(
            _find_text_model(),
            {"owner": "qwen", "slug": "qwen2-5-7b-instruct", "input_name": "prompt"},
        )

    def test_returns_json_when_wiro_task_finishes(self):
        for status in ("task_postprocess_end", "task_output"):
            with self.subTest(status=status), patch(
                "backend.main._wiro_post",
                side_effect=[
                    {"socketaccesstoken": "task-token"},
                    {"tasklist": [{"status": status, "outputs": '{"result":"ok"}'}]},
                ],
            ):
                result = _run_wiro_prompt(
                    "prompt",
                    {"owner": "wiro", "slug": "model", "input_name": "prompt"},
                )

            self.assertEqual(result, {"result": "ok"})

    def test_requests_json_mode_and_parses_wrapped_json(self):
        with patch(
            "backend.main._wiro_post",
            side_effect=[
                {"socketaccesstoken": "task-token"},
                {"tasklist": [{"status": "task_output", "outputs": 'Result:\n```json\n{"result":"ok"}\n```'}]},
            ],
        ) as wiro_post:
            result = _run_wiro_prompt(
                "prompt",
                {"owner": "qwen", "slug": "qwen2-5-7b-instruct", "input_name": "prompt"},
            )

        self.assertEqual(result, {"result": "ok"})
        self.assertEqual(
            wiro_post.call_args_list[0].args[1]["response_format"],
            {"type": "json_object"},
        )

    def test_wiro_polling_returns_none_at_the_shared_deadline(self):
        with patch(
            "backend.main._wiro_post",
            side_effect=[
                {"socketaccesstoken": "task-token"},
                {"tasklist": [{"status": "task_assign"}]},
            ],
        ) as wiro_post, patch(
            "backend.main.time.monotonic",
            side_effect=[100, 101, 101, 126],
        ):
            result = _run_wiro_prompt(
                "prompt",
                {"owner": "qwen", "slug": "qwen2-5-7b-instruct", "input_name": "prompt"},
                deadline=125,
            )

        self.assertIsNone(result)
        self.assertEqual(wiro_post.call_count, 2)


class AnalysisFallbackTests(unittest.TestCase):
    def test_wiro_source_timeout_uses_local_insights_and_still_starts_fal_jobs(self):
        product_page = {
            "url": "https://shop.example/products/demo",
            "title": "Demo product",
            "image_url": "https://shop.example/demo.jpg",
            "text": "Strong, durable product for daily use.",
            "offers": [
                {
                    "name": "Demo product",
                    "price": "120",
                    "currency": "TRY",
                    "stock_status": "InStock",
                    "url": "https://shop.example/products/demo",
                }
            ],
            "reviews": [
                {"text": "The package arrived with the product as expected.", "rating": 3},
                {"text": "The quantity is what I ordered for the cat.", "rating": 3},
                {"text": "The product label matches the item description.", "rating": 3},
            ],
            "faqs": [],
        }
        search_page = {
            "url": _local_search_source("Demo product")["url"],
            "title": "Demo product offers",
            "text": "",
            "offers": [
                {
                    "name": "Marketplace offer",
                    "price": "140",
                    "currency": "TRY",
                    "stock_status": "InStock",
                    "url": "https://www.google.com/search?tbm=shop&q=Demo+product",
                }
            ],
            "reviews": [],
            "faqs": [],
        }
        review_source = _review_search_source("Demo product")
        review_page = {
            "url": review_source["url"],
            "title": "Demo product user reviews",
            "text": "Customer review excerpts for Demo product.",
            "offers": [],
            "reviews": [
                {"text": "Very sturdy and reliable for everyday use.", "rating": 5},
                {"text": "The lid leaks and this is a serious problem.", "rating": 1},
            ],
            "faqs": [],
        }
        with patch.dict("backend.main.os.environ", {"SCRAPEDO_TOKEN": "test", "FAL_KEY": "test"}), patch(
            "backend.main._configured", return_value=True
        ), patch("backend.main._validate_public_url"), patch(
            "backend.main._scrapedo_get", side_effect=["product-html", "search-html", "review-html"]
        ), patch(
            "backend.main._extract_page", side_effect=[product_page, search_page, review_page]
        ), patch(
            "backend.main._select_search_source", return_value=None
        ), patch(
            "backend.main._run_wiro_analysis", return_value=None
        ) as wiro_analysis, patch(
            "backend.main.fal_client.subscribe",
            return_value={"images": [{"url": "https://fal.media/lifestyle.jpg"}]},
        ) as fal_image, patch(
            "backend.main.fal_client.submit",
            return_value=SimpleNamespace(request_id="video-request"),
        ) as fal_video, patch("backend.main._video_jobs", {}):
            result = _perform_live_analysis(
                AnalyzeRequest(url="https://shop.example/products/demo", product_name="Demo product")
            )

        self.assertEqual(result.market_card.min_price, 120)
        self.assertEqual(result.market_card.max_price, 140)
        self.assertEqual(result.customer_voice.praised[0].rating, 5)
        self.assertTrue(result.customer_voice.complaints)
        self.assertIn(
            review_source["url"],
            result.customer_voice.complaints[0].source_urls,
        )
        self.assertTrue(any(source.url == review_source["url"] for source in result.sources))
        self.assertIsNone(result.roi_savings_try)
        self.assertTrue(result.scenarios)
        self.assertTrue(any(source.kind == "fallback" for source in result.sources))
        self.assertEqual(result.media.lifestyle_image_url, "https://fal.media/lifestyle.jpg")
        self.assertIsNotNone(result.media.video_job_id)
        wiro_analysis.assert_called_once()
        fal_image.assert_called_once()
        fal_video.assert_called_once()

    def test_primary_502_falls_back_to_live_search_pages(self):
        product_search_url = _local_search_source("Demo")["url"]
        competitor_search_url = _alternate_search_source("Demo", {product_search_url})["url"]
        product_page = {
            "url": product_search_url,
            "title": "Demo product search",
            "image_url": "https://shop.example/demo.jpg",
            "text": "Demo product ₺1.299,90 Stokta",
            "offers": [{"name": "Demo product", "price": "1.299,90", "currency": "TRY", "stock_status": "Stokta", "url": product_search_url}],
            "reviews": [{"text": "Very sturdy and practical.", "rating": 5}],
            "faqs": [{"question": "Is it washable?", "answer": "Yes, hand wash it."}],
        }
        search_page = {
            "url": competitor_search_url,
            "title": "Demo competitor offers",
            "image_url": "",
            "text": "Demo product ₺1.199,00 Stokta yok",
            "offers": [{"name": "Competitor", "price": "1.199,00", "currency": "TRY", "stock_status": "Stokta yok", "url": competitor_search_url}],
            "reviews": [],
            "faqs": [],
        }

        def scrape(target_url, _token):
            if target_url == "https://shop.example/products/demo":
                raise HTTPException(status_code=502, detail="Scrape.do HTTP 502.")
            return target_url

        def extract(html, _source_url):
            return product_page if html == product_search_url else search_page

        with patch.dict("backend.main.os.environ", {"SCRAPEDO_TOKEN": "test", "FAL_KEY": "test"}), patch(
            "backend.main._configured", return_value=True
        ), patch("backend.main._validate_public_url"), patch(
            "backend.main._scrapedo_get", side_effect=scrape
        ), patch(
            "backend.main._extract_page", side_effect=extract
        ), patch(
            "backend.main._select_search_source", return_value=None
        ), patch(
            "backend.main._run_wiro_analysis", return_value=None
        ) as wiro_analysis, patch(
            "backend.main.fal_client.subscribe",
            return_value={"images": [{"url": "https://fal.media/lifestyle.jpg"}]},
        ), patch(
            "backend.main.fal_client.submit",
            return_value=SimpleNamespace(request_id="video-request"),
        ), patch("backend.main._video_jobs", {}):
            result = _perform_live_analysis(
                AnalyzeRequest(url="https://shop.example/products/demo", product_name="Demo")
            )

        self.assertEqual(result.market_card.min_price, 1199)
        self.assertEqual(result.market_card.max_price, 1299.9)
        self.assertEqual(result.original_image_url, "https://shop.example/demo.jpg")
        self.assertTrue(any(source.kind == "unavailable" for source in result.sources))
        self.assertEqual(
            {source.url for source in result.sources if source.kind == "live"},
            {product_search_url, competitor_search_url},
        )
        wiro_analysis.assert_called_once()


class EndpointTests(unittest.TestCase):
    def test_health_has_stable_contract(self):
        response = TestClient(app, client=("203.0.113.51", 12345)).get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    @patch("backend.main._configured", return_value=False)
    def test_connection_test_reports_boolean_status_for_each_sponsor(self, _configured):
        response = TestClient(app, client=("203.0.113.52", 12345)).post("/api/test-connections")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.json()),
            {"scrape_do", "wiro", "fal_ai"},
        )
        self.assertTrue(all(result["ok"] is False for result in response.json().values()))

    @patch("backend.main._load_cached_analysis", return_value=None)
    @patch("backend.main._perform_live_analysis", side_effect=HTTPException(status_code=502, detail="scraper unavailable"))
    def test_live_error_is_returned_when_no_product_cache_exists(self, _live, _cache):
        response = TestClient(app, client=("203.0.113.53", 12345)).post(
            "/api/analyze",
            json={"url": "https://shop.example/products/demo", "product_name": "Demo"},
        )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["detail"], "scraper unavailable")

    @patch("backend.main._load_cached_analysis", return_value=demo_analysis())
    @patch("backend.main._perform_live_analysis", side_effect=HTTPException(status_code=502, detail="scraper unavailable"))
    def test_live_error_uses_matching_cached_product_analysis(self, _live, _cache):
        response = TestClient(app, client=("203.0.113.54", 12345)).post(
            "/api/analyze",
            json={"url": "https://shop.example/products/demo", "product_name": "Demo"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["product_title"], "Demo product")

    @patch("backend.main._load_cached_analysis", return_value=None)
    @patch("backend.main._perform_live_analysis", side_effect=RuntimeError("sensitive provider detail"))
    def test_unexpected_analysis_error_returns_support_reference(self, _live, _cache):
        response = TestClient(app, client=("203.0.113.58", 12345)).post(
            "/api/analyze",
            json={"url": "https://shop.example/products/demo", "product_name": "Demo"},
        )

        self.assertEqual(response.status_code, 502)
        self.assertIn("Destek referansı:", response.json()["detail"])
        self.assertNotIn("sensitive provider detail", response.text)

    @patch("backend.main._save_analysis_cache")
    @patch("backend.main._perform_live_analysis", return_value=demo_analysis())
    def test_live_analysis_returns_frontend_growth_cockpit_contract(self, _live, _save):
        response = TestClient(app, client=("203.0.113.56", 12345)).post(
            "/api/analyze",
            json={"url": "https://shop.example/products/demo", "product_name": "Demo"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(
            {
                "product_title",
                "original_image_url",
                "roi_savings_try",
                "commercial_recommendation",
                "market_card",
                "customer_voice",
                "listing_copy",
                "scenarios",
                "media",
                "sources",
            }.issubset(payload)
        )
        self.assertTrue(
            {
                "min_price",
                "avg_price",
                "max_price",
                "current_price",
                "position_label",
                "competitors",
            }.issubset(payload["market_card"])
        )
        self.assertTrue({"praised", "complaints", "faqs"}.issubset(payload["customer_voice"]))
        self.assertTrue(
            {
                "seo_title",
                "short_description",
                "top_faq_question",
                "top_faq_answer",
                "ad_hook",
            }.issubset(payload["listing_copy"])
        )
        self.assertTrue(
            {
                "lifestyle_image_url",
                "video_url",
                "video_job_id",
                "video_status",
            }.issubset(payload["media"])
        )

    @patch("backend.main._update_cached_video")
    @patch("backend.main.fal_client.status", return_value=fal_client.InProgress(logs=[]))
    @patch(
        "backend.main._video_jobs",
        {"demo-job": {"model": "demo/model", "request_id": "request-1", "product_url": "https://shop.example/item"}},
    )
    def test_video_status_reports_processing(self, _fal_status, _cache_update):
        response = TestClient(app, client=("203.0.113.57", 12345)).get("/api/video-status/demo-job")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"video_job_id": "demo-job", "status": "processing", "video_url": None, "error_detail": None},
        )

    @patch("backend.main._update_cached_video")
    @patch("backend.main.fal_client.status", return_value=SimpleNamespace(status="FAILED", logs=[{"message": "model input was rejected"}]))
    @patch(
        "backend.main._video_jobs",
        {"failed-job": {"model": "demo/model", "request_id": "request-2", "product_url": "https://shop.example/item"}},
    )
    def test_video_status_includes_provider_failure_detail(self, _fal_status, _cache_update):
        response = TestClient(app, client=("203.0.113.59", 12345)).get("/api/video-status/failed-job")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "failed")
        self.assertIn("model input was rejected", response.json()["error_detail"])


class RateLimitTests(unittest.TestCase):
    def test_health_and_video_status_are_exempt_from_rate_limit(self):
        client = TestClient(app, client=("203.0.113.55", 12345))

        health_responses = [client.get("/api/health") for _ in range(20)]
        video_responses = [client.get("/api/video-status/no-such-job") for _ in range(20)]

        self.assertTrue(all(response.status_code == 200 for response in health_responses))
        self.assertTrue(all(response.status_code == 200 for response in video_responses))

    @patch("backend.main._save_analysis_cache")
    @patch("backend.main._perform_live_analysis", return_value=demo_analysis())
    def test_analyze_is_limited_to_15_requests_per_minute(self, _live, _save):
        client = TestClient(app, client=("203.0.113.60", 12345))

        responses = [
            client.post(
                "/api/analyze",
                json={"url": "https://shop.example/products/demo", "product_name": "Demo"},
            )
            for _ in range(16)
        ]

        self.assertTrue(all(response.status_code == 200 for response in responses[:15]))
        self.assertEqual(responses[15].status_code, 429)
        self.assertEqual(responses[15].headers["retry-after"], "60")


class AnalysisCacheTests(unittest.TestCase):
    def test_successful_analysis_is_persisted_to_cache_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "demo_cache.json"
            with patch("backend.main.CACHE_FILE", cache_path):
                _save_analysis_cache("https://shop.example/products/demo", demo_analysis())

            content = json.loads(cache_path.read_text(encoding="utf-8"))

        entry = content["analyses"]["https://shop.example/products/demo"]
        self.assertEqual(entry["analysis"]["product_title"], "Demo product")
        self.assertIn("saved_at", entry)

    def test_video_job_survives_backend_restart_for_status_polling(self):
        product_url = "https://shop.example/products/demo"
        video_job = {
            "model": "demo/model",
            "request_id": "fal-request",
            "product_url": product_url,
            "product_title": "Demo product",
            "error_detail": None,
            "status": "processing",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "demo_cache.json"
            response = demo_analysis()
            response.media.video_job_id = "demo-job"
            with patch("backend.main.CACHE_FILE", cache_path), patch(
                "backend.main._video_jobs", {"demo-job": video_job.copy()}
            ):
                _save_analysis_cache(product_url, response)

            with patch("backend.main.CACHE_FILE", cache_path), patch(
                "backend.main._video_jobs", {}
            ), patch(
                "backend.main.fal_client.status", return_value=fal_client.InProgress(logs=[])
            ) as fal_status, patch("backend.main._update_cached_video"):
                result = TestClient(app, client=("203.0.113.61", 12345)).get(
                    "/api/video-status/demo-job"
                )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["status"], "processing")
        fal_status.assert_called_once_with("demo/model", "fal-request", with_logs=True)


if __name__ == "__main__":
    unittest.main()
