"""CLI runner for metadata enrichment over existing catalog rows."""

from __future__ import annotations

import argparse
import json
import logging

from services.metadata_enrichment_service import MetadataEnrichmentService


def main():
    parser = argparse.ArgumentParser(description="Enrich TMDB export records with detailed metadata.")
    parser.add_argument("--target", type=int, default=5000, help="Number of rows to update in this run.")
    parser.add_argument(
        "--source-origin",
        type=str,
        default="tmdb_export",
        help="Restrict enrichment to this content_origin (use 'all' for no origin filter).",
    )
    args = parser.parse_args()

    source_origin = None if args.source_origin == "all" else args.source_origin

    logging.basicConfig(level=logging.INFO)
    service = MetadataEnrichmentService()
    result = service.enrich(target_updates=args.target, source_origin=source_origin)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
