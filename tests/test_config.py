from decimal import Decimal
import unittest

from flare_uniswap_strategy.config import load_config


class ConfigTests(unittest.TestCase):
    def test_load_config_from_mapping(self) -> None:
        config = load_config(
            env={
                "SEPOLIA_PRIVATE_KEY": "0xabc",
                "FLARE_COSTON2_PRIVATE_KEY": "0xdef",
                "UNISWAP_API_KEY": "key",
                "PHASE0_TRADE_AMOUNT_ETH": "0.002",
                "MAX_ATTEMPTS": "5",
                "DEMO_TRADE_INTERVAL_BARS": "8",
                "DEMO_TRADE_SIZE_USDC": "2.5",
            },
            env_file="missing.env",
        )

        self.assertEqual(config.sepolia_private_key, "0xabc")
        self.assertEqual(config.flare_coston2_private_key, "0xdef")
        self.assertEqual(config.uniswap_api_key, "key")
        self.assertEqual(config.phase0_trade_amount_eth, Decimal("0.002"))
        self.assertEqual(config.max_attempts, 5)
        self.assertEqual(config.demo_trade_interval_bars, 8)
        self.assertEqual(config.demo_trade_size_usdc, Decimal("2.5"))

    def test_redacted_config_hides_secret_values(self) -> None:
        config = load_config(
            env={
                "SEPOLIA_PRIVATE_KEY": "0xabc",
                "UNISWAP_API_KEY": "key",
            },
            env_file="missing.env",
        )
        redacted = config.redacted_dict()
        self.assertTrue(redacted["sepolia_private_key_present"])
        self.assertTrue(redacted["uniswap_api_key_present"])
        self.assertIn("demo_trade_interval_bars", redacted)
        self.assertIn("demo_trade_size_usdc", redacted)
        self.assertNotIn("0xabc", str(redacted))
        self.assertNotIn("'uniswap_api_key':", str(redacted))


if __name__ == "__main__":
    unittest.main()
