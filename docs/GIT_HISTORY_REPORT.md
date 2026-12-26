# Git history preparation and source preservation

**Status:** The owner accepted Phase 6 and Phase 6B. Phase 6 acceptance is limited to the synthetic local-stack benchmarks and their documented limitations. No public repository or remote was created. Phase 7A has not started.

## Existing history and available snapshots

`<LOCAL_PROJECT>` had no `.git` directory: `git rev-parse`, `git status`, `git log`, and `git branch` all reported that it was not a repository. There were no existing commits, branches, tags, or remotes to preserve or rewrite. Phase reports and engineering logs document progress, but they are not phase-specific source snapshots.

| Milestone | Complete phase-specific source snapshot? | Location and integrity | Historical commit feasibility | Missing material or dependency |
| --- | --- | --- | --- | --- |
| Phase 1, infrastructure | No | Only the later Phase 5 source archive contains Phase 1 code; `docs/PHASE1_REPORT.md` is a report. | No genuine Phase 1 state to import. | Original Phase 1 source tree and dependency lock state. Manual removal of later features would be unreliable. |
| Phase 2, streaming ingestion | No | Later Phase 5 archive, Phase 2 report and small integration artifact. | No genuine Phase 2 state to import. | Original Phase 2 source tree and exact contract/migration state. |
| Phase 3, statistical analysis | No | Later Phase 5 archive, frozen reports and 11 local evaluation files. The accepted manifest covers Phase 3/4 evidence. | No genuine Phase 3 state to import. | Original Phase 3 source tree at acceptance. Evaluation data is not a source snapshot. |
| Phase 4, AI investigation | No | Later Phase 5 archive, frozen reports, 14 local evaluation files and two local artifact ZIPs. | No genuine Phase 4 state to import. | Original Phase 4 source tree at acceptance and authorized local model weights. |
| Phase 5, full-stack dashboard | **Yes, source-only.** | `outputs/PHASE5_ACCEPTED_SOURCE.zip` and `outputs/PHASE5_ACCEPTANCE_MANIFEST.json`; archive SHA-256 `b309ae16ac96a003aa56f31cbcd9bf716310868c4dbb9f20c7201fba690d1451`. All 153 entries and per-file hashes matched. | **Yes.** Imported as one post-development local commit from actual archived source. | Runtime `.env`, Docker volumes, synthetic data, model weights and screenshots were intentionally excluded from the source ZIP. Six screenshots and Phase 3/4 evaluation hashes are preserved separately. |
| Phase 5B, manufacturing analytics | No independent source archive. | Current `<LOCAL_PROJECT>` has the implementation; frozen Phase 5B report and evaluation files exist. The accepted final evaluation SHA-256 is `be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa`. | Cannot make an accurate standalone Phase 5B commit from the current mixed Phase 5B/6 tree. | Phase 5B-only source snapshot. Removing Phase 6 files by hand would invent a state. |
| Phase 6, performance benchmarks | No separate phase-specific archive; **the accepted current combined source is present.** | Current project, frozen `docs/PHASE6_REPORT.md`, `outputs/PHASE6_INTEGRITY.json`, and local benchmark artifacts. All 39 Phase 6 artifact hashes matched on recheck. | Imported together with accepted Phase 5B from the actual current source, not reconstructed as a separate Phase 6 state. | Large local benchmark databases are excluded from Git and retain manifest/reproduction instructions. |

## History strategy and prepared repository

The safe history has one genuine milestone import: accepted Phase 5 source. It is a **post-development import**, not a claim that Git commits existed during Phases 1–5. Its original archive remains untouched. No author date or timestamp was backdated. The local commit is:

```text
0ffde8b83e24df20eba08ac56fbe9ef69b3115cf  chore(history): import accepted Phase 5 source archive
```

The 148 non-redacted files in this commit match their archive SHA-256 values byte for byte. Five documentation files had eight lines changed to replace a personal Docker CLI path with a portable `$env:LOCALAPPDATA` command. Those five files are therefore not byte-identical to the archive; **application source is unchanged**. The exact archived documents remain in the verified ZIP. The repository was prepared under the task workspace's `work/phase6b/OpticLens-git` directory, separate from the accepted working application. The `main` branch has no remote.

