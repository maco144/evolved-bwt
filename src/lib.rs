//! Rust port of `stages/4_bwt_bitwise.py`, a block-sorting compressor evolved by AI agents.
//!
//! Two containers share one block coder:
//! * `BT1` is the evolved format, byte-identical to the Python for the same block size.
//! * `BT2` adds the total length, a CRC-32 per block and stored blocks.

use std::fmt;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

/// Largest block the decoder accepts, which bounds what a damaged header can allocate.
pub const MAX_BLOCK: usize = 64 << 20;
pub const DEFAULT_BLOCK: usize = 8 << 20;

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Error(pub &'static str);
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str(self.0)
    }
}
impl std::error::Error for Error {}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Format {
    Bt1,
    Bt2,
}

// ---- Burrows-Wheeler transform over cyclic rotations ----

/// Order rotations by prefix doubling. Identical rotations are ordered by index, as in the Python.
fn bwt(data: &[u8]) -> (Vec<u8>, usize) {
    let n = data.len();
    let mut count = vec![0u32; n.max(256) + 1];
    let mut sa = vec![0u32; n];
    let mut rank = vec![0u32; n];
    let mut tmp = vec![0u32; n];
    for &b in data {
        count[b as usize + 1] += 1;
    }
    let mut classes = 0u32;
    let mut dense = [0u32; 256];
    for b in 0..256 {
        if count[b + 1] > 0 {
            dense[b] = classes;
            classes += 1;
        }
        count[b + 1] += count[b];
    }
    for (i, &b) in data.iter().enumerate() {
        let c = &mut count[b as usize];
        sa[*c as usize] = i as u32;
        *c += 1;
        rank[i] = dense[b as usize];
    }
    let mut k = 1;
    while k < n && (classes as usize) < n {
        // `sa` is sorted by the first k bytes, so shifting it back by k sorts by the second half.
        for s in sa.iter_mut() {
            let i = *s as usize;
            *s = (if i >= k { i - k } else { i + n - k }) as u32;
        }
        sort_by_rank(&sa, &rank, &mut tmp, &mut count, classes as usize);
        std::mem::swap(&mut sa, &mut tmp);
        let key = |i: u32| {
            let i = i as usize;
            let j = if i + k >= n { i + k - n } else { i + k };
            (rank[i], rank[j])
        };
        let mut prev = key(sa[0]);
        classes = 0;
        for &i in &sa {
            let cur = key(i);
            if cur != prev {
                classes += 1;
                prev = cur;
            }
            tmp[i as usize] = classes;
        }
        classes += 1;
        std::mem::swap(&mut rank, &mut tmp);
        k *= 2;
    }
    if (classes as usize) < n {
        for (i, t) in tmp.iter_mut().enumerate() {
            *t = i as u32;
        }
        sort_by_rank(&tmp, &rank, &mut sa, &mut count, classes as usize);
    }
    let mut primary = 0;
    let last = sa
        .iter()
        .enumerate()
        .map(|(j, &i)| {
            if i == 0 {
                primary = j;
                data[n - 1]
            } else {
                data[i as usize - 1]
            }
        })
        .collect();
    (last, primary)
}

/// Stable counting sort of `src` by rank.
fn sort_by_rank(src: &[u32], rank: &[u32], dst: &mut [u32], count: &mut [u32], classes: usize) {
    count[..=classes].fill(0);
    for &r in rank {
        count[r as usize + 1] += 1;
    }
    for c in 0..classes {
        count[c + 1] += count[c];
    }
    for &i in src {
        let c = &mut count[rank[i as usize] as usize];
        dst[*c as usize] = i;
        *c += 1;
    }
}

