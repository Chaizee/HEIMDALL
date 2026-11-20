"""Сборка очищенного датасета РК с модальным карантином и дедупликацией без утечек."""

from __future__ import annotations

import argparse
import json

from data_pipeline.cli import run_directory_audit


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare leakage-free RK dataset")
    parser.add_argument("--images_dir", required=True)
    parser.add_argument("--labels_dir", default=None)
    parser.add_argument("--output_dir", default="data/processed/rk")
    parser.add_argument("--source_name", default="rk_pool")
    args = parser.parse_args()
    summary = run_directory_audit(args.images_dir, args.labels_dir, args.output_dir, args.source_name)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
