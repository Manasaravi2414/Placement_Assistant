import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from placement_assistant.llm import LLMProviderConfig, get_provider


class LLMConfigTests(unittest.TestCase):
    def test_loads_provider_settings_from_local_env_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env_file = Path(temp_dir) / ".env"
            env_file.write_text(
                "LLM_PROVIDER=groq\nLLM_API_KEY=local-placeholder\nLLM_MODEL=test-model\n",
                encoding="utf-8",
            )
            config = LLMProviderConfig.load(env_file)

        self.assertEqual(config.provider, "groq")
        self.assertEqual(config.model, "test-model")

    def test_environment_overrides_file_and_no_adapter_is_silently_enabled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env_file = Path(temp_dir) / ".env"
            env_file.write_text("LLM_PROVIDER=groq\n", encoding="utf-8")
            with patch.dict("os.environ", {"LLM_PROVIDER": "disabled"}):
                config = LLMProviderConfig.load(env_file)

        self.assertEqual(config.provider, "disabled")
        self.assertEqual(get_provider(config).__class__.__name__, "DisabledLLMProvider")
        with self.assertRaisesRegex(RuntimeError, "No external calls were made"):
            get_provider(LLMProviderConfig(provider="openai"))


if __name__ == "__main__":
    unittest.main()
