import unittest
from unittest.mock import patch

from autopilot.hardware_inventory import describe, candidate_indices, graphics_inventory


class HardwareInventoryTests(unittest.TestCase):
    def test_vram_not_truncated_at_4gb(self):
        item = describe(2, "  Radeon RX 9060 XT ", 0x1002, 0x1234,
                        16 * 1024**3, 8 * 1024**3)
        self.assertEqual(item["device_id"], 2)
        self.assertEqual(item["vendor"], "AMD")
        self.assertEqual(item["dedicated_video_memory_bytes"], 16 * 1024**3)
        self.assertEqual(item["name"], "Radeon RX 9060 XT")

    def test_adapter_indices_preserved(self):
        items = [describe(0, "Microsoft Basic Render Driver", 0x1414, 0x008c, 0, 0),
                 describe(2, "Intel", 0x8086, 1, 0, 4),
                 describe(5, "NVIDIA", 0x10de, 2, 8, 4)]
        self.assertEqual(candidate_indices({"status": "ok", "adapters": items}), [2, 5])
        self.assertEqual(candidate_indices({"status": "ok", "adapters": items}, [5, 5, 2]), [5, 2])
        self.assertEqual(candidate_indices({"status": "unavailable"}), [0, 1, 2, 3])

    def test_inventory_failure_nonfatal(self):
        with patch("autopilot.hardware_inventory.os.name", "nt"), patch(
                "autopilot.hardware_inventory._dxgi", side_effect=OSError("private path")):
            result = graphics_inventory()
        self.assertEqual(result, {"status": "unavailable", "error_type": "OSError", "adapters": []})

    def test_native_inventory_when_windows(self):
        import os
        if os.name != "nt":
            self.skipTest("Windows only")
        result = graphics_inventory()
        self.assertIn(result["status"], ("ok", "unavailable"))
        if result["status"] == "ok":
            for i, adapter in enumerate(result["adapters"]):
                self.assertEqual(adapter["device_id"], i)
                self.assertGreaterEqual(adapter["dedicated_video_memory_bytes"], 0)
