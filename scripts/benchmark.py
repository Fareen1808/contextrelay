import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
load_dotenv(ROOT / ".env")

from app.evaluation import as_csv, run_evaluation

parser = argparse.ArgumentParser(description="Run the ContextRelay synthetic benchmark")
parser.add_argument("--split", choices=["evaluation", "development"], default="evaluation")
parser.add_argument("--provider", choices=["offline", "gemini", "groq"], default="offline")
parser.add_argument("--strategy", choices=["bm25", "vector", "hybrid"], default="bm25")
parser.add_argument("--model", default="")
parser.add_argument("--budget", type=int, default=1000)
parser.add_argument("--output", type=Path, default=Path("contextrelay-benchmark"))
args = parser.parse_args()
model = os.getenv("RELAY_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
result = run_evaluation(args.budget, args.split, args.provider, args.model, args.strategy, model)
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.with_suffix(".json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
args.output.with_suffix(".csv").write_text(as_csv(result))
print(json.dumps(result["summary"], indent=2))
