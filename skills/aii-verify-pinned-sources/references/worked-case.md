# Worked case for verify pinned claim sources

Two files that display the same words can have different byte identities. The fixture maps a line to the digest of its LF-terminated bytes.

Replacing LF with CRLF changes the source hash. The digest comparison should flag a mismatch.

```pycon
>>> from hashlib import sha256
>>> declared = sha256(b"evidence\n").hexdigest()
>>> def agrees(blob):
...     return blob is not None and sha256(blob).hexdigest() == declared
>>> agrees(b"evidence\n"), agrees(b"evidence\r\n"), agrees(None)
(True, False, False)

```

This is an original, synthetic exercise. The [pinned public entry point](https://github.com/ActiveInferenceInstitute/aii-config/blob/ddd4deff759261422808647a03f7a43c109ec025/README.md) supplies project context for the method. Execute a native path separately if a claim depends on that path.
