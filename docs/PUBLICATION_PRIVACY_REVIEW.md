# Publication privacy review — Phase 7B

The local Git history contains a personal author and committer email in all four accepted commits: `0ffde8b83e24df20eba08ac56fbe9ef69b3115cf`, `0fcc1bbae270cc88efe00a7ec440b0276f4302fa`, `099302dc60f49dde91400763f0a18b0928e45b49`, and `5ad2df9a34e16027a9acd7e4bb654c4bcbfe7892`. The address is intentionally not repeated here. The two frozen Phase 6 comparison artifacts `data/phase6/warehouse_compare_100k.json` and `data/phase6/warehouse_compare_1m.json`, introduced in `0fcc1bb`, contain absolute local folder paths. Additional local paths may occur in other benchmark records and must be screened before any publication. These values do not affect benchmark calculations, but they are publication privacy concerns.

**Do not publish the current history as-is.** Setting a GitHub noreply address for future commits does not remove the email already embedded in existing commit objects. Before publication, the owner should enable GitHub's private email/noreply option and configure `user.email` for future commits. The owner must then choose whether to authorize a separate sanitized publication repository/history. A safe release preparation would retain this canonical private repository and its original bundle unchanged, create a separate reviewed publication copy with new commit identities, and exclude or replace path-bearing raw artifacts with clearly labeled redacted copies and SHA-256 references to the frozen originals. That would be a new publication lineage, openly labeled as such, not a claim that the development history had those original identities. Any history rewrite of accepted commits or publication of the unmodified personal data requires explicit owner approval.

No Git history was rewritten, no frozen artifact was edited, and no remote was created or pushed during this review. A license also remains an owner decision; recommend a standard permissive license only after the owner reviews intended patent, warranty and attribution terms.

## Phase 7B.2 sanitized publication sequence (proposal only)

1. Keep the canonical local repository, all four existing commit objects, the original Phase 5 source archive, and frozen Phase 3–6 artifacts private and unchanged. Record their SHA-256 values in a private release manifest.
2. Have the owner obtain the correct GitHub-provided noreply address from their own account settings. Set that identity **only in a new, separate publication repository**, after verifying the address. Do not infer or invent it.
3. Export a reviewed source-only snapshot into the separate publication lineage. Exclude secrets, local `.env` files, Docker volumes, model weights and large generated datasets. Screen source, documentation, Git metadata and small artifacts for personal email, tokens and absolute machine paths before any remote is created.
4. For each frozen result needing a public copy, create a **sanitized derivative** under a new name. Preserve the unmodified private original and record `original SHA-256 → derivative SHA-256`, exactly which fields were redacted, and which benchmark fields were untouched. All four Phase 6 path-bearing files in the inventory below require this treatment if published.
5. Review the resulting public commit identities, diff, file-size inventory, license choice and sanitization manifest with the owner. Only after explicit approval, create a public remote and push. State clearly that the public commits are a post-development publication lineage, not the original private timestamps or identities.

This proposal does not authorize rewriting accepted private history, changing frozen evidence, applying a license or publishing the project.

GitHub confirms that changing the configured commit address affects **future** command-line commits, while earlier commits retain their previous address: [GitHub commit email guidance](https://docs.github.com/en/account-and-profile/concepts/email-addresses). The owner can use the GitHub-provided ID-based noreply address and enable the setting to block command-line pushes that expose a private address: [noreply address formats](https://docs.github.com/en/account-and-profile/reference/email-addresses-reference), [push blocking setting](https://docs.github.com/en/account-and-profile/how-tos/email-preferences/blocking-command-line-pushes-that-expose-your-personal-email-address).

For an owner-reviewed public release, **Apache-2.0 is a candidate** because it is permissive and includes an express patent grant; [Choose a License describes these terms](https://choosealicense.com/licenses/apache-2.0/). This is a recommendation for review, not an applied license or a substitute for checking ownership and third-party obligations. No license file was added.

## Privacy inventory (2026-12-26)

This inventory is complete for tracked and new files at this date and supersedes the partial list at the top. Nothing has been sanitized, rewritten or published.

**Commits containing the personal author and committer email (4 of 4):**

- `0ffde8b83e24df20eba08ac56fbe9ef69b3115cf`
- `0fcc1bbae270cc88efe00a7ec440b0276f4302fa`
- `099302dc60f49dde91400763f0a18b0928e45b49`
- `5ad2df9a34e16027a9acd7e4bb654c4bcbfe7892`

The Phase 7B/7C milestone commit that follows `5ad2df9` uses the same configured identity, so it is affected too, making five.

**Frozen Phase 6 data files containing a local folder path (4):**

- `data/phase6/kafka_outage_recovery.json`
- `data/phase6/spark_offsets_10000_100k.json`
- `data/phase6/warehouse_compare_100k.json`
- `data/phase6/warehouse_compare_1m.json`

**Documents containing a local folder path (15):**

- `AGENTS.md`
- `README.md`
- `docs/CANONICAL_WORKSPACE.md`
- `docs/GIT_HISTORY_REPORT.md`
- `docs/PHASE2_REPORT.md`
- `docs/PHASE3_ACCEPTANCE.md`
- `docs/PHASE3_REMEDIATION.md`
- `docs/PHASE3_REPORT.md`
- `docs/PHASE4_PROGRESS.md`
- `docs/PHASE4_REPORT.md`
- `docs/PHASE5B_REPORT.md`
- `docs/PHASE5_REPORT.md`
- `docs/PHASE6_ACCEPTANCE.md`
- `docs/PHASE6_REPORT.md`
- `docs/PHASE7B2_REPORT.md`

The paths name the project folder, not a Windows user folder. `data/phase7b/worker_outage.log` also contains local paths but is ignored by Git. The scan matched absolute Windows paths in text files. It did not inspect images or serve as a full secret scan, so repeat both checks on the publication copy.
