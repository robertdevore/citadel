# Citadel deliverable evidence

The source baseline for this inventory is `a59cb9b4abc7c3459b1d11f530105bde9ce9c4ca`. It is an Intel macOS development build for synthetic data. Receipts identify the exact revisions and workloads they cover. Release approval requires the open checks in the [release gates](release-gates.md) and independent review described in the [security assurance report](security-assurance.md).

## Requested deliverables

| # | Deliverable | Evidence and current boundary |
|---:|---|---|
| 1 | Citadel source code | [Git-tracked application source](../src), [runtime adapters](../adapters), [workstation assets](../ui), and [release tools](../scripts). Use the remaining rows to assess feature and verification coverage. |
| 2 | Working application | The [Intel install guide](installation.md) exercises the launcher and workstation. [Desktop smoke evidence](../artifacts/desktop-package-verification.json) covers the unsigned Intel package and disposable synthetic vault. |
| 3 | Kujo-powered backend | [Entrypoint](../src/main.kujo), [service](../src/service.kujo), and [measured implementation report](implementation-report.md). |
| 4 | Cryptographic integration | [Vault format](vault-format.md), [native crypto fixture](../scripts/verify-native-crypto), and [rotation evidence](../artifacts/rotation-verification.json). Independent cryptographic review remains open. |
| 5 | Native adapters | [Build script](../scripts/build), [adapter source](../adapters), and [Intel dependency verification](../artifacts/native-dependency-upgrade-verification.json). Additional platform adapters remain open. |
| 6 | Encrypted vault | [Encrypted storage](../src/storage.kujo), [format description](vault-format.md), and [plaintext exposure verification](../artifacts/security-privacy-verification.json). |
| 7 | Compartment management | [Scope and classification fixtures](../tests/integration.py), [workstation evidence](../artifacts/command-center-verification.json), and [compartment restrictions](operations.md#compartment-export-restrictions). |
| 8 | Policy engine | [Policy source](../src/policy.kujo) and [deterministic policy fixture](../tests/policy_test.kujo). |
| 9 | Document intelligence | [Intake and supported formats](operations.md#document-processing), [examination evidence](../artifacts/document-examination-verification.json), and [optional OCR evidence](../artifacts/ocr-verification.json). Expanded parser, OCR and redaction coverage remains open. |
| 10 | Private search and retrieval | [Search source](../src/search.kujo), [lexical verification](../artifacts/search-verification.json), and [opt-in semantic retrieval evidence](../artifacts/semantic-retrieval-verification.json). The listener receipt tracks tested corpus and concurrency limits. |
| 11 | Local AI Analyst | [Local operator workflow](operations.md#local-analyst), [approved payload verification](../artifacts/analyst-review-verification.json), and [live evaluations](intelligence-evaluation.md). The representative relevance and abstention gate remains open. |
| 12 | Intelligence engine | [Intelligence record source](../src/intelligence.kujo), [information model evidence](../artifacts/information-model-verification.json), [annotated quality evidence](../artifacts/intelligence-quality-verification.json), and [local redaction corroboration verification](../artifacts/release-eval-policy-verification.json). |
| 13 | Evidence management | [Evidence and lineage contract](information-model.md), [original and document verification](../artifacts/document-verification.json), and scoped [backup and provenance fixtures](../tests/integration.py). |
| 14 | Relationship graph | [Visualization source](../src/visualization.kujo) and [graph and board verification](../artifacts/visualization-verification.json). |
| 15 | Timeline | [Workstation visualization guide](operations.md#visualizations-and-intelligence-boards) and [timeline and graph verification](../artifacts/visualization-verification.json). |
| 16 | Dossier | [Information model](information-model.md), [mission-to-dossier integration fixtures](../tests/integration.py), and [reviewed exports](../artifacts/reporting-verification.json). |
| 17 | Notebook | [Notebook record contract](information-model.md) and [unified record verification](../artifacts/information-model-verification.json). |
| 18 | Mission workflows | [Mission source](../src/missions.kujo), [operator workflow](operations.md#missions), and [lifecycle verification](../artifacts/mission-lifecycle-verification.json). |
| 19 | Information Firewall | [Classification and exchange](operations.md#classification-intelligence-and-exchange), [worker authorization evidence](../artifacts/worker-observability-verification.json), and [research transport evidence](../artifacts/research-verification.json). Independent application and network review remains open. |
| 20 | Activity ledger | [Authenticated ledger](../src/ledger.kujo), [activity replay contract](local-api.md), and [backup and recovery evidence](../artifacts/recovery-verification.json). Operational custody for external checkpoints remains open. |
| 21 | Automation | [Scoped operator workflows](operations.md#local-automations) and [automation verification](../artifacts/automation-verification.json). Unattended credential custody remains an open design requirement. |
| 22 | Courier | [Package and review workflow](operations.md#courier-bundles), [CLI verification](../artifacts/courier-verification.json), and [workstation verification](../artifacts/courier-workstation-verification.json). |
| 23 | Recovery | [Backup and recovery procedures](operations.md#backup-and-recovery), [restore evidence](../artifacts/recovery-verification.json), and [publication crash checks](../artifacts/publication-crash-verification.json). Clean-host and independent operator verification remain open. |
| 24 | Desktop interface | [Desktop wrapper](../desktop), [package verification](../artifacts/desktop-package-verification.json), and [workstation accessibility](../artifacts/workstation-accessibility-verification.json). Signing, notarization, physical event testing and assistive technology validation remain open. |
| 25 | CLI | [Command contract](cli.md) and [CLI verification](../artifacts/cli-verification.json). |
| 26 | Local API | [API contract](local-api.md), [operation allowlist](../src/api_contract.kujo), and [API verification](../artifacts/local-api-verification.json). [Current admission evidence](../artifacts/listener-load-verification.json) covers bounded wait, overflow, and protection. |
| 27 | Schemas and migrations | [Versioned encrypted catalog schema](../src/storage_schema.kujo), [public information schema](../specs/citadel-information-v1.schema.json), and [legacy format fixture](../scripts/verify-legacy-format). The storage engine and upgrade path are described in the [vault format](vault-format.md). |
| 28 | Automated tests | [VM, integration, native and browser fixtures](../tests) and the [development acceptance contract](../specs/development-gate.spec.yml). |
| 29 | Intelligence evaluations | [Intelligence Eval suite](../evals/intelligence.json), [candidate-specific release receipts](../artifacts/release-eval-policy-verification.json), and [live model results](intelligence-evaluation.md). Passing deterministic fixtures and live model quality are separate requirements. |
| 30 | Security verification artifacts | [Threat, privacy and recovery evidence](security-assurance.md) and the [release criteria](release-gates.md). Independent receipts and remaining platform-specific results are open. |
| 31 | Demonstration environment | [Synthetic walkthrough](demo.md), [demo source](../src/demo.kujo), and [packaged demo backup verification](../artifacts/desktop-package-verification.json). |
| 32 | Installation | [Source, packaging and offline installation guide](installation.md) and the [same-host Intel offline rehearsal](../artifacts/offline-install-verification.json). A physical clean offline install remains open. |
| 33 | Documentation | [Repository reference index](../README.md#reference), [operator guide](operations.md), and [diagnostics](diagnostics.md). Independent operator walkthroughs remain open. |
| 34 | Threat model | [Threat model](threat-model.md) and [plaintext exposure audit](privacy-audit.md). Independent review against the deployed design remains open. |
| 35 | Security assessment | [Security assurance](security-assurance.md) and [formal gates](release-gates.md). Production signoff remains open. |
| 36 | Performance benchmarks | [Measurements](release-assessment.md#measurements), [Intel resource benchmarks](../artifacts/resource-benchmark-intel.json), and [listener load receipts](../artifacts/listener-load-verification.json). Each result records its workload and tested revision. |
| 37 | Platform compatibility | [Compatibility matrix](compatibility.md) and [operator capability report](cli.md#lifecycle). Intel macOS is the verified development target. Apple Silicon verification and Linux and Windows implementation remain open. |
| 38 | Overwatch integration specification | [Authenticated exchange contract](overwatch.md) and [exchange verification](../artifacts/overwatch-exchange-verification.json). |
| 39 | Release notes | [Unreleased changelog](../CHANGELOG.md#unreleased) and [release assessment](release-assessment.md). Production release approval remains open. |
| 40 | Known limitations | [Unmet production gates](release-assessment.md#unmet-production-gates) and [verification coverage and limits](release-assessment.md#verification-coverage-and-limits). |
| 41 | Prioritized future work | [Roadmap by release impact](roadmap.md). |

## Acceptance boundaries

- Key lifecycle, compartment isolation, classification, policy, private indexes, evidence lineage, linked intelligence records and controlled automation have development verification. The [release assessment](release-assessment.md) gives the verified paths, and the [security assurance report](security-assurance.md) records residual risks.
- [Session protection](release-assessment.md#session-protection) and [publication crash verification](../artifacts/publication-crash-verification.json) cover tested lockdown behavior. Independent recovery and crash-residue review remain open.
- [Optional Relay](synchronization.md) has development evidence for bounded, reviewed exchange. Two physical hosts, platform credential stores, hardware-backed keys and broader reconciliation remain open.
- The [Kujo implementation report](implementation-report.md) records actual language counts, adapter boundaries, ecosystem reuse and runtime gaps. The [security assurance report](security-assurance.md) records verification methods, known risks and the appropriate release maturity.
