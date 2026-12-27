"""
Command line: python -m truecost.extraction path/to/lease.pdf

Reads the PDF with the Claude API, checks the answers, walks you through
reviewing every field, then shows BOTH headline numbers for the lease.
Needs ANTHROPIC_API_KEY, either set in your environment or in a .env file
in the project folder (.env is in .gitignore, so it never reaches GitHub).
"""
import argparse
import os
import sys
from decimal import Decimal

from ..core.money import quantize_cents
from ..leases.effective_rent import average_effective_net_rent, npv_total_occupancy_cost
from .convert import ConversionError, build_lease_option
from .extract import DEFAULT_MODEL, ExtractionError, extract
from .review import run_review
from .verify import check, document_pages


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m truecost.extraction")
    parser.add_argument("pdf", help="the lease document (PDF)")
    parser.add_argument("--discount-rate", default="0.08", help="annual discount rate for the NPV, e.g. 0.08 = 8%%")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv  # reads KEY=value lines from .env into the environment
        load_dotenv()
    except ImportError:
        pass
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set. Put it in a .env file: ANTHROPIC_API_KEY=sk-ant-...")
        return 1

    import anthropic

    print(f"Reading {args.pdf} with {args.model} ...")
    try:
        result = extract(args.pdf, client=anthropic.Anthropic(), model=args.model)
    except (ExtractionError, anthropic.APIError) as exc:
        print(f"Extraction failed: {exc}")
        return 1
    result = check(result, document_pages(args.pdf))
    result = run_review(result)

    while True:
        try:
            converted = build_lease_option(result, option_id="A")
            break
        except ConversionError as exc:
            print(f"\nCan't build the lease yet: {exc}\nLet's go through the fields again.")
            result = run_review(result)

    option = converted.option
    print(f"\n{option.label}")
    for line in converted.assumptions:
        print(f"  Assumption: {line}")
    rate = Decimal(args.discount_rate)
    for metric in (average_effective_net_rent(option), npv_total_occupancy_cost(option, rate)):
        shown = quantize_cents(metric.value) if metric.value is not None else f"unavailable - {metric.unavailable_reason}"
        print(f"  {metric.name}: {shown} {metric.unit if metric.value is not None else ''}")
    print(f"  (NPV at a {rate * 100}% discount rate)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
