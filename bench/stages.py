#!/usr/bin/env python3
"""Measure the four evolved programs and check the Rust port against the last one.

With no arguments this builds the two corpora from the running Python's standard library. The
evolution used Alpine's Python 3.14.10, so other versions give slightly different ratios.
Pass two files to use your own corpora. Build the port first: cargo build --release
"""
import bz2, glob, hashlib, importlib.util, os, subprocess, sys, tempfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, "target/release/evolved-bwt")
ORIGINAL = ("5f5d56a36cd28cbeaef00cb8748a8046ac9098f8916083916e319af027fc58dc",
            "17a6c407dbcd97e5c1c8356fe3baec6ef6b825c4507748e13a16cd8d0e1de1b7")


def stdlib(*packages):
    lib = os.path.dirname(os.__file__)
    files = [f for p in packages for f in sorted(glob.glob(f"{lib}/{p}/*.py"))]
    return b"".join(open(f, "rb").read() for f in files)


def load(path):
    spec = importlib.util.spec_from_file_location("stage", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if len(sys.argv) == 3:
    corpora = [open(p, "rb").read() for p in sys.argv[1:]]
else:
    corpora = [stdlib("json", "email"), stdlib("asyncio")[:300_000]]
same = tuple(hashlib.sha256(d).hexdigest() for d in corpora) == ORIGINAL
print("corpora:", "the originals" if same else "not the originals, so expect different ratios")
print(f"{'':24}{'main':>8}{'second':>8}")


def row(name, sizes):
    print(f"{name:24}" + "".join(f"{s / len(d):8.4f}" for s, d in zip(sizes, corpora)), flush=True)


row("zlib -9", [len(zlib.compress(d, 9)) for d in corpora])
row("bzip2 -9", [len(bz2.compress(d, 9)) for d in corpora])
for path in sorted(glob.glob(f"{ROOT}/stages/*.py")):
    stage, packed = load(path), []
    for d in corpora:
        packed.append(bytes(stage.compress(d)))
        assert bytes(stage.decompress(packed[-1])) == d, path
    row(os.path.basename(path), [len(p) for p in packed])

with tempfile.TemporaryDirectory() as tmp:
    src, dst = f"{tmp}/in", f"{tmp}/out"
    for d, python in zip(corpora, packed):  # `packed` is still the last stage's output
        open(src, "wb").write(d)
        subprocess.run([PORT, "c", src, dst, "--bt1", "-b", "524288"], check=True)
        assert open(dst, "rb").read() == python, "the Rust port differs from the Python"
print("Rust port: byte-identical to the last stage")
