"""CLI runner for high-volume TMDB export ingestion."""

from __future__ import annotations

import argparse
import json
import logging

from services.tmdb_export_ingestion_service import TMDBExportIngestionService


def main():
    parser = argparse.ArgumentParser(description="Bulk ingest catalog titles from TMDB exports.")
    parser.add_argument("--target", type=int, default=None, help="Number of new titles to ingest.")
    parser.add_argument("--movies", action="store_true", help="Include movie exports.")
    parser.add_argument("--tv", action="store_true", help="Include TV exports.")
    args = parser.parse_args()

    include_movies = True if not args.movies and not args.tv else args.movies
    include_tv = True if not args.movies and not args.tv else args.tv

    logging.basicConfig(level=logging.INFO)
    service = TMDBExportIngestionService()
    result = service.ingest_catalog(
        target_titles=args.target,
        include_movies=include_movies,
        include_tv=include_tv,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
