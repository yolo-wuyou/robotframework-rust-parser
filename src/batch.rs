use rayon::prelude::*;

/// Map independent files in input order. No global pool or process-wide settings.
pub fn ordered_map<'a, T: Send>(
    sources: &[&'a str],
    threads: usize,
    operation: impl Fn(&'a str) -> T + Sync + Send,
) -> Result<Vec<T>, String> {
    if threads == 0 {
        return Err("threads must be positive".into());
    }
    if threads == 1 || sources.len() <= 1 {
        return Ok(sources.iter().copied().map(operation).collect());
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads.min(sources.len()))
        .build()
        .map_err(|e| e.to_string())?;
    Ok(pool.install(|| sources.par_iter().copied().map(operation).collect()))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn keeps_order() {
        let input = ["two", "", "a", "🦀", "two"];
        assert_eq!(ordered_map(&input, 3, str::len).unwrap(), [3, 0, 1, 4, 3]);
        assert!(ordered_map(&input, 0, str::len).is_err());
    }
}
