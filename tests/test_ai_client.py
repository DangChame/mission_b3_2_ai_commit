"""API 키 처리와 모델별 temperature 판단. 실제 호출은 하지 않는다."""

import os
import unittest

from aicommit import ai_client
from aicommit.errors import MissingApiKey


class TestApiKey(unittest.TestCase):
    def setUp(self):
        self.saved = {name: os.environ.get(name) for name in ai_client.API_KEY_ENVS}
        for name in ai_client.API_KEY_ENVS:
            os.environ.pop(name, None)

    def tearDown(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_missing_raises(self):
        with self.assertRaises(MissingApiKey) as box:
            ai_client.find_api_key()
        self.assertIn("환경변수", str(box.exception))

    def test_blank_counts_as_missing(self):
        os.environ["ANTHROPIC_API_KEY"] = "   "
        with self.assertRaises(MissingApiKey):
            ai_client.find_api_key()

    def test_found(self):
        os.environ["ANTHROPIC_API_KEY"] = "test-key"
        self.assertEqual("test-key", ai_client.find_api_key())

    def test_fallback_env_name(self):
        os.environ["AI_API_KEY"] = "other-key"
        self.assertEqual("other-key", ai_client.find_api_key())

    def test_client_can_be_built_without_key(self):
        """키가 없어도 객체는 만들어진다. 실제로 부를 때 터진다."""
        client = ai_client.AiClient()
        self.assertEqual(0, client.call_count)


class TestTemperatureSupport(unittest.TestCase):
    def test_haiku_accepts(self):
        self.assertTrue(ai_client.model_accepts_temperature("claude-haiku-4-5"))

    def test_codyssey_haiku_accepts(self):
        self.assertTrue(ai_client.model_accepts_temperature("claude-haiku-4"))

    def test_codyssey_sonnet_rejects(self):
        self.assertFalse(ai_client.model_accepts_temperature("claude-sonnet-4"))

    def test_codyssey_opus_rejects(self):
        self.assertFalse(ai_client.model_accepts_temperature("claude-opus-4-7"))

    def test_opus_5_rejects(self):
        self.assertFalse(ai_client.model_accepts_temperature("claude-opus-5-5"))

    def test_sonnet_5_rejects(self):
        self.assertFalse(ai_client.model_accepts_temperature("claude-sonnet-5-5"))

    def test_default_model_accepts(self):
        self.assertTrue(ai_client.model_accepts_temperature(ai_client.DEFAULT_MODEL))


if __name__ == "__main__":
    unittest.main()


class TestBaseUrl(unittest.TestCase):
    """코디세이 발급 키처럼 다른 서버를 쓸 때의 주소 처리."""

    def setUp(self):
        self.saved = {n: os.environ.get(n) for n in ai_client.BASE_URL_ENVS}
        for n in ai_client.BASE_URL_ENVS:
            os.environ.pop(n, None)

    def tearDown(self):
        for n, v in self.saved.items():
            if v is None:
                os.environ.pop(n, None)
            else:
                os.environ[n] = v

    def test_none_by_default(self):
        self.assertIsNone(ai_client.find_base_url())
        self.assertIsNone(ai_client.AiClient().base_url)

    def test_from_env(self):
        os.environ["ANTHROPIC_BASE_URL"] = "https://example.test/v1"
        self.assertEqual("https://example.test/v1", ai_client.find_base_url())
        self.assertEqual("https://example.test/v1", ai_client.AiClient().base_url)

    def test_fallback_env_name(self):
        os.environ["AI_BASE_URL"] = "https://other.test"
        self.assertEqual("https://other.test", ai_client.find_base_url())

    def test_trailing_slash_stripped(self):
        os.environ["ANTHROPIC_BASE_URL"] = "https://example.test/v1/"
        self.assertEqual("https://example.test/v1", ai_client.find_base_url())

    def test_argument_wins_over_env(self):
        os.environ["ANTHROPIC_BASE_URL"] = "https://from-env.test"
        client = ai_client.AiClient(base_url="https://from-arg.test")
        self.assertEqual("https://from-arg.test", client.base_url)

    def test_blank_argument_falls_back_to_env(self):
        os.environ["ANTHROPIC_BASE_URL"] = "https://from-env.test"
        self.assertEqual("https://from-env.test", ai_client.AiClient(base_url="  ").base_url)


class TestTemperatureRange(unittest.TestCase):
    """게이트웨이가 0..1 로 강제하므로 보내기 전에 막는다."""

    def test_rejects_too_high(self):
        from aicommit.cli import main
        with self.assertRaises(SystemExit):
            main(["commit", "--temperature", "5.0"])

    def test_rejects_negative(self):
        from aicommit.cli import main
        with self.assertRaises(SystemExit):
            main(["commit", "--temperature", "-0.1"])
