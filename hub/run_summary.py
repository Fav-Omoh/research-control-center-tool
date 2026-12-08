#!/usr/bin/env python3
"""Summarize a researcher run from its stream-json event log.

Usage: ssh <cluster> cat <task>/.rcc/run.jsonl | python3 hub/run_summary.py
"""
import json
import sys
from collections import Counter

tools = Counter()
models = set()
result = None
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if event.get("type") == "assistant":
        message = event.get("message", {})
        models.add(message.get("model", "?"))
        for block in message.get("content", []):
            if block.get("type") == "tool_use":
                tools[block.get("name")] += 1
    elif event.get("type") == "result":
        result = event

if result is None:
    sys.exit("No result event yet: the run is still going or crashed. Check .rcc/run.err.")

usage = result.get("usage", {})
fresh_in = usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)
cached_in = usage.get("cache_read_input_tokens", 0)
print("outcome     {}{}".format(result.get("subtype"), "  (ERROR)" if result.get("is_error") else ""))
print("model       {}".format(", ".join(sorted(models))))
print("turns       {}".format(result.get("num_turns")))
print("duration    {:.0f} s".format(result.get("duration_ms", 0) / 1000))
print("tokens      {:,} input ({:,} new + {:,} from cache), {:,} output".format(
    fresh_in + cached_in, fresh_in, cached_in, usage.get("output_tokens", 0)))
if (fresh_in + cached_in):
    print("cache hit   {:.0%} of input".format(cached_in / (fresh_in + cached_in)))
print("API-equiv   ${:.3f}  (what this would cost on an API key; on a subscription it draws on "
      "your usage allowance instead)".format(result.get("total_cost_usd", 0)))
print("tool calls  {}".format(", ".join("{} x{}".format(k, v) for k, v in tools.most_common())))
