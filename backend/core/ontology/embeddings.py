"""Local CPU phrase embeddings. Only explicit setup downloads model assets."""

import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen


MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
ASSETS = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "onnx/model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
}


def _verify(name, content):
    if hashlib.sha256(content).hexdigest() != ASSETS[name]:
        raise ValueError(f"Unexpected checksum for {name}. Check model revision {REVISION}")
    return content


def download(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name in ASSETS:
        path = directory / Path(name).name
        if path.exists():
            _verify(name, path.read_bytes())
            continue
        url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
        with urlopen(url, timeout=120) as response:
            content = _verify(name, response.read())
        with path.open("xb") as output:
            output.write(content)


class MiniLM:
    model_id = f"{MODEL}@{REVISION}"

    def __init__(self, directory):
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ValueError("Install requirements-clustering.txt for local inference") from exc
        directory = Path(directory)
        tokenizer = _verify("tokenizer.json", (directory / "tokenizer.json").read_bytes())
        self.tokenizer = Tokenizer.from_buffer(tokenizer)
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding()
        model = _verify("onnx/model.onnx", (directory / "model.onnx").read_bytes())
        self.session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])

    def similarities(self, phrases):
        """Return cosine matrix plus indices whose text is not fully represented."""
        import numpy as np

        batches = []
        unsupported = set()
        for start in range(0, len(phrases), 32):
            texts = [p.replace("_", " ") for p in phrases[start:start + 32]]
            tokens = self.tokenizer.encode_batch(texts)
            for offset, encoded in enumerate(tokens):
                if "[UNK]" in encoded.tokens or encoded.overflowing or sum(encoded.attention_mask) <= 2:
                    unsupported.add(start + offset)
            inputs = {
                "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
                "attention_mask": np.asarray([t.attention_mask for t in tokens], dtype=np.int64),
                "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64),
            }
            hidden = self.session.run(None, inputs)[0]
            mask = inputs["attention_mask"][:, :, None].astype(np.float32)
            pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            batches.append(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12))
        vectors = np.concatenate(batches) if batches else np.empty((0, 384), dtype=np.float32)
        return vectors @ vectors.T, unsupported


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch and verify the pinned MiniLM files")
    parser.add_argument("directory", type=Path)
    download(parser.parse_args().directory)
