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
parser.add_argument("--split", choices=["evaluation", "development", "long-evaluation", "long-development"], default="evaluation")
parser.add_argument("--provider", choices=["offline", "gemini", "groq"], default="offline")
parser.add_argument("--strategy", choices=["bm25", "vector", "hybrid"], default="bm25")
parser.add_argument("--model", default="")
parser.add_argument("--budget", type=int, default=1000)
parser.add_argument("--budgets", nargs="+", type=int, choices=[500, 1000, 2000, 4000], default=[500, 1000, 2000, 4000])
parser.add_argument("--checkpoint", type=Path, default=ROOT / "backend/data/benchmark/checkpoint.sqlite3")
parser.add_argument("--case", action="append", default=[])
parser.add_argument("--max-requests", type=int, default=18)
parser.add_argument("--max-provider-tokens", type=int, default=42_000)
parser.add_argument("--skip-qa", action="store_true")
parser.add_argument("--keep-output", action="store_true")
parser.add_argument("--output", type=Path, default=Path("contextrelay-benchmark"))
args = parser.parse_args()
model = os.getenv("RELAY_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
if args.split.startswith("long-"):
    from app.long_evaluation import run_long

    result = run_long(args.split, args.provider, args.model, model, tuple(dict.fromkeys(args.budgets)), args.checkpoint,
                      case_ids=tuple(args.case), requests=args.max_requests, tokens=args.max_provider_tokens,
                      qa=not args.skip_qa, keep_output=args.keep_output)
    print(json.dumps({key: result[key] for key in ("planned", "completed", "consumption")}, indent=2))
else:
    result = run_evaluation(args.budget, args.split, args.provider, args.model, args.strategy, model)
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.with_suffix(".json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
args.output.with_suffix(".csv").write_text(as_csv(result))
if not args.split.startswith("long-"):
    print(json.dumps(result["summary"], indent=2))
