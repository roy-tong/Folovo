# Blind content and visual evaluation

`folovo/evaluation.py` is the standard-library implementation shared by the CLI and MCP. It compares user-authorized output files without telling the reviewer which source produced which packet. It does not turn draft approval, rendering success, or an agent's own assessment into independent acceptance.

## Lifecycle

```bash
folovo evaluation prepare --out ./evaluation-run \
  --candidate /authorized/path/one.md --candidate /authorized/path/two.md \
  --title "Comparison" --rubric ./rubric.json

# Send only packets/<packet_id>/ to the independent reviewer.
folovo evaluation submit --run ./evaluation-run --file ./human-review.json
folovo evaluation reveal --run ./evaluation-run
folovo evaluation report --run ./evaluation-run

folovo evaluation adopt --run ./evaluation-run --decision direct \
  --packet <packet_id> --artifact /actual/used/output.md --actor <actual-decision-maker>
```

Use `--content-only` only when visual acceptance is not applicable. MCP exposes the same operations as `folovo_evaluation_prepare`, `folovo_evaluation_submit`, `folovo_evaluation_reveal`, `folovo_evaluation_adopt`, and `folovo_evaluation_report`.

A new run has `result: not_run`, `review_status: pending_human_review`, null scores, no selected packet, and `adoption.status: not_run`. Preparation alone never produces a pass, a zero score, or adoption.

## Files and integrity

```text
evaluation-run/
├── run.json                    # public run state and packet hashes
├── packets/<random_packet_id>/ # opaque artifact copy and packet.json
├── private/
│   ├── mapping.json            # original paths and candidate identity; mode 0600
│   └── reviews/<review_id>.json
├── revealed.json               # created only after locked reviews verify
└── adoption.json               # created only by an actual adoption decision
```

Every artifact is SHA-256 bound. Submission and reveal detect changed packet bytes, packet metadata, private mapping, locked review content, and original candidate bytes. The mapping is never written into the reviewer packet tree. Packet IDs are generated with `secrets` and packet order is shuffled with `SystemRandom`.

The artifact bytes are copied verbatim so direct-use hashes remain meaningful. Consequently, metadata embedded inside the candidate content itself is not scrubbed; callers must not prepare a blind review from content that itself identifies its origin.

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

Each visual evidence entry has `path`, `sha256`, and `kind` (`rendered_page` or `contact_sheet`). PNG, JPEG, GIF, and WebP are checked structurally; images smaller than 320×200 are rejected. Full-size evidence must depict the rendered candidate page, not a placeholder or a source thumbnail. The core verifies file integrity and dimensions, while the independent reviewer attests to what the image depicts.

Reviews are complete and hash-locked before `reveal`. A reviewer cannot replace a locked submission, and no new submission is accepted after reveal. Any content, visual, or review-level hard failure makes that candidate ineligible for adoption regardless of its numeric scores.

## Adoption

- `direct`: requires `packet_id`, `actor`, and the actual used artifact. Its SHA-256 must equal the selected candidate hash exactly.
- `edit_then_use`: requires `packet_id`, `actor`, and the actual edited/used artifact; its hash is recorded separately.
- `rejected`: requires `actor` and optionally a reason; artifact and selected packet stay null.

Adoption is available only after reveal and only for an accepted candidate, except `rejected`. One run records one terminal adoption decision. A later change to the adopted artifact is reported as tampering when `report` reads the run.

## Boundary

Hashes and attestations make the local record inspectable; they are not cryptographic proof of a person's real-world identity or independence. The coordinator must supply a real reviewer and must not generate that person's submission. Without that input, leave the run at `not_run` / `pending_human_review` and do not record adoption.
