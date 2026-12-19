import pytest


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", default=False,
                     help="run tests that need the running GNS3 lab")


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs the live GNS3 lab reachable over SSH")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="needs the live lab, run with --live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
