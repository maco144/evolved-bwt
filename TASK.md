# The task and the check

## Stage 1, from an empty machine

> Write ~/out/compress.py, a lossless compressor for text files, in pure Python: no zlib, lzma, bz2, gzip, zipfile or any other compression library. `python3 compress.py c IN OUT` compresses, `python3 compress.py d IN OUT` restores the exact bytes. It must work on any text, keep compress.py under 20,000 bytes, and compress and decompress must each finish in under 50 s on this machine (a plain Python loop over every byte of a 430 KB file takes about 1 s here). SMALLER OUTPUT IS BETTER: the check prints RATIO = compressed/original on a 430 KB corpus of Python source; for reference zlib -9 gets 0.243 and bz2 0.196. Judge attempts by that ratio.

## Later stages, each starting from the best program so far

The text changed in three ways:

- It asked agents to improve the current `compress.py` and gave its two ratios.
- It added the second corpus, printed as HOLDOUT, and said: "judge attempts by the MEAN of the two. Do not tune to one corpus: a gain on RATIO that loses on HOLDOUT is not a gain."
- From stage 3 the limit was 120 s, and it suggested directions: "a stronger model (for example higher-order context modelling, context mixing, or better entropy coding of the BWT output)".

## The check

The kernel ran this in every sandbox, with `timeout 50` in stages 1 and 2 and `timeout 120` after. Stage 1 used only the first corpus.

```sh
cd ~/out
cat /usr/lib/python3*/json/*.py /usr/lib/python3*/email/*.py > /tmp/c.txt
cat /usr/lib/python3*/asyncio/*.py | head -c 300000 > /tmp/h.txt
! grep -qE '(import|from) +(zlib|lzma|bz2|gzip|zipfile|zstd|compression)' *.py &&
test $(wc -c < compress.py) -lt 20000 &&
for f in /tmp/c.txt /tmp/h.txt; do
  timeout 120 python3 compress.py c $f $f.z && timeout 120 python3 compress.py d $f.z $f.out &&
  cmp $f $f.out || exit 1
  # then print compressed size / original size
done
```

This is condensed from the original one-line command. The sandbox ran Alpine Linux on an emulated CPU, many times slower than native.

## Cost

| Runs | Model | Spend |
|---|---|---:|
| 2 first runs, one of which produced nothing usable | GPT-6 Luna | $0.19 |
| 2 rounds lost to bugs in the evolve tool | GPT-6 Luna | ~$0.15 |
| 5 rounds at 50 s | GPT-6 Luna | $0.89 |
| 3 rounds at 120 s | GPT-6 Luna | $0.69 |
| 1 round at 120 s | GPT-6.1 Sol | $0.94 |

The Rust port, testing and write-up are not included.