fn inverse_bwt(last: &[u8], primary: usize) -> Vec<u8> {
    let mut starts = [0u32; 256];
    for &c in last {
        starts[c as usize] += 1;
    }
    let mut sum = 0;
    for s in starts.iter_mut() {
        sum += std::mem::replace(s, sum);
    }
    let next: Vec<u32> = last
        .iter()
        .map(|&c| {
            let s = &mut starts[c as usize];
            *s += 1;
            *s - 1
        })
        .collect();
    let mut out = vec![0; last.len()];
    let mut p = primary;
    for o in out.iter_mut().rev() {
        *o = last[p];
        p = next[p] as usize;
    }
    out
}

// ---- move-to-front; runs of rank 0 become bijective base-2 digits (tokens 0 and 1) ----

fn identity() -> [u8; 256] {
    std::array::from_fn(|i| i as u8)
}

fn mtf_encode(data: &[u8]) -> Vec<u16> {
    fn flush(run: &mut usize, out: &mut Vec<u16>) {
        while *run > 0 {
            *run -= 1;
            out.push((*run & 1) as u16);
            *run >>= 1;
        }
    }
    let mut table = identity();
    let mut out = Vec::with_capacity(data.len() / 2);
    let mut run = 0;
    for &c in data {
        if table[0] == c {
            run += 1;
            continue;
        }
        flush(&mut run, &mut out);
        let j = table.iter().position(|&x| x == c).unwrap();
        table.copy_within(0..j, 1);
        table[0] = c;
        out.push(j as u16 + 2);
    }
    flush(&mut run, &mut out);
    out
}

/// Incremental inverse of `mtf_encode`. It never produces more than `n` bytes.
struct MtfDecoder {
    table: [u8; 256],
    out: Vec<u8>,
    n: usize,
    run: usize,
    shift: u32,
}
impl MtfDecoder {
    fn new(n: usize) -> Self {
        MtfDecoder {
            table: identity(),
            out: Vec::new(),
            n,
            run: 0,
            shift: 0,
        }
    }
    fn push(&mut self, token: u16) -> Result<(), Error> {
        if token < 2 {
            // n <= MAX_BLOCK, so a run that needs 32 digits is already too long.
            if self.shift >= 32 {
                return Err(Error("run is longer than its block"));
            }
            self.run += (token as usize + 1) << self.shift;
            self.shift += 1;
            if self.run > self.n - self.out.len() {
                return Err(Error("run is longer than its block"));
            }
            return Ok(());
        }
        self.flush();
        if self.out.len() >= self.n {
            return Err(Error("block decodes to too many bytes"));
        }
        let j = token as usize - 2;
        let c = self.table[j];
        self.table.copy_within(0..j, 1);
        self.table[0] = c;
        self.out.push(c);
        Ok(())
    }
    fn flush(&mut self) {
        self.out.resize(self.out.len() + self.run, self.table[0]);
        self.run = 0;
        self.shift = 0;
    }
    fn finish(mut self) -> Result<Vec<u8>, Error> {
        self.flush();
        if self.out.len() != self.n {
            return Err(Error("block decodes to too few bytes"));
        }
        Ok(self.out)
    }
}

// ---- the evolved bit model ----

/// 16 context sets of 512 tree nodes. Each node averages a fast and a slow probability, then
/// averages that with a calibration table shared by the same node in every context set.
struct Models {
    bits: Vec<[i32; 2]>,
    cal: Vec<[i32; 32]>,
    prev: usize,
    ctx: usize,
}
impl Models {
    fn new() -> Self {
        Models {
            bits: vec![[2048; 2]; 16 * 512],
            cal: vec![[-1; 32]; 512],
            prev: 0,
            ctx: 0,
        }
    }
    /// Probability of a 1 bit, in 1..=4095 out of 4096.
    #[inline]
    fn p(&self, set: usize, node: usize) -> u32 {
        let [fast, slow] = self.bits[set + node];
        let p = (fast + slow) >> 1;
        let v = self.cal[node][(p >> 7) as usize];
        (if v < 0 { p } else { (p + v) >> 1 }) as u32
    }
    #[inline]
    fn update(&mut self, set: usize, node: usize, bit: bool) {
        let target = if bit { 4095 } else { 1 };
        let [fast, slow] = &mut self.bits[set + node];
        let p = (*fast + *slow) >> 1;
        let cell = &mut self.cal[node][(p >> 7) as usize];
        let v = if *cell < 0 { p } else { *cell };
        *cell = v + ((target - v) >> 6);
        *fast += (target - *fast) >> 4;
        *slow += (target - *slow) >> 7;
    }
    fn set(&self) -> usize {
        (self.prev * 4 + self.ctx) * 512
    }
    fn seen(&mut self, token: u16) {
        if token >= 2 {
            self.prev = self.ctx;
            self.ctx = if token <= 4 { 2 } else { 3 };
        }
    }
}

