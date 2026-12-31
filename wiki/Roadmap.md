# Roadmap

This page lists planned work for Importobot, in order of priority. It gives no dates. Shipped work is in the [changelog](https://github.com/athola/importobot/blob/main/CHANGELOG.md).

## Next

- **Template learning**: Learn conditions (`IF/ELSE`), loops (`FOR`) and custom keywords from existing Robot Framework suites.
- **Schema integration**: Apply the field mappings of an organization without `--input-schema` on every run.
- **Template speed**: Make it faster to read large template directories.
- **MongoDB library**: Replace `robot-mongodb-library`, which has functions but no proper keywords ([#82](https://github.com/athola/importobot/issues/82)).
- **TestRail custom fields**: Convert custom fields that do not follow the standard names.
- **TestLink suites**: Keep the hierarchy of test suites, and read XML exports ([#4](https://github.com/athola/importobot/issues/4)).
- **HTML in Zephyr exports**: Remove HTML tags from step text. They are copied to the output today.
- **Zephyr fields**: Recognize more Zephyr fields, test levels and preconditions, and fetch more metadata from the API.

## Later

- **REST API**: Let CI/CD systems use Importobot without shell access ([#12](https://github.com/athola/importobot/issues/12)).
- **Plugin architecture**: Add source formats without changes to the core converter. The design must first work for a format other than Zephyr.
- **Conversion reports**: Count successes, errors and skipped fields ([#71](https://github.com/athola/importobot/issues/71)).
- **Medallion layers**: See [below](#medallion-layers).
- **Cloud storage**: See [below](#cloud-storage).

## Ideas

These items need more research before anyone plans them.

- Convert to frameworks other than Robot Framework.
- Suggest changes to tags and steps with machine learning.
- Generate tests that adapt to different platforms.
- Offer a hosted service for teams that do not want to run the command line.

## Medallion Layers

[ADR-0001](architecture/ADR-0001-medallion-architecture.md) records the decision to split the pipeline into three layers. The `JsonToRobotConverter` API stays the same, and users will be able to adopt one layer at a time.

| Layer | Purpose | Status |
|-------|---------|--------|
| Bronze | Read raw exports, detect the format, store the data with its metadata | Done |
| Silver | Bring test cases into one form, enrich them and check their quality | Planned ([#43](https://github.com/athola/importobot/issues/43)) |
| Gold | Optimize and organize the suites, then export them | Planned ([#44](https://github.com/athola/importobot/issues/44)) |
| All | Parallel processing and analytics | Planned ([#45](https://github.com/athola/importobot/issues/45)) |

An optimization algorithm stays in the Gold layer only if it beats the current heuristic on real exports.

## Cloud Storage

Only the local file system works today. The configuration accepts `s3`, `azure` and `gcp`, but these backends do not exist yet.

1. **S3** comes first ([#53](https://github.com/athola/importobot/issues/53)). With a configurable endpoint, one backend also covers MinIO, Wasabi, Backblaze and DigitalOcean Spaces.
2. **Azure and Google Cloud** follow when someone needs them.
3. **Alternatives** such as `obstore` or `fsspec` are worth a look only if speed or an external tool requires them.

Each backend will be an optional extra, so that the base installation stays small. Each one must also meet these rules:

- Use roles or managed identities first, and access keys only if necessary.
- Use HTTPS for all traffic.
- Encrypt stored data by default, and accept keys that the customer manages.

## Maintenance

- Group the modules of `src/importobot/security/` into packages for scanning, credentials and memory.
- Test very large input files and corrupt template files, and watch the memory use of large conversions.
- Use the `tmp_path` fixture in the tests that still call `tempfile.TemporaryDirectory()`.
- Combine near-identical security and distribution tests with parameters.
- Add messages to assertions whose default output does not help.
- Publish connection examples for Elastic and Microsoft Sentinel.

## Feedback

Open a [GitHub issue](https://github.com/athola/importobot/issues) to request a feature or comment on this roadmap.
