import os, pytest, weakwatch
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    weakwatch.start(item.nodeid); yield; weakwatch.start("")
def pytest_sessionfinish(session): weakwatch.save(os.environ["COVOUT"])
