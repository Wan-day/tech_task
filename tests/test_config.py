from desk.config import DEFAULT_SANDBOX_URL, load_settings


def test_defaults_without_key() -> None:
    settings = load_settings({})
    assert settings.sandbox_url == DEFAULT_SANDBOX_URL
    assert settings.api_key is None


def test_reads_key_and_trims_url() -> None:
    settings = load_settings({"GROUPON_API_KEY": "k", "SANDBOX_URL": "http://x/v1/"})
    assert settings.api_key == "k"
    assert settings.sandbox_url == "http://x/v1"
