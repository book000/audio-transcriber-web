import pytest


def pytest_sessionfinish(session, exitstatus):
    # The shared CI template treats exit code 5 as success, so an empty
    # collection would otherwise leave the Python badge green.
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        print("\nNo tests were collected; failing the session.")
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