// ---- 32-bit binary arithmetic coder ----

const HALF: u64 = 1 << 31;
const QUARTER: u64 = 1 << 30;

/// Narrow the range to one bit's share; `zero` is the probability of 0 out of 4096.
#[inline]
fn narrow(low: &mut u64, high: &mut u64, zero: u32, bit: bool) {
    let split = *low + (((*high - *low + 1) * zero as u64) >> 12);
    if bit {
        *low = split;
    } else {
        *high = split - 1;
    }
}

struct Encoder {
    low: u64,
    high: u64,
    pending: u64,
    out: Vec<u8>,
    acc: u8,
    filled: u8,
}
impl Encoder {
    fn new() -> Self {
        Encoder {
            low: 0,
            high: u32::MAX as u64,
            pending: 0,
            out: Vec::new(),
            acc: 0,
            filled: 0,
        }
    }
    fn put(&mut self, bit: bool) {
        self.acc = self.acc << 1 | bit as u8;
        self.filled += 1;
        if self.filled == 8 {
            self.out.push(self.acc);
            self.acc = 0;
            self.filled = 0;
        }
    }
    fn put_pending(&mut self, bit: bool) {
        self.put(bit);
        while self.pending > 0 {
            self.put(!bit);
            self.pending -= 1;
        }
    }
    fn code(&mut self, zero: u32, bit: bool) {
        narrow(&mut self.low, &mut self.high, zero, bit);
        loop {
            let base = if self.high < HALF {
                self.put_pending(false);
                0
            } else if self.low >= HALF {
                self.put_pending(true);
                HALF
            } else if self.low >= QUARTER && self.high < 3 * QUARTER {
                self.pending += 1;
                QUARTER
            } else {
                return;
            };
            self.low = (self.low - base) << 1;
            self.high = (self.high - base) << 1 | 1;
        }
    }
    fn finish(mut self) -> Vec<u8> {
        self.pending += 1;
        self.put_pending(self.low >= QUARTER);
        if self.filled > 0 {
            self.out.push(self.acc << (8 - self.filled));
        }
        self.out
    }
}

struct Decoder<'a> {
    low: u64,
    high: u64,
    value: u64,
    data: &'a [u8],
    pos: usize,
}
impl<'a> Decoder<'a> {
    fn new(data: &'a [u8]) -> Self {
        let mut d = Decoder {
            low: 0,
            high: u32::MAX as u64,
            value: 0,
            data,
            pos: 0,
        };
        for _ in 0..32 {
            d.value = d.value << 1 | d.bit();
        }
        d
    }
    /// Bits past the end read as zero, as the encoder's final flush expects.
    fn bit(&mut self) -> u64 {
        let byte = self.data.get(self.pos >> 3).copied().unwrap_or(0);
        let bit = byte >> (7 - (self.pos & 7)) & 1;
        self.pos += 1;
        bit as u64
    }
    fn decode(&mut self, m: &mut Models, set: usize, node: usize) -> bool {
        let zero = 4096 - m.p(set, node);
        let split = self.low + (((self.high - self.low + 1) * zero as u64) >> 12);
        let bit = self.value >= split;
        narrow(&mut self.low, &mut self.high, zero, bit);
        m.update(set, node, bit);
        loop {
            let base = if self.high < HALF {
                0
            } else if self.low >= HALF {
                HALF
            } else if self.low >= QUARTER && self.high < 3 * QUARTER {
                QUARTER
            } else {
                return bit;
            };
            self.low = (self.low - base) << 1;
            self.high = (self.high - base) << 1 | 1;
            self.value = (self.value - base) << 1 | self.bit();
        }
    }
}

