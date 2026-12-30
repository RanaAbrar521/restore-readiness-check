# Design decisions

## Scope

The tool answers whether a restored directory has the same regular-file bytes and relative file names as a known-good reference. It provides a narrow, repeatable check that an administrator can combine with application-specific recovery tests.

There are no network clients, cloud SDKs, credentials, database engines, or filesystem write operations directed at the inspected tree. Hashing uses Python's established `hashlib.sha256` implementation for ordinary file integrity checking.

## Data flow

`scan_directory` opens the root and walks sorted directory entries. Each child directory is opened relative to its parent descriptor. Each regular file is opened with `O_NOFOLLOW`; `O_NONBLOCK` prevents an accidental wait if an entry changes into a FIFO before opening. A post-open type check accepts only regular files.

File bytes are read in 1 MiB chunks. The scanner compares device, inode, length, modification time, and change time before and after the read. It also checks the pathname's final metadata against the opened file. Directory metadata is checked around traversal. Unexpected changes cause a complete failure rather than a partial manifest.

These checks reduce ordinary races but do not create an atomic snapshot. They assume a trusted host, stable directory layout, and normal filesystem metadata semantics. Concurrent privileged changes can defeat those assumptions. A prepared read-only snapshot is the appropriate input for a recovery drill.

## Strict manifests

The parser rejects unexpected fields and duplicate JSON keys. It enforces a maximum input size, maximum entry count, one supported algorithm, an exact integer schema version, and strict entry types. Paths must be canonical, relative, and unambiguous. An entry naming a file cannot also act as another file's parent directory.

Comparison does not open paths from the manifest. Instead, the scanner produces a separate inventory of the actual tree, and the comparator joins those inventories by relative name. This further separates untrusted manifest input from filesystem access.

Manifests contain no original absolute paths or generated timestamps. Two unchanged scans therefore serialize identically. The backup system should retain snapshot identifiers, creation time, retention policy, and the origin of the trusted reference.

Manifest creation and loading share the same 32 MiB limit. `serialize_manifest` validates the document and incrementally encodes its JSON while counting UTF-8 bytes, reserving one byte for the final newline. It rejects oversized output before returning a complete string for publication. Counting encoded bytes matters for non-ASCII paths, which can occupy several bytes per character. Normal manifests keep the existing JSON formatting.

## Reports and outputs

The JSON report retains both expected and actual hashes for modified files. Markdown is a readable summary and escapes paths before inserting them into a table.

Output paths must be outside the inspected root and must not replace an input manifest. Existing paths are rejected. A complete temporary file is written with private permissions in the output directory, flushed, then linked into place without clobbering any existing filename. Temporary artifacts are cleaned up on normal error paths.

The manifest size check finishes before any temporary output is created. If it fails, the CLI returns `2` and leaves no new manifest. JSON and Markdown verification reports use their existing formatting functions and are not subject to the manifest-file size limit.

Output directories, like the input snapshot, must be trusted and stable during the run. Output path containment checks are not a sandbox against an administrator who concurrently moves directories or mount points.

## Resource model

The implementation stores relative names, sizes, and digests in memory, and streams file contents. Each file is read once per scan. Results are sorted for deterministic reports. The limits are 100,000 regular files and a 32 MiB manifest, enforced for both input and generated files. Serialization occurs after the scan; its byte budget does not bound the total memory used by the file inventory or the number of bytes read from source files. Deep directory nesting may reach Python's recursion limit and results in a scan error, never a successful partial result.

Hard-linked files are checked once per relative path. Mount points are traversed. The caller controls scope by choosing a prepared restore directory. There are no implicit filters that could hide missed data.

## Deliberate exclusions

The initial release does not verify empty directories, timestamps, access controls, file ownership, extended attributes, hard-link relationships, application startup, database transactions, backup source authenticity, or recovery timing. Symbolic links and special files cause an error because silently skipping them could suggest a complete restore when the tool did not inspect the complete scope.

Windows requires a different safe traversal strategy and is not supported in this release. Linux functionality is checked locally; the configured CI matrix extends testing across selected Python versions.

## References

Implementation references, consulted for this project:

- Python, [operating system interfaces](https://docs.python.org/3/library/os.html): descriptor-relative opens, `O_NOFOLLOW`, `O_DIRECTORY`, `stat`, and `scandir`.
- Python, [hashlib](https://docs.python.org/3/library/hashlib.html): standard digest construction and streaming updates.
- GitHub, [actions/checkout](https://github.com/actions/checkout) and [actions/setup-python](https://github.com/actions/setup-python): workflow usage and least-privilege read access. The workflow pins the verified v7 commit of each action and uses Dependabot for future action updates.

The source and synthetic fixtures were created for this repository with AI assistance. No third-party dataset, organization backup, incident artifact, or production credential is included.
