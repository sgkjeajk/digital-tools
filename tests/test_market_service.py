import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stock-monitor" / "alerts"))

import market_service
from alert_engine import evaluate


class ValidateConfigTests(unittest.TestCase):
    def test_preserves_complete_saved_metadata_without_lookup(self):
        original_lookup = market_service.lookup
        try:
            def fail_lookup(ticker):
                raise AssertionError("lookup should not run for complete saved metadata")

            market_service.lookup = fail_lookup
            result = market_service.validate(
                {
                    "version": 1,
                    "refreshIntervalMinutes": 15,
                    "instruments": [
                        {
                            "ticker": "SHEL",
                            "enabled": True,
                            "name": "Shell plc",
                            "region": "NYSE",
                            "type": "Stock",
                            "metadata_source": "Yahoo Finance quote webpage",
                        }
                    ],
                }
            )
        finally:
            market_service.lookup = original_lookup

        self.assertEqual(result["instruments"][0]["ticker"], "SHEL")
        self.assertEqual(result["instruments"][0]["name"], "Shell plc")
        self.assertEqual(result["instruments"][0]["type"], "Stock")
        self.assertEqual(result["priceChecker"]["cycles"], 30)
        self.assertEqual(result["priceChecker"]["intervalMinutes"], 8)
        self.assertTrue(result["priceChecker"]["categories"]["Fund"])

    def test_ticker_only_entry_still_uses_lookup(self):
        calls = []
        original_lookup = market_service.lookup
        try:
            def fake_lookup(ticker):
                calls.append(ticker)
                return {
                    "ticker": ticker,
                    "name": "Apple Inc.",
                    "region": "United States",
                    "type": "Stock",
                    "metadata_source": "Test directory",
                }

            market_service.lookup = fake_lookup
            result = market_service.validate(
                {
                    "version": 1,
                    "tickers": [{"ticker": "aapl", "enabled": False}],
                }
            )
        finally:
            market_service.lookup = original_lookup

        self.assertEqual(calls, ["AAPL"])
        self.assertEqual(result["instruments"][0]["ticker"], "AAPL")
        self.assertFalse(result["instruments"][0]["enabled"])

    def test_accepts_custom_price_checker_settings(self):
        result = market_service.validate(
            {
                "version": 1,
                "refreshIntervalMinutes": 15,
                "priceChecker": {
                    "enabled": True,
                    "intervalMinutes": 10,
                    "cycles": 12,
                    "categories": {"ETF": True, "Stock": True, "Fund": False},
                },
                "instruments": [
                    {
                        "ticker": "0P00009VED.SI",
                        "enabled": True,
                        "name": "Franklin Income A(Mdis)SGD-H1",
                        "region": "Singapore",
                        "type": "Fund",
                        "metadata_source": "Yahoo Finance fund page",
                    }
                ],
            }
        )

        self.assertEqual(result["priceChecker"]["intervalMinutes"], 10)
        self.assertEqual(result["priceChecker"]["cycles"], 12)
        self.assertFalse(result["priceChecker"]["categories"]["Fund"])

    def test_accepts_more_than_400_tickers_and_unbounded_checker_settings(self):
        entries = [
            {
                "ticker": f"TEST{i:03d}",
                "enabled": True,
                "name": f"Test Instrument {i}",
                "region": "Test Market",
                "type": "Stock",
                "metadata_source": "Test fixture",
            }
            for i in range(401)
        ]
        result = market_service.validate({"version": 1, "instruments": entries, "priceChecker": {"cycles": 31, "maxActiveCheckers": 11}})
        self.assertEqual(len(result["instruments"]), 401)
        self.assertEqual(result["priceChecker"]["cycles"], 31)
        self.assertEqual(result["priceChecker"]["maxActiveCheckers"], 11)

class QuoteChartTests(unittest.TestCase):
    def test_rejects_chart_baseline_without_verified_daily_close(self):
        original_fetch = market_service.fetch
        original_now = market_service.dt.datetime

        class FixedDateTime(market_service.dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 11, 15, 20, tzinfo=tz)

        try:
            def fake_fetch(url):
                self.assertIn("0P0000Z32L.SI", url)
                return """
                {
                  "chart": {
                    "result": [{
                      "meta": {
                        "currency": "SGD",
                        "symbol": "0P0000Z32L.SI",
                        "regularMarketPrice": 7.5065,
                        "chartPreviousClose": 7.5107,
                        "regularMarketTime": 1791536400
                      }
                    }]
                  }
                }
                """

            market_service.fetch = fake_fetch
            market_service.dt.datetime = FixedDateTime
            with self.assertRaisesRegex(ValueError, "Previous session close unavailable"):
                market_service.quote_chart("0P0000Z32L.SI")
        finally:
            market_service.fetch = original_fetch
            market_service.dt.datetime = original_now