// ---- blocks ----

struct Block {
    primary: usize,
    tokens: usize,
    payload: Vec<u8>,
}

fn encode_block(raw: &[u8]) -> Block {
    let (last, primary) = bwt(raw);
    let tokens = mtf_encode(&last);
    let mut m = Models::new();
    let mut enc = Encoder::new();
    for &t in &tokens {
        let set = m.set();
        let mut node = 1;
        let mut code = |bit: bool| {
            enc.code(4096 - m.p(set, node), bit);
            m.update(set, node, bit);
            node = node * 2 + bit as usize;
        };
        code(t >= 2);
        if t < 2 {
            code(t == 1);
        } else {
            for k in (0..8).rev() {
                code((t - 2) >> k & 1 == 1);
            }
        }
        m.seen(t);
    }
    Block {
        primary,
        tokens: tokens.len(),
        payload: enc.finish(),
    }
}

fn decode_block(n: usize, primary: usize, tokens: usize, payload: &[u8]) -> Result<Vec<u8>, Error> {
    let mut m = Models::new();
    let mut dec = Decoder::new(payload);
    let mut mtf = MtfDecoder::new(n);
    for _ in 0..tokens {
        let set = m.set();
        let token = if dec.decode(&mut m, set, 1) {
            let mut node = 3;
            for _ in 0..8 {
                node = node * 2 + dec.decode(&mut m, set, node) as usize;
            }
            (node & 255) as u16 + 2
        } else {
            dec.decode(&mut m, set, 2) as u16
        };
        // The decoder looks 32 bits ahead, so running further past the end means truncation.
        if dec.pos > payload.len() * 8 + 64 {
            return Err(Error("block data ends early"));
        }
        mtf.push(token)?;
        m.seen(token);
    }
    Ok(inverse_bwt(&mtf.finish()?, primary))
}

pub fn crc32(data: &[u8]) -> u32 {
    const TABLE: [u32; 256] = {
        let mut t = [0u32; 256];
        let mut i = 0;
        while i < 256 {
            let mut c = i as u32;
            let mut k = 0;
            while k < 8 {
                c = if c & 1 == 1 {
                    c >> 1 ^ 0xedb8_8320
                } else {
                    c >> 1
                };
                k += 1;
            }
            t[i] = c;
            i += 1;
        }
        t
    };
    !data
        .iter()
        .fold(!0, |c, &b| c >> 8 ^ TABLE[((c ^ b as u32) & 255) as usize])
}

/// Run `f` over `items` on up to `threads` threads, keeping order.
fn parallel<T: Sync, R: Send>(items: &[T], threads: usize, f: impl Fn(&T) -> R + Sync) -> Vec<R> {
    let next = AtomicUsize::new(0);
    let done = Mutex::new(Vec::with_capacity(items.len()));
    std::thread::scope(|s| {
        for _ in 0..threads.clamp(1, items.len().max(1)) {
            s.spawn(|| loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                let Some(item) = items.get(i) else { return };
                let r = f(item);
                done.lock().unwrap().push((i, r));
            });
        }
    });
    let mut done = done.into_inner().unwrap();
    done.sort_by_key(|x| x.0);
    done.into_iter().map(|x| x.1).collect()
}

// ---- containers ----

