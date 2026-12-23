"""Run the bundled v4 reference-video engine on an authorized local manifest."""
import argparse
import json
import tempfile
from pathlib import Path

from common import InputError
from media import analyze_references


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--whisper-model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-interval", type=float, default=1.0)
    args = parser.parse_args()
    try:
        manifest = args.manifest.resolve()
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        output = args.output.resolve()
        if output.exists():
            raise ValueError("choose a new output directory")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="reference-", dir=output.parent) as staging:
            report = Path(staging) / "report"
            analyze_references(data, manifest.parent, report, args.whisper_model.resolve(),
                               sample_interval=args.sample_interval)
            if output.exists():
                raise ValueError("output directory appeared during analysis")
            report.rename(output)
    except (InputError, OSError, ValueError, ImportError, RuntimeError) as error:
        parser.error(str(error))
    print(output)


if __name__ == "__main__":
    main()

