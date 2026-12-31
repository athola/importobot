# Medallion Layer Interactions

Importobot has two separate paths. Conversion does not run through the medallion layers.

```mermaid
flowchart TD
    file["Export file or fetched payload"]
    load["load_json_file<br/>- size limit<br/>- JSON checks"]
    engine["GenericConversionEngine<br/>- parsers<br/>- keyword generators<br/>- blueprints"]
    robot["Robot Framework suite"]
    file --> load --> engine --> robot

    data["Data passed to<br/>DataIngestionService"]
    sec["SecurityGateway<br/>- sanitization<br/>- optional rate limit"]
    bronze["Bronze layer<br/>- format detection<br/>- metadata and lineage<br/>- storage"]
    silver["Silver layer<br/>(planned)"]
    gold["Gold layer<br/>(planned)"]
    data --> sec --> bronze -.-> silver -.-> gold
```

- `load_json_file` and `GenericConversionEngine` serve the CLI and `JsonToRobotConverter`.
- `DataIngestionService` serves programs that want detection, lineage and storage of raw exports.
- `SilverLayer` and `GoldLayer` have the interfaces but report `PENDING`. See [ADR-0001](ADR-0001-medallion-architecture.md).