class ExtendedQuoteTests(unittest.TestCase):
    def test_pre_market_quote_is_selected_and_labeled(self):
        original_page_quote = market_service.page_quote
        try:
            market_service.page_quote = lambda ticker: {
                'symbol': ticker, 'marketState': 'PRE', 'currency': 'USD',
                'regularMarketPrice': {'raw': 100},
                'regularMarketPreviousClose': {'raw': 98},
                'regularMarketTime': {'raw': 1700000000},
                'preMarketPrice': {'raw': 101.5},
                'preMarketTime': {'raw': 1700003600},
                'preMarketChangePercent': {'raw': 3.5714286},
            }
            result = market_service.quote_webpage('TEST')
        finally:
            market_service.page_quote = original_page_quote
        self.assertEqual(result['current_price'], 101.5)
        self.assertEqual(result['price_session'], 'PRE_MARKET')
        self.assertAlmostEqual(result['current_pct_change'], 3.5714286)

    def test_post_market_quote_is_selected_and_labeled(self):
        original_page_quote = market_service.page_quote
        try:
            market_service.page_quote = lambda ticker: {
                'symbol': ticker, 'marketState': 'POST', 'currency': 'USD',
                'regularMarketPrice': {'raw': 100},
                'regularMarketPreviousClose': {'raw': 98},
                'regularMarketTime': {'raw': 1700000000},
                'postMarketPrice': {'raw': 99.25},
                'postMarketTime': {'raw': 1700003600},
                'postMarketChangePercent': {'raw': 1.2755102},
            }
            result = market_service.quote_webpage('TEST')
        finally:
            market_service.page_quote = original_page_quote
        self.assertEqual(result['current_price'], 99.25)
        self.assertEqual(result['price_session'], 'POST_MARKET')
        self.assertAlmostEqual(result['current_pct_change'], 1.2755102)



    def test_closed_state_uses_newer_post_market_webpage_quote(self):
        original_page_quote = market_service.page_quote
        try:
            market_service.page_quote = lambda ticker: {
                'symbol': ticker, 'marketState': 'CLOSED', 'currency': 'USD',
                'regularMarketPrice': {'raw': 632.60},
                'regularMarketPreviousClose': {'raw': 653.69},
                'regularMarketTime': {'raw': 1700000000},
                'postMarketPrice': {'raw': 627.28},
                'postMarketTime': {'raw': 1700003600},
                'postMarketChangePercent': {'raw': -0.84},
            }
            result = market_service.quote_webpage('QQQ')
        finally:
            market_service.page_quote = original_page_quote
        self.assertEqual(result['current_price'], 627.28)
        self.assertEqual(result['price_session'], 'POST_MARKET')
        self.assertAlmostEqual(result['current_pct_change'], -0.84)
        self.assertAlmostEqual(market_service.percentage(result['current_price'], 762.86), -17.77, places=2)

    def test_chart_fallback_uses_newer_post_market_quote_when_closed(self):
        import json
        original_fetch = market_service.fetch
        try:
            def fake_fetch(url):
                return json.dumps({'chart': {'result': [{
                    'meta': {
                        'symbol': 'QQQ', 'currency': 'USD',
                        'regularMarketPrice': 632.60,
                        'regularMarketTime': 1700000000,
                        'postMarketPrice': 627.28,
                        'postMarketTime': 1700003600,
                        'postMarketChangePercent': -0.84,
                        'previousClose': 653.69,
                        'marketState': 'CLOSED',
                    },
                    'timestamp': [], 'indicators': {'quote': [{'close': []}]}
                }]}})
            market_service.fetch = fake_fetch
            result = market_service.quote_chart('QQQ')
        finally:
            market_service.fetch = original_fetch
        self.assertEqual(result['current_price'], 627.28)
        self.assertEqual(result['price_session'], 'POST_MARKET')
        self.assertAlmostEqual(result['current_pct_change'], -0.84)

    def test_persisted_drawdown_uses_selected_after_hours_price(self):
        original_quote = market_service.quote
        original_previous = market_service.previous_day_change
        try:
            market_service.quote = lambda ticker: {
                'current_price': 627.28, 'prev_close': 653.69,
                'current_pct_change': -0.84, 'price_as_of': '2026-12-11T03:11:10+00:00',
                'price_session': 'POST_MARKET', 'source': 'Yahoo Finance post-market quote',
                'price_retrieved_at': '2026-12-11T03:12:00Z', 'currency': 'USD',
            }
            market_service.previous_day_change = lambda ticker, price_as_of: {}
            result = market_service.retrieve(
                {'ticker': 'QQQ', 'name': 'Invesco QQQ Trust', 'region': 'United States', 'type': 'ETF'},
                {'ath': 762.86, 'ath_error': None},
            )
        finally:
            market_service.quote = original_quote
            market_service.previous_day_change = original_previous
        self.assertEqual(result['current_price'], 627.28)
        self.assertAlmostEqual(result['drawdown_pct'], -17.77, places=2)
        alert = evaluate(
            {'ticker': 'QQQ', 'enabled': 'Y', 'threshold_pct': -17.5},
            {'ticker': 'QQQ', 'current_price': result['current_price'], 'ath': result['ath']},
        )
        self.assertAlmostEqual(alert['observed_pct'], result['drawdown_pct'], places=10)
        self.assertTrue(alert['send'])


if __name__ == "__main__":
    unittest.main()