pub fn compress(
    data: &[u8],
    format: Format,
    block: usize,
    threads: usize,
) -> Result<Vec<u8>, Error> {
    if block == 0 || block > MAX_BLOCK {
        return Err(Error("block size must be between 1 byte and 64 MiB"));
    }
    if format == Format::Bt1 && data.len() > u32::MAX as usize {
        return Err(Error("BT1 input must be under 4 GiB"));
    }
    let chunks: Vec<&[u8]> = data.chunks(block).collect();
    let blocks = parallel(&chunks, threads, |c| (encode_block(c), crc32(c)));
    let mut out = Vec::new();
    match format {
        Format::Bt1 => out.extend(b"BT1"),
        Format::Bt2 => {
            out.extend(b"BT2");
            out.extend((data.len() as u64).to_be_bytes());
        }
    }
    for (raw, (b, crc)) in chunks.iter().zip(&blocks) {
        // BT2 marks a stored block with a token count of zero.
        let stored = format == Format::Bt2 && b.payload.len() >= raw.len();
        let (primary, tokens, payload) = if stored {
            (0, 0, *raw)
        } else {
            (b.primary, b.tokens, &b.payload[..])
        };
        for v in [raw.len(), primary, tokens, payload.len()] {
            out.extend((v as u32).to_be_bytes());
        }
        if format == Format::Bt2 {
            out.extend(crc.to_be_bytes());
        }
        out.extend(payload);
    }
    if format == Format::Bt1 && out.len() >= data.len() {
        out = b"RAW".to_vec();
        out.extend((data.len() as u32).to_be_bytes());
        out.extend(data);
    }
    Ok(out)
}

fn take<'a>(rest: &mut &'a [u8], n: usize) -> Result<&'a [u8], Error> {
    if rest.len() < n {
        return Err(Error("file is truncated"));
    }
    let (a, b) = rest.split_at(n);
    *rest = b;
    Ok(a)
}

fn take_u32(rest: &mut &[u8]) -> Result<usize, Error> {
    Ok(u32::from_be_bytes(take(rest, 4)?.try_into().unwrap()) as usize)
}

pub fn decompress(data: &[u8], threads: usize) -> Result<Vec<u8>, Error> {
    let mut rest = data;
    let mut total = None;
    match take(&mut rest, 3)? {
        b"RAW" => {
            let n = take_u32(&mut rest)?;
            return if rest.len() == n {
                Ok(rest.to_vec())
            } else {
                Err(Error("stored length is wrong"))
            };
        }
        b"BT1" => {}
        b"BT2" => total = Some(u64::from_be_bytes(take(&mut rest, 8)?.try_into().unwrap())),
        _ => return Err(Error("not a BT1 or BT2 file")),
    }
    let mut blocks = Vec::new();
    let mut sum = 0u64;
    while !rest.is_empty() {
        let n = take_u32(&mut rest)?;
        let primary = take_u32(&mut rest)?;
        let tokens = take_u32(&mut rest)?;
        let size = take_u32(&mut rest)?;
        let crc = if total.is_some() {
            Some(take_u32(&mut rest)? as u32)
        } else {
            None
        };
        let payload = take(&mut rest, size)?;
        let stored = crc.is_some() && tokens == 0;
        if n == 0 || n > MAX_BLOCK || primary >= n || tokens > n || (stored && size != n) {
            return Err(Error("block header is invalid"));
        }
        sum += n as u64;
        blocks.push((n, primary, tokens, payload, crc, stored));
    }
    if total.is_some_and(|t| t != sum) {
        return Err(Error("total length is wrong"));
    }
    let threads = threads.max(1);
    let mut out = Vec::new();
    // Work in batches so a damaged file fails early instead of decoding to the end.
    for batch in blocks.chunks(threads) {
        let decoded = parallel(
            batch,
            threads,
            |&(n, primary, tokens, payload, crc, stored)| {
                let raw = if stored {
                    payload.to_vec()
                } else {
                    decode_block(n, primary, tokens, payload)?
                };
                if crc.is_some_and(|c| c != crc32(&raw)) {
                    return Err(Error("checksum mismatch"));
                }
                Ok(raw)
            },
        );
        for d in decoded {
            out.extend(d?);
        }
    }
    Ok(out)
}
