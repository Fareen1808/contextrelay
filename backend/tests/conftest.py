import os
from pathlib import Path
from tempfile import TemporaryDirectory

_TEST_DATA = TemporaryDirectory(prefix="contextrelay-tests-")
os.environ["RELAY_DATA_DIR"] = _TEST_DATA.name
tokenizer = Path(__file__).resolve().parents[1] / "data/cl100k_base.tiktoken"
if tokenizer.exists():
    os.environ.setdefault("RELAY_TOKENIZER_FILE", str(tokenizer))