The owner accepted Phase 6 and Phase 6B after reviewing the 130-file staged diff. The second local milestone commit imports the accepted **current combined Phase 5B/6 source**, documentation and compact evidence. It does not pretend that a separate Phase 5B or Phase 6 source snapshot existed. The original working project remains a backup; the Git checkout is now canonical for future review and authorized development.

The second commit uses `feat(manufacturing): extend analytics and benchmark million-measurement pipeline`. Future Phase 7A, 7B and 8 implementation phases should each have their own reviewable diff and local commit only after owner acceptance. No push is automatic.

## Repository hygiene

The candidate was scanned for private home paths, local `.env` values, private-key blocks, hosted key prefixes and credential-looking assignments. No scan hits remained in the isolated repository. The project `.env` was not copied, printed or staged. `.env.example` contains placeholders and no real credentials. A complete secret audit should be repeated before any future public push, including review of Git objects and newly added files.

The improved `.gitignore` excludes actual environment files, dependency folders, build/test output, model weights, database files, logs, raw Phase 4 result streams, generated operational data and restricted synthetic truth. The current source tree deliberately includes small evaluation JSON/JSONL summaries, accepted dashboard screenshots and compact Phase 6 benchmark JSON. The larger raw artifacts remain at their original local paths. `docs/integrity/EXCLUDED_LOCAL_DATA_SHA256.json` records paths, byte sizes and SHA-256 values for **43 excluded data files totaling 3,043,580,297 bytes** and points to the phase reports for reproduction. Other preserved integrity files are in `docs/integrity/`; the original manifests and source ZIP remain in `outputs/`. No generated database or local Docker volume was deleted or replaced.

The archive and current-state scans found eight personal-path occurrences in five historical documents. Copies in the Git history and working project now use portable commands; the original source archive and its hashes were preserved. No broad `OptiTrace` identifier rename was performed. The future public project name is OpticLens; internal identifiers remain as implemented.

## Verification and limitations

- Phase 5 archive: 153/153 entries match the acceptance manifest; archive hash matches.
- Phase 3/4 accepted evidence: 25/25 files match the accepted manifest.
- Phase 6 evidence: 39/39 files match `PHASE6_INTEGRITY.json`.
- Phase 4 excluded raw results match their accepted hashes; excluded local data hashes were recomputed for the new manifest.
- The candidate repository has no `.env`, SQLite database, dependency directory, build output, model weights, or public remote.
- The source archive alone cannot reproduce a live deployment without configured local credentials, dependencies, model availability and regenerated synthetic data. The reports and scripts document those requirements.
- Only the Phase 5 state can be represented as a genuine individual source milestone. Phase 1–4, Phase 5B and Phase 6 should not receive fabricated individual commits.
- `tests/test_gitignore.py`: 1 passed. `git diff --cached --check`: no whitespace errors with `cr-at-eol` configured for the existing Windows line endings. `git check-ignore` confirmed exclusion of `.env`, operational measurements, raw Phase 4 result streams, a Phase 6 database and `node_modules`.

At the review point, `main` contained **one commit**, `0ffde8b83e24df20eba08ac56fbe9ef69b3115cf`, and **130 staged changes** from the current tree, with no unstaged changes or remote. The index had 263 paths. The isolated repository directory occupied **6,179,762 bytes**, including **2,301,422 bytes** in `.git`. These are local preparation measurements; the original working project and generated datasets remain separate.

The owner accepted the current-state import. Use the canonical checkout described in `docs/CANONICAL_WORKSPACE.md`; keep the original project as a backup and artifact source. Do not begin Phase 7A automatically.

## Owner acceptance and canonical source

The owner accepted both phases after reviewing the Phase 6B preparation. The original `<LOCAL_PROJECT>` is retained as a backup. The canonical checkout is `$env:USERPROFILE\Documents\Codex\OpticLens`, which contains the local `main` branch and both post-development import commits. Historical integrity manifests remain unchanged and refer to the original frozen outputs; documentation acceptance additions have new bytes and do not replace those historical artifacts. The four Phase 7 priorities remain worker recovery, ingestion-health API latency, local model output reliability, and Spark microbatch trade-offs. No fixes or Phase 7A implementation have begun.
