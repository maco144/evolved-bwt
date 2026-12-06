use evolved_bwt::{compress, decompress, Format, DEFAULT_BLOCK};

const USAGE: &str = "usage: evolved-bwt c|d IN OUT [-b BLOCK_BYTES] [-j THREADS] [--bt1]";

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() < 3 {
        return Err(USAGE.into());
    }
    let (mut block, mut format) = (DEFAULT_BLOCK, Format::Bt2);
    let mut threads = std::thread::available_parallelism().map_or(1, |n| n.get().min(4));
    let mut rest = args[3..].iter();
    while let Some(a) = rest.next() {
        match a.as_str() {
            "-b" => block = rest.next().ok_or(USAGE)?.parse()?,
            "-j" => threads = rest.next().ok_or(USAGE)?.parse()?,
            "--bt1" => format = Format::Bt1,
            _ => return Err(USAGE.into()),
        }
    }
    let input = std::fs::read(&args[1])?;
    let output = match args[0].as_str() {
        "c" => compress(&input, format, block, threads)?,
        "d" => decompress(&input, threads)?,
        _ => return Err(USAGE.into()),
    };
    std::fs::write(&args[2], output)?;
    Ok(())
}

fn main() {
    if let Err(e) = run() {
        eprintln!("evolved-bwt: {e}");
        std::process::exit(1);
    }
}
