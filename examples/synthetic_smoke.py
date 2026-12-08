"""Generate four consent-free synthetic clips for a reproducible smoke test."""
import argparse
import csv
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Output folder, e.g. recordings/synthetic")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    phrases = ["what time is it", "take a note pick up milk"]
    rows = []

    def ffmpeg(*params):
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, params)], check=True)

    for condition in ["clean", "pink noise"]:
        for index, phrase in enumerate(phrases, 1):
            clean = args.output / f"{index}-clean.wav"
            noisy = args.output / f"{index}-noisy.wav"
            format_args = ("-ar", 16000, "-ac", 1, "-c:a", "pcm_s16le")
            if condition == "clean":
                ffmpeg("-f", "lavfi", "-i", f"flite=text='{phrase}':voice=slt",
                       "-af", "apad=pad_dur=0.4", *format_args, clean)
                rows.append([clean.name, phrase, "synthetic clean"])
            else:
                ffmpeg("-i", clean, "-f", "lavfi", "-i",
                       "anoisesrc=amplitude=0.17:sample_rate=16000:color=pink:seed=42",
                       "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:normalize=0",
                       *format_args, noisy)
                rows.append([noisy.name, phrase, "synthetic pink noise"])
    with (args.output / "manifest.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["path", "reference", "condition"])
        writer.writerows(rows)
    print(args.output / "manifest.csv")


if __name__ == "__main__":
    main()
