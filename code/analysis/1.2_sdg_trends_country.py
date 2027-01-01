"""Run annual SDG and study-country statistics from the two source datasets."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    processing = runpy.run_path(str(Path(__file__).resolve().parents[1] / "processing/1.5_country.py"))
    processing["main"]()
