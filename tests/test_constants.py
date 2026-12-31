"""Named constants shared by the CLI and distribution tests."""

# CLI exit codes
EXIT_CODE_SUCCESS = 0
EXIT_CODE_INVALID_ARGS = 2

# Weighted-distribution expectations (weights 1:2:3)
DISTRIBUTION_SMALL_TOTAL = 60
DISTRIBUTION_LARGE_TOTAL = 1000
DISTRIBUTION_CATEGORY1_SMALL = 10  # 1/6 * 60
DISTRIBUTION_CATEGORY1_LARGE = 167  # 1/6 * 1000 (rounded)
DISTRIBUTION_CATEGORY2_SMALL = 20  # 2/6 * 60
DISTRIBUTION_CATEGORY2_LARGE = 333  # 2/6 * 1000 (rounded)
DISTRIBUTION_CATEGORY3_SMALL = 30  # 3/6 * 60
DISTRIBUTION_CATEGORY3_LARGE = 500  # 3/6 * 1000

# CLI test file counts
CLI_TEST_MULTIPLE_FILES_COUNT = 2  # Number of files for multi-file CLI tests
CLI_TEST_DIRECTORY_FILES_COUNT = 3  # Number of files for directory CLI tests
CLI_TEST_BATCH_FILES_COUNT = 5  # Number of files for batch processing CLI tests
