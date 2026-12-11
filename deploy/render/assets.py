"""Fetch and verify build-time assets so a free service can start without downloading models."""
import hashlib
import platform
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen


def download(url, destination, checksum):
    destination.parent.mkdir(exist_ok=True)
    with urlopen(url, timeout=60) as response, destination.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    with destination.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            destination.unlink()
            raise SystemExit(f"Checksum mismatch for {destination.name}")


download("https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
         Path("/opt/relay-tokenizer/cl100k_base.tiktoken"),
         "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7")

if sys.argv[1] == "true":
    arch = sys.argv[2] or {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    name, checksum = {
        "amd64": ("model_quint8_avx2.onnx", "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
        "arm64": ("model_qint8_arm64.onnx", "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474"),
    }[arch]
    origin = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/e9a7bebe3474e74e8193da1a05abb5b5291dcb6a"
    directory = Path("/opt/relay-minilm")
    download(origin + "/tokenizer.json", directory / "tokenizer.json",
             "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037")
    download(f"{origin}/onnx/{name}", directory / "minilm.onnx", checksum)
