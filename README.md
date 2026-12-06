# evolved-bwt

A lossless compressor whose algorithm was written by AI agents, improved over several rounds of
trial and selection, for under $3 of model calls. At bzip2's block size it makes smaller files than
`bzip2 -9` on all 12 files of the Silesia corpus, by 2.0% overall.

**Don't use it for real files.** [bzip3](https://github.com/kspalaiologos/bzip3) makes smaller files
and compresses about 8 times faster. This repo shows what the agents produced, with the numbers to
check it.

## Results

Silesia corpus, 211,938,580 bytes, one thread:

| Compressor | Compressed | Ratio | vs bzip2 | Compress | Decompress |
|---|---:|---:|---:|---:|---:|
| evolved, 512 KiB blocks (as the agents left it) | 54,571,361 | 0.2575 | +0.1% | 7.6 MB/s | 18 MB/s |
| **evolved, 900 kB blocks (same as bzip2)** | 53,440,398 | 0.2522 | **−2.0%** | 6.2 MB/s | 17 MB/s |
| **evolved, 8 MiB blocks (default here)** | 50,324,926 | 0.2375 | **−7.7%** | 1.7 MB/s | 8 MB/s |
| bzip2 -9 | 54,506,769 | 0.2572 | | 19 MB/s | 43 MB/s |
| zstd -19 | 53,024,758 | 0.2502 | −2.7% | 2.5 MB/s | 661 MB/s |
| xz -9e | 48,456,004 | 0.2286 | −11.1% | 1.9 MB/s | 90 MB/s |
| bzip3, 8 MiB blocks | 47,322,344 | 0.2233 | −13.2% | 14 MB/s | 13 MB/s |

Sizes are exact. Speeds are rough: an i7-13700KF under WSL2 with other work running. "Evolved" rows
are the Rust port.

<details>
<summary>Compressed size of each file</summary>

| File | evolved, 512 KiB | evolved, 900 kB | evolved, 8 MiB | bzip2 -9 | zstd -19 | xz -9e | bzip3 -b 8 |
|---|---:|---:|---:|---:|---:|---:|---:|
| dickens | 2,853,882 | 2,750,029 | 2,509,010 | 2,799,520 | 2,850,278 | 2,831,212 | 2,284,937 |
| mozilla | 17,724,282 | 17,513,588 | 16,923,964 | 17,914,392 | 15,113,719 | 13,376,240 | 15,912,308 |
| mr | 2,444,197 | 2,406,057 | 2,319,761 | 2,441,280 | 3,112,789 | 2,751,892 | 2,133,823 |
| nci | 1,857,369 | 1,750,840 | 1,432,540 | 1,812,734 | 1,688,827 | 1,449,272 | 1,491,468 |
| ooffice | 2,824,598 | 2,803,918 | 2,760,661 | 2,862,526 | 2,598,906 | 2,427,224 | 2,526,882 |
| osdb | 2,855,084 | 2,720,552 | 2,425,457 | 2,802,792 | 3,098,458 | 2,844,556 | 2,305,832 |
| reymont | 1,258,134 | 1,208,896 | 1,058,634 | 1,246,230 | 1,347,632 | 1,315,592 | 980,475 |
| samba | 4,535,589 | 4,470,728 | 4,180,209 | 4,549,759 | 3,907,287 | 3,739,524 | 3,958,534 |
| sao | 4,923,567 | 4,898,421 | 4,886,022 | 4,940,524 | 5,000,512 | 4,425,664 | 4,673,313 |
| webster | 8,831,904 | 8,506,611 | 7,525,994 | 8,644,714 | 8,695,740 | 8,368,672 | 6,988,116 |
| x-ray | 4,014,679 | 3,981,723 | 3,895,954 | 4,051,112 | 5,155,749 | 4,491,264 | 3,660,779 |
| xml | 448,076 | 429,035 | 406,720 | 441,186 | 454,861 | 434,892 | 405,877 |

</details>

## How it was made

The agents ran in AIOS, a private AI kernel. Its `evolve` command gives one task to several agents,
each in its own Linux sandbox. When they stop, the kernel runs a fixed check in every sandbox, a
judge model reads the code and scores, the best attempts get an improvement round, and the winner
seeds the next run. Agents never report their own scores.

The task was to write a compressor in pure Python, under 20,000 bytes, with no compression library
and a time limit. Lower compressed size was better.

| Stage | What the winning code does | Main | Second | Model | Time limit |
|---|---|---:|---:|---|---|
| [1](stages/1_lz_huffman.py) | LZ matching and Huffman coding | 0.2389 | 0.2133 | GPT-6 Luna | 50 s |
| [2](stages/2_bwt_huffman.py) | Burrows–Wheeler transform, move-to-front, Huffman tables chosen by context | 0.2023 | 0.1762 | GPT-6 Luna | 50 s |
| [3](stages/3_bwt_arithmetic.py) | Huffman replaced by adaptive arithmetic coding over 16 contexts | 0.1977 | 0.1736 | GPT-6 Luna | 120 s |
| [4](stages/4_bwt_bitwise.py) | Symbols coded bit by bit, averaging a fast estimate, a slow one and a calibration table | 0.1919 | 0.1678 | GPT-6.1 Sol | 120 s |
| | *zlib -9* | 0.2429 | 0.2195 | | |
| | *bzip2 -9* | 0.1958 | 0.1708 | | |

Columns are compressed size / original size. "Main" is the `json` and `email` packages of Python
3.14.10 (428,542 bytes). "Second" is the first 300,000 bytes of `asyncio`. From stage 2 on, agents
were told both scores and judged on their mean, so neither is a holdout. Silesia is the independent
test: no agent saw it.

The building blocks are well known. Block sorting, move-to-front and arithmetic coding go back to
the 1990s. The agents chose, combined and tuned them.

### What was not evolved

The files in `stages/` are exactly as the agents left them, unused code included. The rest was made
afterwards by Claude, working with the repo's owner:

- **The Rust port.** With the same block size, its `BT1` output is byte-identical to stage 4.
- **Larger blocks.** The agents settled on 512 KiB, and their test files were smaller than that. At
  that size the compressor ties bzip2 on Silesia. Both wins above need the larger blocks.
- **A safe file format.** The evolved decoder trusts its input, and one flipped bit could make it
  allocate gigabytes. The port's default `BT2` format adds size limits and checksums.

### What you can and can't reproduce

You can rerun every number above. You can't rerun the evolution, because AIOS is not public. The
task text and check are in [TASK.md](TASK.md).

## Use

```sh
cargo build --release
target/release/evolved-bwt c FILE FILE.bt2    # compress
target/release/evolved-bwt d FILE.bt2 FILE    # restore
```

`-b BYTES` sets the block size, `-j N` the threads and `--bt1` the evolved format. There are no
dependencies. Files are read into memory whole.

```sh
cargo test --release              # round trips, bit flips, truncation
python3 bench/stages.py           # the four stages, and Python vs Rust byte for byte
python3 bench/silesia.py DIR      # the Silesia tables
```

**Don't run the Python decoders in `stages/` on files you don't trust.**

## License

MIT
