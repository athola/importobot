# Performance Benchmarks

## Reference Figures

| What | Time |
| --- | --- |
| Convert 1,000 Zephyr files with one test of three steps each | 2.4 to 3.0 s |
| Detect the format of one export of up to 20 KB | usually below 5 ms |

Measured in December 2026 with version 0.1.5 and Python 3.12 on a laptop running WSL2. The first row is `convert_directory` on one core. Times depend on the machine and on the number of steps, so measure with your own exports:

```bash
time uv run importobot --directory ./exports --output ./converted --no-suggestions
```

Two tools measure changes to the code:

1.  **ASV (Airspeed Velocity)** compares releases and draws charts.
2.  **The benchmark script** gives a quick answer during development.

## ASV Performance Tracking

[Airspeed Velocity (ASV)](https://asv.readthedocs.io/) tracks Importobot's performance over time. The benchmark workflow runs on version tags, or when it is started by hand, and publishes the charts.

### Running ASV Benchmarks

```bash
# Run all benchmarks
uv run asv run

# Compare the current commit with the previous one (base first)
uv run asv continuous HEAD~1 HEAD

# Generate an HTML report
uv run asv publish
uv run asv preview
```

## Development Benchmark Script

A dedicated script facilitates quick performance benchmarks during development. This script helps validate the performance impact of changes before submitting a pull request.

### Running the Benchmark Script

```bash
# Run the full benchmark suite (same as `make bench`)
uv run --all-packages python -m importobot_scripts.benchmarks.performance

# Convert complex tests 20 times
uv run --all-packages python -m importobot_scripts.benchmarks.performance --iterations 20 --complexity complex
```

### Key Metrics

The development benchmark script captures the following key metrics:

-   **Throughput**: The number of files processed per second.
-   **Latency**: The time required to process a single file.
-   **Memory Usage**: The amount of memory consumed by the process.

Results are printed to the console and saved to `performance_benchmark_results.json`.
