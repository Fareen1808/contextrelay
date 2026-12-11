"""Small CPU-only MiniLM encoder for the optional Render image."""
from functools import lru_cache
from pathlib import Path


class MiniLM:
    max_seq_length = 256
    batch_size = 4

    def __init__(self, directory):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        try:
            self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
            self.tokenizer.no_padding()
            self.tokenizer.enable_truncation(max_length=self.max_seq_length, stride=24)
            self.pad = self.tokenizer.token_to_id("[PAD]")
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            options.enable_cpu_mem_arena = False
            options.enable_mem_pattern = False
            self.session = ort.InferenceSession(str(directory / "minilm.onnx"), sess_options=options,
                                                providers=["CPUExecutionProvider"])
            self.inputs = {value.name for value in self.session.get_inputs()}
        except Exception as error:
            raise RuntimeError("Quantized MiniLM initialization failed.") from error

    def encode(self, texts):
        import numpy as np

        def normalize(vectors):
            return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)

        def infer(batch):
            width = max(len(segment.ids) for _, segment in batch)
            shape = (len(batch), width)
            ids = np.full(shape, self.pad, dtype=np.int64)
            mask = np.zeros(shape, dtype=np.int64)
            types = np.zeros(shape, dtype=np.int64)
            for index, (_, segment) in enumerate(batch):
                length = len(segment.ids)
                ids[index, :length] = segment.ids
                mask[index, :length] = segment.attention_mask
                types[index, :length] = segment.type_ids
            values = {"input_ids": ids, "attention_mask": mask, "token_type_ids": types}
            hidden, = self.session.run(["last_hidden_state"], {key: values[key] for key in self.inputs})
            pooled = np.einsum("btd,bt->bd", hidden, mask, dtype=np.float32, casting="unsafe")
            for (i, _), vector in zip(batch, normalize(pooled), strict=True):
                result[i] += vector

        result = np.zeros((len(texts), 384), dtype=np.float32)
        batch = []
        try:
            for i, text in enumerate(texts):
                encoded = self.tokenizer.encode(text)
                for segment in (encoded, *encoded.overflowing):
                    batch.append((i, segment))
                    if len(batch) == self.batch_size:
                        infer(batch)
                        batch.clear()
            if batch:
                infer(batch)
        except Exception as error:
            raise RuntimeError("Quantized MiniLM encoding failed.") from error
        return normalize(result)


@lru_cache(maxsize=1)
def model():
    return MiniLM(Path("/opt/relay-minilm"))
