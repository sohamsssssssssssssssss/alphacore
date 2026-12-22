import os

# In CI a missing or broken extension must fail the run; the importorskip in each test file is for local use.
if os.environ.get("CI"):
    import alphacore_cpp  # noqa: F401
