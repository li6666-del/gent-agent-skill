from __future__ import annotations

import csv
import json
import math
from pathlib import Path


def theoretical_bpsk_ber(snr_db: float) -> float:
    snr_linear = 10 ** (snr_db / 10.0)
    return 0.5 * math.erfc(math.sqrt(snr_linear))


def main() -> None:
    config = json.loads(Path("configs/task_001.json").read_text(encoding="utf-8"))
    output_dir = Path(config["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = [(snr, theoretical_bpsk_ber(float(snr))) for snr in config["snr_db"]]
    with (output_dir / "ber_snr.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["snr_db", "bit_error_rate"])
        writer.writerows(rows)
    (output_dir / "summary.txt").write_text(
        "BER decreases as SNR increases for BPSK over AWGN.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
