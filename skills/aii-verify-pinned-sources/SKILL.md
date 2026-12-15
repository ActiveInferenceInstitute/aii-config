---
name: aii-verify-pinned-sources
description: "Verify that public source pins resolve to the exact byte digests declared for an auditable claim, with local immutable Git objects."
---


# Verify pinned claim sources

Verify that public source pins resolve to the exact byte digests declared for an auditable claim, with local immutable Git objects.

## Procedure

1. Read each source specification and confirm the repository identity, full commit, safe repository-relative path and declared digest.
2. Read the local blob from the declared commit and path with lazy fetching disabled. Hash the bytes without newline conversion.
3. Record verified, mismatched and unavailable links separately. Preserve the distinction between object identity and support for the claim.

## Stop condition

Leave a mapping unresolved if the object is missing, the path differs, or the digest mismatches. Require a reviewed source map before substituting another version.

## Worked case

Use the [worked case](references/worked-case.md) to check a known input and see how the result changes under the negative control.

## Inputs

- Claim-to-source map with repository identity, full commit, path and SHA-256
- Local Git object stores that contain the public commits

## Expected outputs

- Per-source object resolution and digest disposition
- An unresolved mapping list for missing objects or mismatches

## Sources

- <https://github.com/ActiveInferenceInstitute/aii-config/blob/ddd4deff759261422808647a03f7a43c109ec025/README.md>
