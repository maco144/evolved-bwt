#!/usr/bin/env python3
"""Compress and restore the Silesia corpus with each tool, one thread, one tool at a time.

    silesia.py CORPUS_DIR

Get the corpus from https://sun.aei.polsl.pl/~sdeor/corpus/silesia.zip. Tools missing from PATH
are skipped. Build the port first: cargo build --release
"""
import os, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, "target/release/evolved-bwt")
corpus = sys.argv[1]
files = sorted(os.listdir(corpus))


def port(block):
    return (lambda a, b: [PORT, "c", a, b, "-j", "1", "-b", str(block)]), (lambda a, b: [PORT, "d", a, b, "-j", "1"])


TOOLS = {
    "evolved, 512 KiB": port(524288),
    "evolved, 900 kB": port(900000),
    "evolved, 8 MiB": port(8 << 20),
    "bzip2 -9": (["bzip2", "-9", "-c"], ["bzip2", "-dc"]),
    "zstd -19": (["zstd", "-19", "--single-thread", "-qc"], ["zstd", "-dqc"]),
    "xz -9e": (["xz", "-9e", "-T1", "-c"], ["xz", "-dc"]),
    "bzip3 -b 8": (["bzip3", "-e", "-b", "8", "-c"], ["bzip3", "-d", "-c"]),
}


def run(cmd, src, dst):
    start = time.perf_counter()
    if callable(cmd):
        subprocess.run(cmd(src, dst), check=True)
    else:
        with open(src, "rb") as i, open(dst, "wb") as o:
            subprocess.run(cmd, stdin=i, stdout=o, check=True)
    return time.perf_counter() - start


def same(a, b):
    with open(a, "rb") as x, open(b, "rb") as y:
        return x.read() == y.read()


sizes, total = {}, sum(os.path.getsize(f"{corpus}/{f}") for f in files)
with tempfile.TemporaryDirectory() as tmp:
    packed, back = f"{tmp}/packed", f"{tmp}/back"
    for name, (enc, dec) in TOOLS.items():
        if not callable(enc) and not shutil.which(enc[0]):
            print(f"{name}: not installed, skipped")
            continue
        sizes[name], tc, td = {}, 0, 0
        for f in files:
            tc += run(enc, f"{corpus}/{f}", packed)
            td += run(dec, packed, back)
            assert same(f"{corpus}/{f}", back), (name, f)
            sizes[name][f] = os.path.getsize(packed)
        n = sum(sizes[name].values())
        print(f"{name:18}{n:>11} {n / total:.4f}  c {total / tc / 1e6:6.1f} MB/s  d {total / td / 1e6:6.1f} MB/s", flush=True)

print("\n| File | " + " | ".join(sizes) + " |\n|---|" + "---:|" * len(sizes))
for f in files:
    print(f"| {f} | " + " | ".join(f"{s[f]:,}" for s in sizes.values()) + " |")
