# Performance Benchmarks

Importobot utilizes two complementary benchmarking systems:

1.  **ASV (Airspeed Velocity)**: Tracks performance across releases with automated visualization.
2.  **Development Benchmark Script**: Provides quick validation during development.

## ASV Performance Tracking

[Airspeed Velocity (ASV)](https://asv.readthedocs.io/) tracks Importobot's performance over time. The benchmark workflow runs on version tags, or when it is started by hand, and publishes the charts.

### Running ASV Benchmarks

```bash
# Run all benchmarks
asv run

# Compare the current commit with the previous one (base first)
asv continuous HEAD~1 HEAD

# Generate an HTML report
asv publish
asv preview
```

## Development Benchmark Script

A dedicated script facilitates quick performance benchmarks during development. This script helps validate the performance impact of changes before submitting a pull request.

### Running the Benchmark Script

```bash
# Run the full benchmark suite
uv run python -m importobot_scripts.benchmarks.performance

# Run a specific scenario with a limited number of iterations
uv run python -m importobot_scripts.benchmarks.performance --iterations 20 --complexity complex
```

### Key Metrics

The development benchmark script captures the following key metrics:

-   **Throughput**: The number of files processed per second.
-   **Latency**: The time required to process a single file.
-   **Memory Usage**: The amount of memory consumed by the process.

Results are printed to the console and saved to `performance_benchmark_results.json`.
