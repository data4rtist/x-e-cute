import unittest

from flare_uniswap_strategy.models import ReceiptResult


class _MappingLike(dict):
    pass


class ModelSerializationTests(unittest.TestCase):
    def test_receipt_serialization_handles_mapping_like_objects(self) -> None:
        receipt = ReceiptResult(
            tx_hash="0xabc",
            success=True,
            raw_receipt={"nested": _MappingLike({"status": 1})},
        )
        payload = receipt.to_dict()
        self.assertEqual(payload["raw_receipt"]["nested"]["status"], 1)


if __name__ == "__main__":
    unittest.main()
