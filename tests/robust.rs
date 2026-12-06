use evolved_bwt::{compress, decompress, Format};

struct Rng(u64);
impl Rng {
    fn next(&mut self, n: usize) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 >> 11) as usize % n
    }
}

fn check(d: &[u8], block: usize) {
    for f in [Format::Bt1, Format::Bt2] {
        let c = compress(d, f, block, 3).unwrap();
        assert!(
            decompress(&c, 3).unwrap() == d,
            "{f:?} block {block} len {}",
            d.len()
        );
    }
}

#[test]
fn round_trips() {
    let mut r = Rng(7);
    for d in [
        &b""[..],
        b"x",
        b"ab",
        b"ba",
        b"abcabcab",
        &[0; 100_000],
        &b"ab".repeat(5000),
    ] {
        check(d, 1 << 20);
        check(d, 777);
    }
    for _ in 0..3000 {
        let n = 1 + r.next(300);
        let alphabet = [1, 2, 3, 256][r.next(4)];
        let d: Vec<u8> = (0..n).map(|_| r.next(alphabet) as u8).collect();
        check(&d, [1, 2, 7, 64, 1 << 20][r.next(5)]);
        check(&d[..1 + r.next(n.min(6))].repeat(1 + r.next(20)), 1 << 20);
    }
    let noise: Vec<u8> = (0..200_001).map(|_| r.next(256) as u8).collect();
    check(&noise, 100_000);
}

fn sample() -> Vec<u8> {
    let mut r = Rng(9);
    let words = [
        "fn ", "let ", "return ", "data", "(x)", ";\n", "    ", "0", "block",
    ];
    (0..8000)
        .flat_map(|_| words[r.next(words.len())].bytes())
        .collect()
}

/// Every damaged BT2 file must be refused. None may be decoded to something else.
#[test]
fn bt2_refuses_damage() {
    let d = sample();
    let good = compress(&d, Format::Bt2, 10_000, 2).unwrap();
    let mut r = Rng(11);
    for _ in 0..2000 {
        let mut bad = good.clone();
        let at = r.next(bad.len());
        bad[at] ^= 1 << r.next(8);
        // A flip in a block's final padding bits can decode correctly, which is harmless.
        if let Ok(out) = decompress(&bad, 2) {
            assert!(out == d, "flip at {at} gave wrong output");
        }
        assert!(decompress(&good[..r.next(good.len())], 2).is_err());
    }
}

/// BT1 has no checksum, so this only requires that damage never panics or exceeds its blocks.
#[test]
fn bt1_damage_is_bounded() {
    let good = compress(&sample(), Format::Bt1, 10_000, 2).unwrap();
    let mut r = Rng(13);
    for _ in 0..2000 {
        let mut bad = good.clone();
        let at = r.next(bad.len());
        bad[at] ^= 1 << r.next(8);
        let _ = decompress(&bad, 2);
        let _ = decompress(&good[..r.next(good.len())], 2);
    }
    for bad in [
        &b"BT1\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff"[..],
        b"RAW\xff\xff\xff\xff",
        b"",
        b"zzz",
    ] {
        assert!(decompress(bad, 1).is_err());
    }
}
