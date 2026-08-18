import unittest
from voice_command_router import parse_transcript


class VoiceCommandRouterTests(unittest.TestCase):
    def test_multilingual_whitelist(self):
        self.assertEqual(parse_transcript("停止", "zh")["command_id"], "stop")
        self.assertEqual(parse_transcript("轉右", "yue")["command_id"], "turn_right")

    def test_mapping_commands_are_not_available(self):
        result = parse_transcript("start mapping", "en")
        self.assertFalse(result["ok"])
        self.assertNotIn("command_id", result)

    def test_unknown_never_becomes_action(self):
        result = parse_transcript("please do something creative")
        self.assertFalse(result["ok"])
        self.assertNotIn("command_id", result)

    def test_stop_does_not_require_confirmation(self):
        self.assertFalse(parse_transcript("急停")["requires_confirmation"])


if __name__ == "__main__":
    unittest.main()
