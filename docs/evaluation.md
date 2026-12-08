# Blind content and visual evaluation

`folovo/evaluation.py` is the standard-library implementation shared by the CLI and MCP. It compares user-authorized blinded renditions without telling the reviewer which original candidate produced which packet. Draft approval, rendering success, and an agent's own assessment are not independent acceptance.

## Lifecycle

Each candidate requires two separate files:

- `path`: the immutable original candidate used for direct-adoption hash equality.
- `review_path`: a distinct, user-authorized blinded review rendition. Preparation fails closed when it is absent.

```bash
folovo evaluation prepare --out ./evaluation-run \
  --candidate /authorized/original/one.md --review /authorized/blinded/one.md \
  --candidate /authorized/original/two.md --review /authorized/blinded/two.md \
  --title "Comparison" --rubric ./rubric.json

# Send only packets/<packet_id>/ to the independent reviewer.
folovo evaluation submit --run ./evaluation-run --file ./human-review.json
folovo evaluation reveal --run ./evaluation-run
folovo evaluation report --run ./evaluation-run

folovo evaluation adopt --run ./evaluation-run --decision direct \
  --packet <packet_id> --artifact /actual/used/original.md --actor <actual-decision-maker>
```

CLI `--candidate` and `--review` options are paired by order and must have equal counts. MCP `folovo_evaluation_prepare` accepts candidate objects with `path` and `review_path`. The other MCP operations are `folovo_evaluation_submit`, `folovo_evaluation_reveal`, `folovo_evaluation_adopt`, and `folovo_evaluation_report`.

Use `--content-only` only when visual acceptance is not applicable. A new run has `result: not_run`, `review_status: pending_human_review`, null scores, no selected packet, and `adoption.status: not_run`. Preparation alone never produces a pass, a zero score, or adoption.

## Files and integrity

```text
evaluation-run/
├── run.json                       # public run state and blinded packet hashes
├── packets/<random_packet_id>/    # opaque blinded artifact and relative-name packet.json
├── private/
│   ├── mapping.json               # original/review paths, both hashes and candidate identity
│   ├── originals/                 # read-only private original copies
│   ├── reviews/<review_id>.json
│   ├── visual/<review_id>/        # private preserved full-size/contact-sheet bytes
│   └── review-anchors.jsonl       # separate append-only coordinator hash chain
├── revealed.json                  # derived cache; never trusted as authority
└── adoption.json                  # canonical-hashed actual adoption decision
```

Original and blinded files have separate SHA-256 hashes in the private mapping. The original is also copied to a read-only private file. Public packets contain only the blinded rendition, its review hash, a random opaque packet ID, and a neutral relative artifact filename such as `artifact.md`; they contain neither original bytes nor absolute source/artifact paths.

Packet IDs are generated with `secrets` and packet order is shuffled with `SystemRandom`. Every report verifies the current packet and available locked-review state. A pre-review report has no review outcome and does not claim mapping/original verification. Submission additionally verifies the mapping; reveal, post-reveal report, and adoption perform the full mapping, original/review source, private original, and coordinator-anchor checks needed for their lifecycle stage.

`revealed.json` is always derived again from verified packets, mapping, original candidates, and locked reviews. `reveal` overwrites the derived cache, while `report` and `adopt` use a fresh derivation instead of reading it. Changing or replaying `revealed.json` therefore cannot change acceptance, source identity, scores, or direct-adoption hashes.

The review record's embedded checksum is only a consistency check. A separate append-only coordinator ledger anchors each review ID, reviewer ID, lock time, and submission hash in a hash chain. Reveal, report, and adoption verify both the record and its coordinator anchor. Recomputing the embedded checksum after editing a review does not bypass the anchor.

`.evaluation.lock` records PID, hostname, creation time, and an opaque ownership token. Normal acquisition remains exclusive `O_EXCL`. Stale recovery first acquires the atomic `.evaluation.lock.recovery` sentinel, revalidates the original token and staleness, and atomically installs a new owned lock before releasing the sentinel; it never unlinks a stale lock before replacement. Only one recovery worker can enter. Active, remote, malformed, or ambiguous locks and sentinels fail closed; after a crash, inspect them and remove manually only after confirming no evaluation or recovery process is running.

