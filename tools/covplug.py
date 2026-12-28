"""pytest plugin: line coverage of experiments/pit with one context per test id; one data file per process."""
import os, coverage, pytest
cov = coverage.Coverage(data_file=os.environ["COVOUT"] + "." + str(os.getpid()), source_pkgs=["experiments.pit"], config_file=False)
cov.start()
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    cov.switch_context(item.nodeid); yield; cov.switch_context("")
def pytest_sessionfinish(session):
    cov.stop(); cov.save()
