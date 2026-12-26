"""Calculates the filter that converts WAV files from 48 to 44.1 kHz and writes it to src/filter48.h. Only needed again if the filter is to be changed.

    python make_filter.py [FILE]        needs numpy

160 samples at 48 kHz become 147 at 44.1. Every one of the 147 has a row of its own: 12 factors for the 12 samples around its place (Kaiser-windowed sinc), then the way
to the samples of the next row, in bytes. Sum of the factors of a row: 32768. What it does to tones is measured in test_wav.py. 16 factors would be a little better, but
leave too little time for 24 bits at +16 %.
"""
import os
import sys

import numpy as np

OUT, IN, TAPS, CUT, BETA = 147, 160, 12, 21000 / 48000, 5.0


def rows():
    """[(factors, number of input samples to the next row)] in the order of the output"""
    result = []
    for n in range(OUT):
        place = n * IN % OUT / OUT                                   # between two samples
        x = np.arange(TAPS) - (TAPS // 2 - 1) - place
        h = np.sinc(2 * CUT * x) * np.i0(BETA * np.sqrt(np.clip(1 - (x / (TAPS / 2)) ** 2, 0, None)))
        c = np.rint(h / h.sum() * 32768).astype(int)
        c[np.argmax(abs(c))] += 32768 - c.sum()
        assert abs(c).sum() < 65535 and abs(c).max() < 32768         # the sum of the products fits into 32 bits
        result.append((c.tolist(), (n + 1) * IN // OUT - n * IN // OUT))
    return result


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "filter48.h")
    with open(path, "w", newline="\n") as f:
        f.write("/* Made by ../make_filter.py: 48 to 44.1 kHz. Factors, and the way to the samples of the next row in bytes */\n")
        f.write(f"static const int filter48[{OUT}][{TAPS + 1}] = {{\n")
        for c, step in rows():
            f.write("    { " + ", ".join(map(str, c + [8 * (step - TAPS)])) + " },\n")
        f.write("};\n")


if __name__ == "__main__":
    main()
