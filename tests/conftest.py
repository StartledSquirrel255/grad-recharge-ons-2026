import pytest

from survey import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "DATABASE": str(tmp_path / "test.sqlite"),
            "DEV_LOGIN": True,
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()