## Review submission

The submission object contains:

| Field | Requirement |
| --- | --- |
| `reviewer.id` | Actual reviewer identity; a pseudonymous persistent ID is acceptable when the coordinator can attribute it |
| `reviewer.kind` | `human`; the producing agent cannot certify its own output |
| `attestation.independent` | `true` |
| `attestation.not_producer` | `true` |
| `attestation.no_private_mapping_access` | `true` |
| `reviews` | Exactly one entry per packet; no missing or duplicate packet IDs |
| `reviews[].content.score` | Reviewer-supplied finite number from 0 to 5 |
| `reviews[].content.hard_failures` | Empty or explicit coded failures |
| `reviews[].visual.score` | Required unless the run is content-only |
| `reviews[].visual.evidence.full_size` | One or more actual rendered-page images |
| `reviews[].visual.evidence.contact_sheet` | One actual contact-sheet image |

Every visual evidence entry has `path`, `sha256`, and `kind`. PNG, JPEG, GIF, and WebP are checked structurally; images smaller than 320×200 are rejected as thumbnails or insufficient evidence.

Each full-size image also requires:

- `attests_actual_packet: true`, supplied by the reviewer for that image;
- a non-empty `page_id`;
- `render_id` and `capture_context` when available, preserved in the locked review.

The contact sheet requires `attests_reviewed_pages: true` and `page_ids` covering exactly the full-size reviewed pages. Its render/capture context is likewise preserved when supplied. An unrelated image, missing page identity, or false/missing attestation is not visual evidence. The core verifies files, dimensions, and page-ID consistency; the independent reviewer remains responsible for the semantic truth of the attestation.

Submission copies every visual image into private per-review storage and verifies the preserved SHA-256 before locking the review. Later modification or deletion of the external source image does not change the locked evidence. Every reveal, report, and adoption revalidates the preserved bytes, actual format and dimensions, evidence kind, page IDs, and required attestations; missing, changed, or inconsistent private evidence fails closed.

Reviews are complete and anchored before `reveal`. A reviewer cannot replace a locked submission, and no new submission is accepted after reveal. Any content, visual, or review-level hard failure makes that candidate ineligible for adoption regardless of its numeric scores.

## Adoption

- `direct`: requires `packet_id`, `actor`, and the actual used original artifact. Its SHA-256 must equal the verified original hash from the private mapping, never the blinded review hash or a field read from `revealed.json`.
- `edit_then_use`: requires `packet_id`, `actor`, and the actual edited/used artifact; its hash is recorded separately.
- `rejected`: requires `actor` and optionally a reason; artifact and selected packet stay null.

Adoption is available only after a freshly derived reveal and only for an accepted candidate, except `rejected`. One run records one terminal adoption decision. The adoption record has a canonical hash anchored in `run.json`; report cross-checks its decision, packet, candidate identity, original hash, and artifact hash against run state and the verified mapping/derived reveal. Report also rehashes the used artifact and rechecks direct equality with the original.

`folovo evaluation memory --owner editor --run DIR` reuses one editor's verified adoption history. Repeat `--run` to include other evaluations. An optional `--publication FILE` loads a `folovo.publication-observation/1` JSON document with `artifact_sha256`, `platform`, `publication_ref`, `observed_at` with timezone, `source_ref`, and a `metrics` object of observed counts. The hash must match a file the editor actually used. Publication metrics are reported as supplied with their source reference and file hash.

## Boundary

Hashes, local hash chains, and attestations make records inspectable and detect ordinary edits; they are not cryptographic proof of a person's identity or independence, nor a substitute for an external trusted signature or coordinator. The coordinator must supply a real reviewer and must not generate that person's submission. Without that input, leave the run at `not_run` / `pending_human_review` and do not record adoption.

The coordinator remains responsible for creating an authorized blinded rendition that actually removes origin metadata. The harness never copies original bytes into public packets, but it cannot infer every semantic identifier in a blinded rendition.
